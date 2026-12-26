"""Harness wrappers and instructions are not the human's prompt (#221)."""

from __future__ import annotations

import json
from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path

import pytest

import annuli_cli
from annuli.core.models import Role, Tool, UnifiedMessage, UnifiedSession
from annuli.exporters.index import IndexBuilder
from annuli.extractors.antigravity import AntigravityExtractor
from annuli.extractors.codex import CodexExtractor
from annuli.extractors.cursor import CursorExtractor
from annuli.extractors.cursor_agent import extract_agent_transcript_sessions
from annuli.interfaces.session_view_prep import at_a_glance
from annuli.interfaces.web_formatting import format_message_content, format_tool_calls
from annuli.interfaces.web_services import enrich_session_for_detail
from annuli.utils.injected import classify_injected_display, split_injected
from annuli.utils.text_processing import format_thinking

_NOW = datetime(2026, 10, 1, 9, 0)
_SKILLS = (
    "<manually_attached_skills>\nThe user has manually attached the following skills.\n"
    "Skill: demo. Prompts arrive in <user_query> tags.\n</manually_attached_skills>\n"
)
_CURSOR_PROMPT = (
    _SKILLS + "<timestamp>Thursday, Oct 1, 2026, 9:15 AM (UTC+2)</timestamp>\n"
    "<user_query>\nplease fix the login form\n</user_query>"
)
_AUTO = (
    "<timestamp>Thursday, Oct 1, 2026, 9:40 AM (UTC+2)</timestamp>\n<user_query>Briefly inform "
    "the user about the task result and perform any follow-up actions (if needed).</user_query>"
)
_ANTIGRAVITY_PROMPT = (
    "<USER_REQUEST>\ncontinue\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\n"
    "The current local time is: 2026-10-01T09:15:00+02:00.\n</ADDITIONAL_METADATA>\n"
    "<USER_SETTINGS_CHANGE>\nThe user changed setting `Model`.\n</USER_SETTINGS_CHANGE>"
)


def _session(tool: Tool, *messages: UnifiedMessage, title: str | None = None) -> UnifiedSession:
    return UnifiedSession(
        tool=tool,
        session_id="wrapped-0001",
        created_at=_NOW,
        last_updated=_NOW,
        messages=list(messages),
        title=title,
    )


def _msg(role: Role, content: str, **kwargs) -> UnifiedMessage:
    return UnifiedMessage(role=role, content=content, timestamp=_NOW, **kwargs)


def _enrich(session: UnifiedSession) -> list[dict]:
    return enrich_session_for_detail(
        session, {}, format_message_content, format_tool_calls, format_thinking
    )


@pytest.mark.parametrize(
    ("tool", "text", "human"),
    [
        ("cursor", _CURSOR_PROMPT, "please fix the login form"),
        ("antigravity", _ANTIGRAVITY_PROMPT, "continue"),
    ],
)
def test_split_keeps_the_prompt_and_the_context(tool, text, human):
    prompt, context = split_injected(tool, text)
    assert prompt == human
    assert "<" in context and human not in context


@pytest.mark.parametrize(
    ("tool", "text"),
    [
        ("cursor", "why does <timestamp>x</timestamp> show up in my log?"),
        ("cursor", "<my_block>keep me</my_block>\nplease"),
        ("claude-code", _CURSOR_PROMPT),
        ("cursor", "<timestamp>never closed, typed by a human"),
    ],
)
def test_split_leaves_human_text_alone(tool, text):
    assert split_injected(tool, text) == (text, "")


def test_split_keeps_tags_typed_inside_the_prompt_and_text_outside_it():
    text = (
        "<USER_REQUEST>\nwhat is <ADDITIONAL_METADATA>a</ADDITIONAL_METADATA>?\n</USER_REQUEST>\n"
        "Comment on the artifact: too small"
    )
    prompt, context = split_injected("antigravity", text)
    assert "<ADDITIONAL_METADATA>a</ADDITIONAL_METADATA>" in prompt
    assert "too small" in prompt and context == ""


@pytest.mark.parametrize(
    ("tool", "text"),
    [("cursor", _CURSOR_PROMPT), ("antigravity", _ANTIGRAVITY_PROMPT)],
)
def test_view_shows_the_prompt_and_folds_the_context(tool, text):
    old_title = "The user has manually attached..." if tool == "cursor" else "continue"
    session = _session(Tool(tool), _msg(Role.USER, text), title=old_title)
    toc = _enrich(session)
    human = split_injected(tool, text)[0]

    assert [entry["text"] for entry in toc] == [human]
    assert at_a_glance(session)["first_prompt"] == human
    assert session.title == human
    card = session.pairs[0]["user"].formatted_content
    assert card.index(human) < card.index("<details") < card.index("Attached context")


def test_cursor_auto_prompt_is_not_a_prompt():
    session = _session(Tool.CURSOR, _msg(Role.USER, _CURSOR_PROMPT), _msg(Role.USER, _AUTO))
    assert len(_enrich(session)) == 1
    assert session.prompt_count == 1


def test_glance_counts_events_or_tool_lines_and_strips_the_path_key():
    content = "[Tool: Read] path=/work/app/main.py limit=80"
    event = {"name": "Read", "status": "completed", "is_error": False}
    for message in (
        _msg(Role.ASSISTANT, content, tool_events=[event]),
        _msg(Role.ASSISTANT, content),  # export Markdown keeps only the line
    ):
        glance = at_a_glance(_session(Tool.CURSOR, message))
        assert glance["tool_calls"] == 1
        assert glance["files_touched"] == ["/work/app/main.py"]


def test_index_outline_skips_wrappers():
    session = _session(
        Tool.ANTIGRAVITY,
        _msg(Role.USER, _ANTIGRAVITY_PROMPT.replace("continue", "add a dark theme")),
    )
    assert IndexBuilder(Path("unused"))._extract_prompt_outline(session) == "add a dark theme"


def test_codex_instructions_are_system_context(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    def record(role: str, text: str) -> str:
        payload = {
            "type": "message",
            "role": role,
            "content": [{"type": "input_text", "text": text}],
        }
        return json.dumps(
            {"type": "response_item", "timestamp": "2026-10-01T07:00:00Z", "payload": payload}
        )

    day = tmp_path / ".codex" / "sessions" / "2026" / "10" / "01"
    day.mkdir(parents=True)
    (day / "rollout-demo.jsonl").write_text(
        "\n".join(
            [
                record("developer", "You are Codex, an agent."),
                record(
                    "user", "# AGENTS.md instructions\n\n<INSTRUCTIONS>\nBe brief.\n</INSTRUCTIONS>"
                ),
                record("user", "rename the helper"),
                record("assistant", "Done."),
            ]
        ),
        encoding="utf-8",
    )
    (session,) = list(CodexExtractor().extract_sessions())

    assert [(m.role, m.kind) for m in session.messages[:3]] == [
        (Role.SYSTEM, "injected_context"),
        (Role.USER, "text"),
        (Role.USER, "text"),
    ]
    # AGENTS without "for <path>" never titles a session, and still counts for the import floor.
    assert session.title == "rename the helper"
    assert session.user_prompt_count == 2
    direct = CodexExtractor().find_session_by_id("rollout-demo")
    assert direct is not None and direct.title == "rename the helper"
    kind = classify_injected_display("codex", "system", session.messages[0].content, {})
    assert (kind.kind, kind.label) == ("event", "System prompt")


@pytest.mark.parametrize("folder", ["/work/demo app", "/work/demo-app", "/work/demo-app (ready)"])
def test_cursor_transcript_gets_prompt_times_and_project(tmp_path, monkeypatch, folder):
    monkeypatch.setenv("HOME", str(tmp_path))
    slug = tmp_path / ".cursor" / "projects" / "work-demo-app"
    transcript = slug / "agent-transcripts" / "abc" / "abc.jsonl"
    transcript.parent.mkdir(parents=True)
    (slug / "worker.log").write_text(
        f"[info] workspacePath=/work/other\n[info] workspacePath={folder}\n", encoding="utf-8"
    )

    def record(role: str, text: str) -> str:
        return json.dumps({"role": role, "message": {"content": [{"type": "text", "text": text}]}})

    transcript.write_text(
        "\n".join(
            [record("user", _CURSOR_PROMPT), record("assistant", "Fixed."), record("user", _AUTO)]
        ),
        encoding="utf-8",
    )
    (session,) = list(extract_agent_transcript_sessions(CursorExtractor()))

    def local(hour: int, minute: int) -> datetime:
        utc = datetime(2026, 10, 1, hour, minute, tzinfo=timezone.utc)
        return utc.astimezone().replace(tzinfo=None)

    assert [m.timestamp for m in session.messages] == [local(7, 15), local(7, 15), local(7, 40)]
    assert session.created_at == local(7, 15)
    assert session.project_path == folder.removesuffix(" (ready)")
    assert session.title == "please fix the login form"
    assert session.user_prompt_count == 1


def test_folding_cursor_auto_prompts_does_not_drop_the_session():
    session = _session(
        Tool.CURSOR,
        _msg(Role.USER, "fix it"),
        _msg(Role.ASSISTANT, "done"),
        _msg(Role.USER, _AUTO, kind="injected_context"),
        _msg(Role.USER, _AUTO, kind="injected_context"),
    )
    assert session.user_prompt_count == 1
    assert CursorExtractor().should_import_session(session)


def test_antigravity_direct_lookup_reads_one_conversation(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    brain = tmp_path / ".gemini" / "antigravity" / "brain"
    for session_id, request in (("one", "add a dark theme"), ("two", "other")):
        logs = brain / session_id / ".system_generated" / "logs"
        logs.mkdir(parents=True)
        records = [
            {
                "type": "USER_INPUT",
                "source": "USER_EXPLICIT",
                "content": f"<USER_REQUEST>\n{request} {n}\n</USER_REQUEST>",
                "created_at": "2026-10-01T07:00:00Z",
                "step_index": n,
            }
            for n in range(3)
        ]
        (logs / "transcript.jsonl").write_text(
            "\n".join(json.dumps(r) for r in records), encoding="utf-8"
        )
    session = AntigravityExtractor().find_session_by_id("one")
    assert session is not None and session.title == "add a dark theme 0"
    assert AntigravityExtractor().find_session_by_id("..") is None


def test_export_rewrites_a_session_a_newer_parser_read(tmp_path, monkeypatch):
    """An unchanged transcript keeps its date, so the newer parser must force the export."""
    out = tmp_path / "out"

    class Extractor:
        tool = Tool.CODEX

        def __init__(self, version: int, text: str) -> None:
            self.version, self.text = version, text

        def is_available(self) -> bool:
            return True

        def extract_sessions(self):
            session = _session(Tool.CODEX, _msg(Role.USER, self.text), title="Same title")
            session.parser_version = self.version
            yield session

    def export(version: int, text: str) -> str:
        monkeypatch.setattr(annuli_cli, "get_all_extractors", lambda: [Extractor(version, text)])
        annuli_cli.cmd_export(Namespace(output_dir=str(out), tool=None, project=None))
        (path,) = out.glob("projects/*/codex/*.md")
        return path.read_text(encoding="utf-8")

    assert "old reading" in export(4, "old reading")
    assert "old reading" in export(4, "ignored: file is current")
    assert "new reading" in export(5, "new reading")


def test_info_records_the_extractor_marked_as_harness_text_are_folded():
    """OpenCode's synthetic parts and the like: not Markdown running through the answer (#224)."""
    session = _session(
        Tool.OPENCODE,
        _msg(Role.USER, "why is the last row dropped?"),
        _msg(Role.INFO, "## Import notes\n\n- file content", kind="injected_context"),
        _msg(Role.INFO, "Compacted: the importer was fixed.", kind="compaction_summary"),
    )
    _enrich(session)
    context, summary = session.pairs[0]["responses"]

    assert context.display_role == "event"
    assert "<h2" not in context.formatted_content
    assert context.formatted_content.startswith("<details")
    assert "Attached context" in context.formatted_content
    assert summary.display_role == "info" and "<details" not in summary.formatted_content


def test_a_thinking_summary_stored_as_text_too_shows_once():
    thought = "The last row is probably lost."
    session = _session(
        Tool.CODEX,
        _msg(Role.USER, "why?"),
        _msg(Role.ASSISTANT, f"💭 {thought}", reasoning=thought),
        _msg(Role.ASSISTANT, "Because of the slice.", reasoning=thought),
    )
    _enrich(session)
    summary, answer = session.pairs[0]["responses"]

    assert thought in summary.formatted_reasoning and summary.formatted_content == ""
    assert "Because of the slice." in answer.formatted_content


@pytest.mark.parametrize(
    ("provider", "names"),
    [
        ("ollama", "Ollama"),
        ("openrouter", "OPENROUTER_API_KEY"),
        ("gemini", "GEMINI_API_KEY"),
        ("claude-cli", "CLI"),
        ("openai-compatible", "ANNULI_LLM_BASE_URL"),
    ],
)
def test_an_unavailable_provider_names_its_own_fix(provider, names):
    from annuli.llm.factory import unavailable_hint

    hint = unavailable_hint(provider)
    assert names in hint
    assert ("GEMINI_API_KEY" in hint) == (provider == "gemini")


def test_html_export_folds_wrappers_and_instructions():
    from annuli.exporters.html import render_session_html

    cursor = render_session_html(_session(Tool.CURSOR, _msg(Role.USER, _CURSOR_PROMPT)))
    body = cursor.split("<body", 1)[1]
    assert body.index("please fix the login form") < body.index("<details><summary>Attached")
    assert "manually_attached_skills" not in body.split("<details", 1)[0]

    thought = "The last row is probably lost."
    codex = render_session_html(
        _session(
            Tool.CODEX,
            _msg(Role.SYSTEM, "You are Codex.", kind="injected_context"),
            _msg(Role.USER, "rename the helper"),
            _msg(Role.ASSISTANT, f"💭 {thought}", reasoning=thought),
        )
    ).split("<body", 1)[1]
    assert "<details><summary>System prompt</summary>" in codex
    assert "You are Codex." not in codex.split("<details", 1)[0]
    assert codex.count(thought) == 1


def test_mcp_messages_carry_the_prompt_not_the_harness_text():
    from annuli.interfaces.api_payloads import serialize_live_session

    session = _session(
        Tool.CODEX,
        _msg(Role.SYSTEM, "You are Codex.", kind="injected_context"),
        _msg(Role.USER, "rename the helper"),
        _msg(Role.ASSISTANT, "Done."),
    )
    agent = serialize_live_session(session, include_messages=True, for_agent=True)["messages"]
    assert [(m["index"], m["content"]) for m in agent] == [
        (0, ""),
        (1, "rename the helper"),
        (2, "Done."),
    ]
    assert agent[0]["context_omitted"] == "System prompt"
    api = serialize_live_session(session, include_messages=True)["messages"]
    assert api[0]["content"] == "You are Codex." and "context_omitted" not in api[0]

    cursor = _session(Tool.CURSOR, _msg(Role.USER, _CURSOR_PROMPT))
    (prompt,) = serialize_live_session(cursor, include_messages=True, for_agent=True)["messages"]
    assert prompt["content"] == "please fix the login form"
    assert prompt["context_omitted"] == "Attached context"


def test_cursor_direct_lookup_reads_one_transcript(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    def record(role: str, text: str) -> str:
        return json.dumps({"role": role, "message": {"content": [{"type": "text", "text": text}]}})

    for slug, session_id, prompt in (
        ("work-a", "one", "add a dark theme"),
        ("work-a", "shared", "first"),
        ("work-b", "shared", "second"),
    ):
        path = (
            tmp_path / ".cursor" / "projects" / slug / "agent-transcripts" / f"{session_id}.jsonl"
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "\n".join(record("user", f"{prompt} {n}") for n in range(3)), encoding="utf-8"
        )

    session = CursorExtractor().find_session_by_id("one")
    assert session is not None and session.title == "add a dark theme 0"
    assert session.parser_version == CursorExtractor.PARSER_VERSION
    assert CursorExtractor().find_session_by_id("shared") is None  # ambiguous: full scan decides
    assert CursorExtractor().find_session_by_id("work-b:shared").title == "second 0"
    assert CursorExtractor().find_session_by_id("missing") is None
