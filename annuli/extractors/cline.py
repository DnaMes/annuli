"""Cline-family VS Code task extractors (Cline, Roo Code, Kilo Code — issue #197 / B2.8a)."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple
from uuid import uuid4

from ..core.models import Role, TitleSource, Tool, UnifiedMessage, UnifiedSession
from ..utils.datetime import make_naive, parse_timestamp
from ..utils.paths import make_thread_id
from ..utils.tool_text import call_line
from .base import BaseExtractor
from .cursor_agent import _open_plain_file, is_secret_field_name
from .tool_records import OpenCalls, call_record, json_args, public_args

logger = logging.getLogger(__name__)

PARSER_VERSION = 4
_MAX_FILE_BYTES = 64 * 1024 * 1024  # json.load materialises the file: ~10x in memory
_MAX_CONTENT_CHARS = 100_000
_MAX_TITLE_CHARS = 200
_MAX_TOOL_ARG_CHARS = 200
_MAX_PATH_CHARS = 4096
_MAX_BODY_CHARS = 20_000
_MAX_MESSAGES_PER_TASK = 20_000

_LINUX_EDITORS = ("Code", "Code - Insiders", "VSCodium", "Cursor")

_ENV_DETAILS_RE = re.compile(
    r"<environment_details>.*?(?:</environment_details>|\Z)",  # unclosed tag: drop the rest
    flags=re.DOTALL | re.IGNORECASE,
)
# environment_details names the folder the task runs in (cline ``src/core/task/index.ts``,
# Roo-Code ``src/core/environment/getEnvironmentDetails.ts``).
_CWD_RE = re.compile(r"^# Current (?:Working|Workspace) Directory \((/.*)\) Files$", re.MULTILINE)

# Models without native tool calls write a call as XML into their text, and its result comes
# back as two text blocks, "[name for 'x'] Result:" and the output (cline v3.30.0
# ``src/shared/tools.ts``, ``src/core/task/tools/utils/ToolResultUtils.ts``).
_XML_TOOLS = (
    "access_mcp_resource|ask_followup_question|attempt_completion|browser_action|codebase_search"
    "|condense|execute_command|fetch_instructions|insert_content|list_code_definition_names"
    "|list_files|load_mcp_documentation|new_rule|new_task|plan_mode_respond|read_file"
    "|replace_in_file|report_bug|search_and_replace|search_files|summarize_task|switch_mode"
    "|update_todo_list|use_mcp_tool|web_fetch|write_to_file|apply_diff"
)
_XML_CALL_RE = re.compile(rf"^<({_XML_TOOLS})>\n(.*?)^</\1>[ \t]*\n?", re.DOTALL | re.MULTILINE)
_XML_PARAM_RE = re.compile(r"<(\w+)>\n?(.*?)\n?</\1>", re.DOTALL)
_XML_RESULT_RE = re.compile(rf"^\[({_XML_TOOLS})\b.*\] Result:\s*", re.DOTALL)
# These speak to the user: their text is the answer, and what follows is the user's reply.
_XML_SPOKEN = {
    "attempt_completion": "result",
    "plan_mode_respond": "response",
    "ask_followup_question": "question",
}
_REPLY_TAG_RE = re.compile(r"</?(?:answer|feedback|user_message)>\n?")
_EXTENSION_BY_TOOL = {
    Tool.CLINE: "saoudrizwan.claude-dev",
    Tool.ROO_CODE: "rooveterinaryinc.roo-cline",
    Tool.KILO_CODE: "kilocode.kilo-code",
}


def _safe_ts(value: Any, fallback: datetime) -> datetime:
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if value > 1_000_000_000_000:
                return make_naive(datetime.fromtimestamp(float(value) / 1000.0))
            return make_naive(parse_timestamp(value))
        return make_naive(parse_timestamp(value))
    except (OverflowError, OSError, ValueError, TypeError, RecursionError):
        return fallback


def _clean_path(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > _MAX_PATH_CHARS or any(c in value for c in "\x00\r\n"):
        return None
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        return None
    return value


def _clean_str(value: Any) -> Optional[str]:
    if isinstance(value, str) and value:
        return value
    return None


def _cap_text(text: str, limit: int = _MAX_BODY_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit]


def _clean_user_text(text: str) -> str:
    text = _ENV_DETAILS_RE.sub("", text)
    text = re.sub(r"</?task>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def _result_status(block: Dict[str, Any], text: str) -> str:
    """Outcome of a result: ``is_error``, or the message the tool writes for one.

    Roo and Kilo write JSON with a ``status``, Cline fixed sentences (both
    ``src/core/prompts/responses.ts``).
    """
    reported = json_args(text) if text.startswith("{") else None
    state = reported.get("status") if isinstance(reported, dict) else None
    if state == "denied" or text.startswith("The user denied this operation"):
        return "cancelled"
    if (
        block.get("is_error") is True
        or state == "error"
        or text.startswith("The tool execution failed with the following error:")
    ):
        return "failed"
    return "completed"


def _format_input_value(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return "<nested>"
    out = str(value)
    if len(out) > _MAX_TOOL_ARG_CHARS:
        out = out[:_MAX_TOOL_ARG_CHARS]
    return out


class ClineFamilyExtractor(BaseExtractor):
    """Shared parser for Cline-schema VS Code globalStorage tasks and Cline CLI sessions."""

    PARSER_VERSION = PARSER_VERSION

    def __init__(
        self,
        editor_roots: Optional[List[Path]] = None,
        cli_sessions_root: Optional[Path] = None,
    ) -> None:
        self._editor_roots_override = editor_roots
        self._cli_root_override = cli_sessions_root
        self.record_counts: Dict[str, int] = {}
        self._task_folders: Dict[Path, Dict[str, Optional[str]]] = {}

    @property
    def extension_id(self) -> str:
        return _EXTENSION_BY_TOOL[self.tool]

    def source_description(self) -> str:
        parts = [
            f"~/.config/<Editor>/User/globalStorage/{self.extension_id}/tasks/*/api_conversation_history.json"
        ]
        if self.tool == Tool.CLINE:
            parts.append("~/.cline/data/sessions/*.json")
            parts.append("~/.cline/data/sessions/*/*.messages.json")
        return ", ".join(parts)

    def is_available(self) -> bool:
        return bool(self._task_roots()) or self._cli_root() is not None

    def _count_record(self, key: str, n: int = 1) -> None:
        self.record_counts[key] = self.record_counts.get(key, 0) + n
        if key == "unknown_records":
            self._count("records_unknown", n)

    @staticmethod
    def _is_plain_dir(path: Path) -> bool:
        try:
            return path.is_dir() and not path.is_symlink()
        except OSError:
            return False

    def _config_editor_tasks_dirs(self) -> List[Tuple[str, Path]]:
        found: List[Tuple[str, Path]] = []
        home = Path.home()
        for editor in _LINUX_EDITORS:
            tasks = (
                home / ".config" / editor / "User" / "globalStorage" / self.extension_id / "tasks"
            )
            if self._is_plain_dir(tasks):
                found.append((editor, tasks))
        return found

    def _task_roots(self) -> List[Tuple[str, Path]]:
        if self._editor_roots_override is not None:
            return [(self._editor_label(p), p) for p in self._editor_roots_override]
        return self._config_editor_tasks_dirs()

    @staticmethod
    def _editor_label(tasks_dir: Path) -> str:
        parts = tasks_dir.parts
        try:
            idx = parts.index(".config")
            if idx + 1 < len(parts):
                return parts[idx + 1]
        except ValueError:
            pass
        return tasks_dir.name

    def _cli_root(self) -> Optional[Path]:
        if self._cli_root_override is not None:
            root = self._cli_root_override
        elif self.tool == Tool.CLINE:
            root = Path.home() / ".cline" / "data" / "sessions"
        else:
            return None
        try:
            if root.is_symlink():
                return None
            if root.is_dir():
                return root
        except OSError:
            return None
        return None

    def extract_sessions(self) -> Iterator[UnifiedSession]:
        task_refs = self._collect_task_refs()
        id_counts: Dict[str, int] = {}
        for _editor, _tasks_dir, task_id, _task_dir, _hist in task_refs:
            id_counts[task_id] = id_counts.get(task_id, 0) + 1

        for editor, tasks_dir, task_id, task_dir, history_path in task_refs:
            if self._source_unchanged(history_path):
                continue
            self._count("files_matched")
            try:
                session = self._parse_task_dir(
                    editor,
                    task_id,
                    task_dir,
                    history_path,
                    qualify=id_counts.get(task_id, 0) > 1,
                )
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                OverflowError,
                RecursionError,
            ) as exc:
                logger.warning("Failed to parse %s: %s", history_path, type(exc).__name__)
                continue
            if session is None:
                continue
            self._count("files_parsed")
            if self.should_import_session(session):
                yield session

        cli_root = self._cli_root()
        if cli_root is None:
            return
        try:
            names = sorted(cli_root.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        # The Cline SDK keeps a folder per session: sdk/packages/core/docs/messages-contract-v1.md
        nested = [d / f"{d.name}.messages.json" for d in names if self._is_plain_dir(d)]
        flat = [p for p in names if not p.name.endswith(".messages.json")]
        for path in [*flat, *nested]:
            if path.suffix != ".json":
                continue
            if not self._is_plain_file(path):
                continue
            if self._source_unchanged(path):
                continue
            self._count("files_matched")
            try:
                session = self._parse_cli_session(path)
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                OverflowError,
                RecursionError,
            ) as exc:
                logger.warning("Failed to parse %s: %s", path, type(exc).__name__)
                continue
            if session is None:
                continue
            self._count("files_parsed")
            if self.should_import_session(session):
                yield session

    def _collect_task_refs(self) -> List[Tuple[str, Path, str, Path, Path]]:
        refs: List[Tuple[str, Path, str, Path, Path]] = []
        for editor, tasks_dir in self._task_roots():
            try:
                children = sorted(tasks_dir.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            for task_dir in children:
                if not self._is_plain_dir(task_dir):
                    continue
                history = task_dir / "api_conversation_history.json"
                if self._is_plain_file(history):
                    refs.append((editor, tasks_dir, task_dir.name, task_dir, history))
        return refs

    @staticmethod
    def _is_plain_file(path: Path) -> bool:
        try:
            return path.is_file() and not path.is_symlink()
        except OSError:
            return False

    def _load_json(self, path: Path) -> Tuple[Any, Optional[datetime]]:
        try:
            if path.stat().st_size > _MAX_FILE_BYTES:
                self._count_record("skipped_oversize")
                return None, None
        except OSError:
            return None, None
        opened = _open_plain_file(path)
        if opened is None:
            return None, None
        stream, mtime = opened
        try:
            with stream as handle:
                data = json.load(handle)
        except (ValueError, RecursionError, TypeError, OverflowError):
            return None, mtime
        return data, mtime

    def _parse_task_dir(
        self,
        editor: str,
        task_id: str,
        task_dir: Path,
        history_path: Path,
        *,
        qualify: bool,
    ) -> Optional[UnifiedSession]:
        raw, file_mtime = self._load_json(history_path)
        if raw is None:
            return None
        if not isinstance(raw, list):
            self._count_record("unknown_records")
            return None
        if file_mtime is None:
            file_mtime = datetime.fromtimestamp(history_path.stat().st_mtime)

        ui_entries = self._read_ui_messages(task_dir)
        title = self._title_from_ui(ui_entries)
        project_path, native_title = self._read_history_item(task_dir)
        if native_title and not title:
            title = native_title
        if project_path is None:
            project_path = self._task_folder(task_dir) or self._folder_from_history(raw)

        fallback_ts = make_naive(file_mtime)
        ui_ts = self._ui_timestamps(ui_entries, len(raw), fallback_ts)
        messages = self._messages_from_history(raw, ui_ts, fallback_ts)
        if not messages:
            return None

        session_id = task_id
        if qualify:
            session_id = f"{self.tool.value}:{editor}:{task_id}"

        thread_id = make_thread_id(project_path=project_path) if project_path else None
        created_at = messages[0].timestamp
        last_updated = max(m.timestamp for m in messages)
        return UnifiedSession(
            tool=self.tool,
            session_id=session_id,
            created_at=created_at,
            last_updated=last_updated,
            messages=messages,
            project_path=project_path,
            thread_id=thread_id,
            title=title,
            title_source=TitleSource.NATIVE if title else None,
            origin="interactive",
            source_path=str(history_path),
            parser_version=self.PARSER_VERSION,
        )

    def _parse_cli_session(self, path: Path) -> Optional[UnifiedSession]:
        raw, file_mtime = self._load_json(path)
        messages_raw: Any = None
        if isinstance(raw, list):
            messages_raw = raw
        elif isinstance(raw, dict):
            candidate = raw.get("messages")
            if isinstance(candidate, list):
                messages_raw = candidate
            else:
                self._count_record("unknown_records")
                return None
        else:
            alt = path.with_name(f"{path.stem}.messages.json")
            if self._is_plain_file(alt):
                alt_raw, _ = self._load_json(alt)
                if isinstance(alt_raw, list):
                    messages_raw = alt_raw
                else:
                    self._count_record("unknown_records")
                    return None
            else:
                self._count_record("unknown_records")
                return None

        if file_mtime is None:
            file_mtime = datetime.fromtimestamp(path.stat().st_mtime)
        fallback = make_naive(file_mtime)
        ui_ts = [fallback] * len(messages_raw)
        messages = self._messages_from_history(messages_raw, ui_ts, fallback)
        if not messages:
            return None
        session_id = path.name.removesuffix(".json").removesuffix(".messages")
        manifest = path.with_name(f"{session_id}.json")
        details: Any = None
        if manifest != path and self._is_plain_file(manifest):
            details, _ = self._load_json(manifest)
        details = details if isinstance(details, dict) else {}
        project_path = _clean_path(details.get("workspace_root")) or _clean_path(details.get("cwd"))
        return UnifiedSession(
            tool=self.tool,
            session_id=session_id,
            created_at=messages[0].timestamp,
            last_updated=max(m.timestamp for m in messages),
            messages=messages,
            project_path=project_path,
            thread_id=make_thread_id(project_path=project_path) if project_path else None,
            origin="unknown",
            source_path=str(path),
            parser_version=self.PARSER_VERSION,
        )

    def _read_ui_messages(self, task_dir: Path) -> List[Dict[str, Any]]:
        path = task_dir / "ui_messages.json"
        if not self._is_plain_file(path):
            return []
        raw, _ = self._load_json(path)
        if not isinstance(raw, list):
            return []
        return [e for e in raw if isinstance(e, dict)]

    @staticmethod
    def _title_from_ui(entries: List[Dict[str, Any]]) -> Optional[str]:
        for entry in entries:
            if entry.get("type") != "say":
                continue
            kind = entry.get("say")
            if kind not in ("text", "task"):
                continue
            text = entry.get("text")
            if isinstance(text, str) and text.strip():
                return text.strip()[:_MAX_TITLE_CHARS]
        return None

    def _read_history_item(self, task_dir: Path) -> Tuple[Optional[str], Optional[str]]:
        path = task_dir / "history_item.json"
        if not self._is_plain_file(path):
            return None, None
        raw, _ = self._load_json(path)
        if not isinstance(raw, dict):
            return None, None
        workspace = _clean_path(raw.get("workspace"))
        title = _clean_str(raw.get("task"))
        return workspace, title[:_MAX_TITLE_CHARS] if title else None

    def _task_folder(self, task_dir: Path) -> Optional[str]:
        """Cline lists all tasks, with their folder, in ``state/taskHistory.json``."""
        path = task_dir.parent.parent / "state" / "taskHistory.json"
        if path not in self._task_folders:
            raw = self._load_json(path)[0] if self._is_plain_file(path) else None
            self._task_folders[path] = {
                str(item.get("id")): _clean_path(item.get("cwdOnTaskInitialization"))
                for item in (raw if isinstance(raw, list) else [])
                if isinstance(item, dict)
            }
        return self._task_folders[path].get(task_dir.name)

    @classmethod
    def _folder_from_history(cls, history: List[Any]) -> Optional[str]:
        for item in history:
            if isinstance(item, dict) and item.get("role") == "user":
                for details in _ENV_DETAILS_RE.findall(
                    cls._format_user_blocks(item.get("content"))
                ):
                    folder = _CWD_RE.search(details)
                    if folder:
                        return _clean_path(folder.group(1))
        return None

    @staticmethod
    def _ui_timestamps(
        entries: List[Dict[str, Any]], history_len: int, fallback: datetime
    ) -> List[datetime]:
        """Times for the history records, which carry none in Cline, from the chat view.

        ``conversationHistoryIndex`` is the last record stored when the entry was shown: a user
        record, whose answer is the next one (cline ``src/core/task/message-state.ts``).
        """
        shown: Dict[int, List[datetime]] = {}
        for entry in entries:
            index = entry.get("conversationHistoryIndex")
            if isinstance(index, int) and not isinstance(index, bool):
                shown.setdefault(index, []).append(_safe_ts(entry.get("ts"), fallback))
        if not shown:
            if len(entries) != history_len:
                return [fallback] * history_len
            return [_safe_ts(entry.get("ts"), fallback) for entry in entries]
        out: List[datetime] = []
        latest = min(min(times) for times in shown.values())
        for index in range(history_len):
            if index in shown:
                latest = max(latest, min(shown[index]))
            elif index - 1 in shown:
                latest = max(latest, max(shown[index - 1]))
            out.append(latest)
        return out

    def _messages_from_history(
        self,
        history: List[Any],
        ui_ts: List[datetime],
        fallback: datetime,
    ) -> List[UnifiedMessage]:
        messages: List[UnifiedMessage] = []
        calls = OpenCalls()
        xml_calls: List[str] = []
        for index, item in enumerate(history):
            if len(messages) >= _MAX_MESSAGES_PER_TASK:
                break
            if not isinstance(item, dict):
                self._count_record("unknown_records")
                continue
            ts = ui_ts[index] if index < len(ui_ts) else fallback
            if item.get("ts") is not None:
                ts = _safe_ts(item["ts"], ts)
            role = item.get("role")
            if item.get("isSummary") or item.get("isTruncationMarker"):
                text = _clean_user_text(self._format_user_blocks(item.get("content")))
                if text:
                    messages.append(
                        UnifiedMessage(
                            role=Role.INFO,
                            content=_cap_text(text, _MAX_CONTENT_CHARS),
                            timestamp=ts,
                            kind="compaction_summary",
                        )
                    )
            elif role == "user":
                messages.extend(self._user_messages(item.get("content"), ts, calls, xml_calls))
            elif role == "assistant":
                message = self._assistant_message(item, ts, calls, xml_calls)
                if message:
                    messages.append(message)
            elif role in ("tool", "toolResult"):
                content = _cap_text(self._format_tool_result_blocks(item.get("content")))
                messages.append(UnifiedMessage(role=Role.TOOL, content=content, timestamp=ts))
            else:
                self._count_record("unknown_records")
        return messages

    def _user_messages(
        self, blocks: Any, timestamp: datetime, calls: OpenCalls, xml_calls: List[str]
    ) -> List[UnifiedMessage]:
        """One turn may hold tool results and typed text; keep both, results first."""
        turn: List[UnifiedMessage] = []
        typed: List[Any] = []
        for block in self._content_blocks(blocks):
            if isinstance(block, dict) and block.get("type") == "tool_result":
                text = _cap_text(self._format_tool_result_blocks([block]))
                status = _result_status(block, text)
                turn.append(calls.result_message(block.get("tool_use_id"), text, status, timestamp))
            else:
                typed.append(block)
        text = _clean_user_text(self._format_user_blocks(typed))
        header = _XML_RESULT_RE.match(text)
        if header:
            text = _cap_text(text[header.end() :].strip())
            if header.group(1) in _XML_SPOKEN:
                text = _REPLY_TAG_RE.sub("", text).strip()
            else:
                call_id = xml_calls.pop(0) if xml_calls else None
                status = _result_status({}, text)
                turn.append(calls.result_message(call_id, text, status, timestamp))
                text = ""
        xml_calls.clear()  # a call without a result here never gets one
        if text:  # empty: a wrapper-only turn (task/environment tags), not a prompt
            content = _cap_text(text, _MAX_CONTENT_CHARS)
            turn.append(UnifiedMessage(role=Role.USER, content=content, timestamp=timestamp))
        return turn

    @staticmethod
    def _content_blocks(content: Any) -> List[Any]:
        if isinstance(content, list):
            return content
        if isinstance(content, str):
            return [{"type": "text", "text": content}]
        if isinstance(content, dict):
            return [content]
        return []

    @classmethod
    def _format_user_blocks(cls, blocks: Any) -> str:
        parts: List[str] = []
        for block in cls._content_blocks(blocks):
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)

    @classmethod
    def _format_tool_result_blocks(cls, blocks: Any) -> str:
        parts: List[str] = []
        for block in cls._content_blocks(blocks):
            if isinstance(block, dict) and block.get("type") == "tool_result":
                content = block.get("content")
                if isinstance(content, str):
                    parts.append(content)
                elif isinstance(content, list):
                    parts.append(cls._format_user_blocks(content))
                elif content is not None:
                    parts.append(str(content))
            elif isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(parts)

    @staticmethod
    def _call_text(name: str, arguments: Any) -> str:
        rendered: List[str] = []
        if isinstance(arguments, dict):
            for key, value in arguments.items():
                if isinstance(key, str) and not is_secret_field_name(key):
                    rendered.append(f"{key[:100]}={_format_input_value(value)}")
        elif arguments is not None:
            rendered.append(_format_input_value(arguments))
        return call_line(name, (" " + " ".join(rendered)) if rendered else "")

    def _assistant_message(
        self, item: Dict[str, Any], timestamp: datetime, calls: OpenCalls, xml_calls: List[str]
    ) -> Optional[UnifiedMessage]:
        text_parts: List[str] = []
        reasoning_parts: List[str] = []
        tool_calls: List[Dict[str, Any]] = []
        # Roo and Kilo keep reasoning beside the content, or as a record of its own.
        summary = item.get("summary")
        chunks = [item.get("reasoning_content"), item.get("text")]
        chunks += [s.get("text") for s in summary if isinstance(s, dict)] if summary else []
        reasoning_parts += [c for c in chunks if isinstance(c, str) and c]

        def add_call(call_id: Any, name: Any, arguments: Any) -> None:
            call = calls.add(call_record(call_id, name, public_args(arguments)))
            tool_calls.append(call)
            text_parts.append(self._call_text(call["name"], arguments))

        def add_xml_calls(text: str) -> None:
            position = 0
            for match in _XML_CALL_RE.finditer(text):
                name, body = match.groups()
                text_parts.append(text[position : match.start()].strip())
                position = match.end()
                arguments = dict(_XML_PARAM_RE.findall(body))
                if name in _XML_SPOKEN:
                    spoken = arguments.get(_XML_SPOKEN[name])
                    text_parts.append((spoken if isinstance(spoken, str) else body).strip())
                    continue
                xml_calls.append(uuid4().hex)
                add_call(xml_calls[-1], name, arguments)
                tool_calls[-1]["id"] = None  # ours, not one the tool stored
            text_parts.append(text[position:].strip() if position else text)

        for block in self._content_blocks(item.get("content")):
            if not isinstance(block, dict):
                continue
            b_type = block.get("type")
            if b_type == "text":
                text = block.get("text", "")
                if isinstance(text, str) and text:
                    add_xml_calls(text)
            elif b_type in ("thinking", "reasoning"):
                chunk = block.get("thinking") or block.get("reasoning") or block.get("text")
                if isinstance(chunk, str) and chunk:
                    reasoning_parts.append(chunk)
            elif b_type == "tool_use":
                add_call(block.get("id"), block.get("name"), block.get("input"))
        content = _cap_text("\n".join(part for part in text_parts if part), _MAX_CONTENT_CHARS)
        reasoning = "\n".join(reasoning_parts)
        if not (content or reasoning):
            return None
        model = item.get("modelInfo")
        model_id = model.get("id") or model.get("modelId") if isinstance(model, dict) else None
        return UnifiedMessage(
            role=Role.ASSISTANT,
            content=content,
            timestamp=timestamp,
            model=_clean_str(model_id),
            reasoning=_cap_text(reasoning) or None,
            tool_calls=tool_calls,
        )


class ClineExtractor(ClineFamilyExtractor):
    tool = Tool.CLINE


class RooCodeExtractor(ClineFamilyExtractor):
    tool = Tool.ROO_CODE


class KiloCodeExtractor(ClineFamilyExtractor):
    tool = Tool.KILO_CODE
