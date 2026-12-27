import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional, Tuple
from urllib.parse import unquote

from ..core.models import Tool, UnifiedSession
from ..utils.home_discovery import discover_home_marker_paths
from ..utils.paths import make_thread_id
from .base import BaseExtractor
from .vscode_requests import epoch_ms, replay, request_messages, unknown_parts

logger = logging.getLogger(__name__)


class VSCodeCopilotExtractor(BaseExtractor):
    """Extract chat history from VSCode Copilot (workspace chatSessions)."""

    PARSER_VERSION = 2

    # A single VSCode chat session file is parsed whole (json.load / readlines).
    # A degenerate multi-hundred-MB conversation spikes RSS ~10x its file size
    # during parse (a 139 MB file drove VmHWM to ~1.2 GB), which dominated the
    # reload peak (#96). Skip files above this cap — logged, never silent — so
    # peak memory stays bounded regardless of one runaway conversation.
    MAX_SESSION_FILE_BYTES = 25 * 1024 * 1024  # 25 MB

    def __init__(self):
        self.workspace_storage = Path.home() / ".config" / "Code" / "User" / "workspaceStorage"
        self.workspace_roots = self._discover_workspace_roots()
        self.MIN_MESSAGES = 1  # VSCode sessions often have only 1-2 exchanges
        self.MIN_CONTENT_SIZE = 50

    def _discover_workspace_roots(self):
        roots = [self.workspace_storage]
        for candidate in discover_home_marker_paths(".config/Code/User/workspaceStorage"):
            if candidate not in roots:
                roots.append(candidate)
        return [root for root in roots if root.exists()]

    @property
    def tool(self) -> Tool:
        return Tool.VSCODE_COPILOT

    def is_available(self) -> bool:
        return len(self.workspace_roots) > 0

    def source_description(self) -> str:
        return (
            "~/.config/Code/User/workspaceStorage/*/chatSessions/*.json, "
            "~/.config/Code/User/workspaceStorage/*/chatSessions/*.jsonl, "
            "~/.config/Code/User/globalStorage/emptyWindowChatSessions/*"
        )

    def _get_workspace_project(self, workspace_dir: Path) -> Optional[str]:
        """Try to get project path from workspace.json."""
        workspace_json = workspace_dir / "workspace.json"
        if workspace_json.exists():
            try:
                with open(workspace_json, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    folder = data.get("folder") if isinstance(data, dict) else None
                    if isinstance(folder, str) and folder.startswith("file://"):
                        return unquote(folder[7:])  # a file:// URI is percent-encoded
            except (OSError, json.JSONDecodeError, ValueError, TypeError):
                return None
        return None

    def extract_sessions(self) -> Iterator[UnifiedSession]:
        if not self.is_available():
            return

        for chat_dir, project_path in self._chat_dirs():
            for session_file in [*chat_dir.glob("*.json"), *chat_dir.glob("*.jsonl")]:
                self._count("files_matched")
                try:
                    size = session_file.stat().st_size
                except OSError:
                    size = 0
                if size > self.MAX_SESSION_FILE_BYTES:
                    # Parsing this whole file would spike RSS ~10x its size
                    # (#96). Drop it, loudly — not a silent filter.
                    logger.warning(
                        "Skipping oversized VSCode session %s (%.0f MB > %.0f MB cap)",
                        session_file.name,
                        size / 1024 / 1024,
                        self.MAX_SESSION_FILE_BYTES / 1024 / 1024,
                    )
                    self._record_skip("oversized_session_file")
                    continue
                try:
                    session = self._parse_session(session_file, project_path)
                    self._count("files_parsed")

                    if self.should_import_session(session):
                        yield session
                except Exception as e:
                    logger.warning("Failed to parse VSCode session %s: %s", session_file, e)

    def _chat_dirs(self) -> Iterator[Tuple[Path, Optional[str]]]:
        """Folders with chat sessions, and the project of each workspace."""
        for root in self.workspace_roots:
            for workspace_dir in root.iterdir():
                chat_dir = workspace_dir / "chatSessions"
                if chat_dir.is_dir():
                    yield chat_dir, self._get_workspace_project(workspace_dir)
            # Chats of a window without a folder.
            chat_dir = root.parent / "globalStorage" / "emptyWindowChatSessions"
            if chat_dir.is_dir():
                yield chat_dir, None

    def _parse_session(self, path: Path, project_path: Optional[str]) -> UnifiedSession:
        """Parse a chat session file: ``.jsonl`` is a mutation log, ``.json`` the plain state."""
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            if path.suffix == ".jsonl":
                data, unknown = replay(f)
            else:
                data, unknown = json.load(f), 0

        created_at = epoch_ms(data.get("creationDate"))
        fallback = created_at or datetime.fromtimestamp(path.stat().st_mtime)
        messages = []
        for request in data.get("requests") or []:
            if isinstance(request, dict):
                messages.extend(request_messages(request, fallback))
                unknown += unknown_parts(request)
        if unknown:
            self._count("records_unknown", unknown)

        times = [message.timestamp for message in messages] or [fallback]
        session_id = data.get("sessionId") if path.suffix == ".jsonl" else None
        return UnifiedSession(
            tool=Tool.VSCODE_COPILOT,
            session_id=session_id or path.stem,
            created_at=created_at or min(times),
            last_updated=max(times),
            messages=messages,
            project_path=project_path,
            thread_id=make_thread_id(project_path=project_path),
            title=data.get("customTitle") or data.get("title"),
            source_path=str(path),
        )
