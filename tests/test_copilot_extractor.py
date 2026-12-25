"""Tests for annuli/extractors/copilot.py.

GitHub Copilot CLI writes one ``.jsonl`` file per session under
``~/.copilot/session-state/``. Each line is a record with a ``type``
(``session.start``, ``session.info``, ``user.message``,
``assistant.message``), a ``timestamp`` and a ``data`` payload.
"""

from __future__ import annotations

import json
from pathlib import Path

from annuli.core.models import Role, Tool
from annuli.extractors.copilot import CopilotCLIExtractor


def _session_state_dir(home: Path) -> Path:
    path = home / ".copilot" / "session-state"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_session(home: Path, name: str, records: list[dict]) -> Path:
    path = _session_state_dir(home) / f"{name}.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    return path


def _basic_records(session_id: str = "sess-001") -> list[dict]:
    return [
        {
            "type": "session.start",
            "timestamp": "2025-06-15T10:00:00",
            "data": {"sessionId": session_id},
        },
        {
            "type": "user.message",
            "id": "u-1",
            "timestamp": "2025-06-15T10:00:05",
            "data": {"content": "How do I list files?"},
        },
        {
            "type": "assistant.message",
            "timestamp": "2025-06-15T10:00:10",
            "data": {"messageId": "a-1", "content": "Use the ls command."},
        },
    ]


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------


def test_not_available_when_no_session_state(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert CopilotCLIExtractor().is_available() is False


def test_available_when_session_state_exists(monkeypatch, tmp_path):
    _session_state_dir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert CopilotCLIExtractor().is_available() is True


def test_extract_sessions_empty_when_unavailable(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert list(CopilotCLIExtractor().extract_sessions()) == []


def test_tool_property_is_copilot_cli(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert CopilotCLIExtractor().tool is Tool.COPILOT_CLI


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def test_parse_basic_session(monkeypatch, tmp_path):
    _write_session(tmp_path, "file-stem", _basic_records("sess-xyz"))
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    assert len(sessions) == 1
    s = sessions[0]
    assert s.tool is Tool.COPILOT_CLI
    # session.start record overrides the filename-derived id.
    assert s.session_id == "sess-xyz"
    assert s.message_count == 2
    assert s.messages[0].role is Role.USER
    assert s.messages[0].content == "How do I list files?"
    assert s.messages[1].role is Role.ASSISTANT
    assert s.messages[1].content == "Use the ls command."


def test_session_id_falls_back_to_filename(monkeypatch, tmp_path):
    """Without a session.start record, the file stem is the session id."""
    records = [
        {
            "type": "user.message",
            "timestamp": "2025-06-15T10:00:00",
            "data": {"content": "a prompt"},
        },
        {
            "type": "assistant.message",
            "timestamp": "2025-06-15T10:00:05",
            "data": {"content": "a reply"},
        },
    ]
    _write_session(tmp_path, "fallback-id", records)
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    assert len(sessions) == 1
    assert sessions[0].session_id == "fallback-id"


def test_message_ids_preserved(monkeypatch, tmp_path):
    _write_session(tmp_path, "ids", _basic_records())
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    msgs = sessions[0].messages
    assert msgs[0].message_id == "u-1"
    assert msgs[1].message_id == "a-1"


def test_project_path_from_session_info(monkeypatch, tmp_path):
    records = [
        {
            "type": "session.start",
            "timestamp": "2025-06-15T10:00:00",
            "data": {"sessionId": "with-folder"},
        },
        {
            "type": "session.info",
            "timestamp": "2025-06-15T10:00:01",
            "data": {"message": "Folder /home/user/cool repo has been added to trust"},
        },
        {
            "type": "user.message",
            "timestamp": "2025-06-15T10:00:05",
            "data": {"content": "a prompt that is long enough"},
        },
        {
            "type": "assistant.message",
            "timestamp": "2025-06-15T10:00:10",
            "data": {"content": "a reply"},
        },
    ]
    _write_session(tmp_path, "folder-sess", records)
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    assert len(sessions) == 1
    assert sessions[0].project_path == "/home/user/cool repo"


def test_assistant_tool_requests_captured(monkeypatch, tmp_path):
    records = [
        {
            "type": "user.message",
            "timestamp": "2025-06-15T10:00:00",
            "data": {"content": "run a shell command for me"},
        },
        {
            "type": "assistant.message",
            "timestamp": "2025-06-15T10:00:05",
            "data": {
                "content": "Running it now.",
                "toolRequests": [
                    {
                        "toolCallId": "call-1",
                        "name": "shell",
                        "arguments": {"command": "ls -la"},
                    }
                ],
            },
        },
    ]
    _write_session(tmp_path, "tooly", records)
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    assert len(sessions) == 1
    assistant = [m for m in sessions[0].messages if m.role is Role.ASSISTANT][0]
    assert len(assistant.tool_calls) == 1
    assert assistant.tool_calls[0]["name"] == "shell"
    assert assistant.tool_calls[0]["id"] == "call-1"
    assert assistant.tool_calls[0]["input"] == {"command": "ls -la"}


def test_assistant_message_with_only_tool_request_kept(monkeypatch, tmp_path):
    """An assistant turn with no text but a tool request is still a message."""
    records = [
        {
            "type": "user.message",
            "timestamp": "2025-06-15T10:00:00",
            "data": {"content": "please read the config file now"},
        },
        {
            "type": "assistant.message",
            "timestamp": "2025-06-15T10:00:05",
            "data": {
                "content": "",
                "toolRequests": [{"toolCallId": "c1", "name": "read_file"}],
            },
        },
    ]
    _write_session(tmp_path, "toolonly", records)
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    assert len(sessions) == 1
    assert sessions[0].message_count == 2


def test_empty_messages_skipped(monkeypatch, tmp_path):
    records = [
        {
            "type": "user.message",
            "timestamp": "2025-06-15T10:00:00",
            "data": {"content": "the only real message here"},
        },
        {
            "type": "assistant.message",
            "timestamp": "2025-06-15T10:00:05",
            "data": {"content": ""},
        },
    ]
    _write_session(tmp_path, "emptyasst", records)
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    assert len(sessions) == 1
    # Empty assistant message with no tool requests is dropped.
    assert sessions[0].message_count == 1


def test_corrupt_lines_skipped(monkeypatch, tmp_path):
    path = _session_state_dir(tmp_path) / "corrupt.jsonl"
    path.write_text(
        json.dumps(
            {
                "type": "user.message",
                "timestamp": "2025-06-15T10:00:00",
                "data": {"content": "valid prompt"},
            }
        )
        + "\nGARBAGE LINE\n"
        + json.dumps(
            {
                "type": "assistant.message",
                "timestamp": "2025-06-15T10:00:05",
                "data": {"content": "valid reply"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    assert len(sessions) == 1
    assert sessions[0].message_count == 2


def test_timestamps_span_first_and_last_record(monkeypatch, tmp_path):
    _write_session(tmp_path, "tsspan", _basic_records())
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    s = sessions[0]
    assert s.created_at <= s.last_updated


def test_extract_multiple_sessions(monkeypatch, tmp_path):
    for i in range(3):
        _write_session(tmp_path, f"sess-{i}", _basic_records(f"id-{i}"))
    monkeypatch.setenv("HOME", str(tmp_path))

    sessions = list(CopilotCLIExtractor().extract_sessions())
    assert len(sessions) == 3
    assert {s.session_id for s in sessions} == {"id-0", "id-1", "id-2"}


# ---------------------------------------------------------------------------
# events.jsonl in a folder per session, as current versions write it (#225)
# ---------------------------------------------------------------------------


def _event(kind: str, second: int, **data) -> dict:
    return {"type": kind, "timestamp": f"2025-06-15T10:00:{second:02d}.000Z", "data": data}


def _write_events(home: Path, session: str, name: str, records: list[dict]) -> None:
    folder = _session_state_dir(home) / session
    folder.mkdir(exist_ok=True)
    text = "\n".join(json.dumps(r) for r in records)
    (folder / name).write_text(text, encoding="utf-8")


def _only_session(home: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("COPILOT_HOME", raising=False)
    [session] = CopilotCLIExtractor().extract_sessions()
    return session


def test_session_folder_with_results_and_reasoning(monkeypatch, tmp_path):
    request = {"toolCallId": "c1", "name": "bash", "arguments": {"command": "make test"}}
    patch = {"toolCallId": "c2", "name": "apply_patch", "arguments": "*** Begin", "type": "custom"}
    view = {"toolCallId": "c3", "name": "view", "arguments": '{"path": "a.py"}'}
    records = [
        _event("session.start", 0, copilotVersion="1.0.98", context={"cwd": "/w/my repo"}),
        _event("user.message", 1, content="Run the tests"),
        _event("assistant.reasoning", 2, reasoningId="r1", content="Tests first."),
        _event(
            "assistant.message",
            3,
            content="",
            messageId="m1",
            model="example-model",
            reasoningText="Tests first.",
            toolRequests=[request, patch, view],
        ),
        _event("tool.execution_start", 4, toolCallId="c1", toolName="bash", arguments={}),
        _event(
            "tool.execution_complete",
            5,
            toolCallId="c1",
            success=False,
            result={"content": "1 failing", "detailedContent": "1 failing\n  date.test"},
            error={"code": "failure", "message": "Command exited with code 1"},
            shellExecution={"exitCode": 1},
        ),
        _event(
            "tool.execution_complete",
            6,
            toolCallId="c2",
            success=True,
            result={"content": "no error, 0 failed"},
        ),
        _event("tool.execution_complete", 7, toolCallId="ghost", success=True, result=None),
        _event("tool.user_requested", 8, toolCallId="c4", toolName="bash", arguments={}),
        _event("user.message", 9, content="skill text", source="skill-tests"),
    ]
    _write_events(tmp_path, "folder-id", "events.jsonl", records)
    session = _only_session(tmp_path, monkeypatch)

    assert session.session_id == "folder-id"
    assert session.project_path == "/w/my repo"
    answer = session.messages[1]
    assert (answer.reasoning, answer.model) == ("Tests first.", "example-model")
    shell, edit, read = answer.tool_calls
    assert shell["output"] == "1 failing\n  date.test\nCommand exited with code 1"
    assert (shell["status"], shell["exit_code"]) == ("failed", 1)
    assert (edit["input"], edit["status"]) == ("*** Begin", "completed")
    assert (read["input"], read["output"], read["status"]) == ({"path": "a.py"}, None, None)
    orphan, own_shell, skill = session.messages[2:]
    assert (orphan.role, orphan.status) == (Role.TOOL, "unmatched")
    assert own_shell.tool_calls[0]["id"] == "c4"
    assert skill.kind == "injected_context"


def test_thinking_of_a_stopped_turn_is_kept_once(monkeypatch, tmp_path):
    records = [
        _event("user.message", 0, content="first"),
        _event("assistant.reasoning", 1, content="plan A"),
        _event("assistant.message", 2, content="answer A", reasoningText="plan A"),
        _event("assistant.reasoning", 3, content="plan A"),
        _event("user.message", 4, content="second"),
        _event("assistant.reasoning", 5, content="plan B"),
        _event("user.message", 6, content="third"),
        _event("assistant.reasoning", 7, content="plan C"),
    ]
    _write_events(tmp_path, "stopped", "events.jsonl", records)
    session = _only_session(tmp_path, monkeypatch)

    assert [(m.role.value, m.content, m.reasoning) for m in session.messages] == [
        ("user", "first", None),
        ("assistant", "answer A", "plan A"),
        ("user", "second", None),
        ("assistant", "", "plan B"),
        ("user", "third", None),
        ("assistant", "", "plan C"),
    ]


def test_archived_journals_come_first_without_the_checkpoint_copy(monkeypatch, tmp_path):
    first = _event("user.message", 1, content="first")
    second = _event("user.message", 2, content="second")
    _write_events(tmp_path, "s", "events.2.jsonl", [second])
    _write_events(tmp_path, "s", "events.1.jsonl", [first])
    head = [{**first, "checkpoint": True}, _event("user.message", 3, content="third")]
    _write_events(tmp_path, "s", "events.jsonl", head)
    session = _only_session(tmp_path, monkeypatch)
    assert [m.content for m in session.messages] == ["first", "second", "third"]


def test_copilot_home_replaces_the_default_folder(monkeypatch, tmp_path):
    folder = tmp_path / "elsewhere" / "session-state" / "s1"
    folder.mkdir(parents=True)
    records = [
        _event("session.start", 0, context={"cwd": "/w/repo"}),
        _event("user.message", 1, content="Run the tests"),
        _event("assistant.message", 2, content="Done.", messageId="m1"),
    ]
    text = "\n".join(json.dumps(r) for r in records)
    (folder / "events.jsonl").write_text(text, encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path / "elsewhere"))
    [session] = CopilotCLIExtractor().extract_sessions()
    assert session.project_path == "/w/repo"
    assert len(session.messages) == 2
