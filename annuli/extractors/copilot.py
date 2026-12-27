import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

from ..core.models import Role, Tool, UnifiedMessage, UnifiedSession
from ..utils.datetime import parse_timestamp
from ..utils.home_discovery import discover_home_marker_paths
from ..utils.paths import make_thread_id
from .base import BaseExtractor
from .sqlite_common import clean_absolute_path
from .tool_records import OpenCalls, call_record, json_args

logger = logging.getLogger(__name__)

_TRUSTED_FOLDER_RE = re.compile(r"Folder (/.+?) has been added")
_ARCHIVE_RE = re.compile(r"events\.(\d+)\.jsonl")
# Events without conversation content; anything else unread counts as unknown.
_QUIET_EVENTS = ("session.", "assistant.turn_", "assistant.usage", "hook.", "system.", "tool.")


def _records(path: Path) -> Iterator[Dict[str, Any]]:
    """Events of one session, archived journals first."""
    archives = []
    if path.name == "events.jsonl":
        found = ((_ARCHIVE_RE.fullmatch(p.name), p) for p in path.parent.glob("events.*.jsonl"))
        archives = [p for _n, p in sorted((int(m.group(1)), p) for m, p in found if m)]
    for journal in [*archives, path]:
        with open(journal, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    record = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                # A checkpoint repeats archived events so that a resume needs only the head.
                if isinstance(record, dict) and not (archives and record.get("checkpoint")):
                    yield record


def _tool_outcome(data: Dict[str, Any]) -> Tuple[str, Optional[str], Dict[str, Any]]:
    """Output text, status and exit code of a ``tool.execution_complete`` event."""
    raw = data.get("result")
    result = raw if isinstance(raw, dict) else {}
    texts: List[Any] = [raw if isinstance(raw, str) else ""]
    # text_result_for_llm: Copilot CLI 1.0.45 and older.
    texts += [result.get(k) for k in ("detailedContent", "content", "text_result_for_llm")]
    output = max((t for t in texts if isinstance(t, str)), key=len)
    error = data.get("error")
    message = error.get("message") if isinstance(error, dict) else error
    if isinstance(message, str) and message not in output:
        output = f"{output}\n{message}".strip()

    success = data.get("success")
    if not isinstance(success, bool):
        kind = result.get("result_type")
        success = {"success": True, "failure": False}.get(kind) if isinstance(kind, str) else None
    status = None if success is None else "completed" if success else "failed"
    shell = data.get("shellExecution")
    exit_code = shell.get("exitCode") if isinstance(shell, dict) else None
    details: Dict[str, Any] = {}
    if isinstance(exit_code, int):
        details["exit_code"] = exit_code
        status = "failed" if exit_code else status
    return output, status, details


class CopilotCLIExtractor(BaseExtractor):
    """Extract chat history from GitHub Copilot CLI."""

    PARSER_VERSION = 3  # 3: thinking of a turn that stopped before its answer

    def __init__(self):
        self.base_path = Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")
        self.session_state_dirs = self._discover_session_state_dirs()

    def _discover_session_state_dirs(self):
        dirs = [self.base_path / "session-state"]
        for candidate in discover_home_marker_paths(".copilot/session-state"):
            if candidate not in dirs:
                dirs.append(candidate)
        return [directory for directory in dirs if directory.exists()]

    @property
    def tool(self) -> Tool:
        return Tool.COPILOT_CLI

    def is_available(self) -> bool:
        return len(self.session_state_dirs) > 0

    def source_description(self) -> str:
        return "~/.copilot/session-state/*/events.jsonl, ~/.copilot/session-state/*.jsonl"

    def extract_sessions(self) -> Iterator[UnifiedSession]:
        if not self.is_available():
            return

        for session_state_dir in self.session_state_dirs:
            for pattern in ("*.jsonl", "*/events.jsonl"):
                for session_file in session_state_dir.glob(pattern):
                    self._count("files_matched")
                    try:
                        session = self._parse_session(session_file)
                        self._count("files_parsed")

                        if self.should_import_session(session):
                            yield session
                    except Exception as e:
                        # Surface as a skip reason instead of just logging (#69, Axis-1d).
                        logger.warning(
                            "Failed to parse Copilot CLI session %s: %s", session_file, e
                        )
                        self._record_skip("parse_error")

    def _parse_session(self, path: Path) -> UnifiedSession:
        """Parse a session's event log.

        Format: github/copilot-sdk ``nodejs/src/generated/session-events.ts`` and
        ``docs/features/session-persistence.md``.
        """
        messages: List[UnifiedMessage] = []
        session_id = path.parent.name if path.name == "events.jsonl" else path.stem
        created_at = None
        last_updated = None
        project_path = None
        model = None
        calls = OpenCalls()
        known_calls = set()
        pending_reasoning: List[str] = []
        reasoning_at = datetime.min

        def add_calls(
            requests: Iterable[Tuple[Any, Any, Any]], timestamp: datetime, **fields: Any
        ) -> None:
            message = UnifiedMessage(
                role=Role.ASSISTANT,
                content=fields.pop("content", ""),
                timestamp=timestamp,
                model=model,
                **fields,
            )
            for call_id, name, arguments in requests:
                message.tool_calls.append(
                    calls.add(call_record(call_id, name, json_args(arguments)))
                )
                known_calls.add(call_id)
            messages.append(message)

        def flush_reasoning() -> None:
            """Keep thinking that no assistant message followed, unless it repeats the last one."""
            reasoning = "\n".join(pending_reasoning)
            pending_reasoning.clear()
            told = next((m.reasoning for m in reversed(messages) if m.reasoning), None)
            if reasoning and reasoning != told:
                add_calls([], reasoning_at, reasoning=reasoning)

        for record in _records(path):
            record_type = record.get("type", "")
            timestamp = parse_timestamp(record.get("timestamp", ""))

            if created_at is None or timestamp < created_at:
                created_at = timestamp
            if last_updated is None or timestamp > last_updated:
                last_updated = timestamp

            data = record.get("data")
            data = data if isinstance(data, dict) else {}

            if record_type in ("session.start", "session.resume"):
                session_id = data.get("sessionId") or session_id
                model = data.get("selectedModel") or model
                context = data.get("context")
                cwd = context.get("cwd") if isinstance(context, dict) else None
                project_path = clean_absolute_path(cwd) or project_path

            elif record_type == "session.model_change":
                model = data.get("newModel") or model

            elif record_type == "session.info":
                # Older versions name the folder only in this message.
                trusted = _TRUSTED_FOLDER_RE.search(str(data.get("message") or ""))
                if trusted and not project_path:
                    project_path = trusted.group(1)

            elif record_type == "user.message":
                flush_reasoning()
                content = data.get("content", "")
                if content:
                    # Skills, schedules, autopilot and parent agents also write "user" events.
                    injected = (
                        data.get("source") not in (None, "", "user")
                        or data.get("isAutopilotContinuation")
                        or data.get("parentAgentTaskId")
                    )
                    messages.append(
                        UnifiedMessage(
                            role=Role.USER,
                            content=content,
                            timestamp=timestamp,
                            message_id=record.get("id"),
                            kind="injected_context" if injected else "text",
                        )
                    )

            elif record_type == "assistant.reasoning":
                if data.get("content"):
                    pending_reasoning.append(str(data["content"]))
                    reasoning_at = timestamp

            elif record_type == "assistant.message":
                content = data.get("content") or ""
                requests = [r for r in data.get("toolRequests") or [] if isinstance(r, dict)]
                # The message repeats what assistant.reasoning events before it said.
                reasoning = data.get("reasoningText") or "\n".join(pending_reasoning)
                pending_reasoning.clear()
                if content or requests or reasoning:
                    model = data.get("model") or model
                    tokens = data.get("outputTokens")
                    add_calls(
                        [
                            (r.get("toolCallId"), r.get("name"), r.get("arguments"))
                            for r in requests
                        ],
                        timestamp,
                        content=content,
                        message_id=data.get("messageId"),
                        reasoning=reasoning or None,
                        tokens={"output": tokens} if isinstance(tokens, int) else None,
                    )

            elif record_type in ("tool.user_requested", "tool.execution_start"):
                # Only calls no assistant message announced, such as the user's own shell line.
                call_id = data.get("toolCallId")
                if call_id and call_id not in known_calls:
                    add_calls([(call_id, data.get("toolName"), data.get("arguments"))], timestamp)

            elif record_type == "tool.execution_complete":
                output, status, details = _tool_outcome(data)
                if calls.finish(data.get("toolCallId"), output, status, **details) == "unmatched":
                    messages.append(
                        UnifiedMessage(
                            role=Role.TOOL,
                            content=output,
                            timestamp=timestamp,
                            status="unmatched",
                        )
                    )

            elif not record_type.startswith(_QUIET_EVENTS):
                self._count("records_unknown")
        flush_reasoning()

        if created_at is None:
            created_at = datetime.fromtimestamp(path.stat().st_mtime)
        if last_updated is None:
            last_updated = datetime.fromtimestamp(path.stat().st_mtime)

        return UnifiedSession(
            tool=Tool.COPILOT_CLI,
            session_id=session_id,
            created_at=created_at,
            last_updated=last_updated,
            messages=messages,
            project_path=project_path,
            thread_id=make_thread_id(project_path=project_path),
            source_path=str(path),
        )
