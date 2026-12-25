# SPDX-License-Identifier: MIT
"""Answer text after a ``[Tool: …]`` call stays on the page (#221)."""

from __future__ import annotations

import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import pytest

from annuli.core.models import Role, Tool, UnifiedMessage, UnifiedSession
from annuli.exporters.html import render_session_html
from annuli.exporters.markdown import MarkdownExporter
from annuli.extractors.factory import get_all_extractors
from annuli.extractors.sqlite_common import render_tool_arguments
from annuli.interfaces.session_find import find_session_matches
from annuli.interfaces.session_view_prep import strip_tool_blocks
from annuli.interfaces.web_formatting import format_message_content, format_tool_calls
from annuli.interfaces.web_services import enrich_session_for_detail
from annuli.services.summary_input import SummaryMessage, extract_artifacts, from_unified
from annuli.storage.message_search import search_messages
from annuli.storage.writer import v2_db_path, write_sessions
from annuli.utils.text_processing import format_thinking, format_tool_result, unwrap_text_parts
from annuli.utils.tool_text import OLD_TEXT_LABEL, call_line

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_home  # noqa: E402

NOW = datetime(2026, 12, 24, 10, 0)
_DETAILS_RE = re.compile(r"<details\b.*?</details>", re.DOTALL)


def _visible(page: str) -> str:
    """The page's text outside folded blocks (cards here do not nest more than once)."""
    while True:
        page, count = re.subn(r"<details\b(?:(?!<details\b).)*?</details>", "", page, flags=re.S)
        if not count:
            return html.unescape(re.sub(r"<[^>]+>", "", page))


def _session(tool: Tool, content: str, role: Role = Role.ASSISTANT, **extra) -> UnifiedSession:
    return UnifiedSession(
        tool=tool,
        session_id="call-text",
        created_at=NOW,
        last_updated=NOW,
        messages=[
            UnifiedMessage(role=Role.USER, content="Go", timestamp=NOW),
            UnifiedMessage(role=role, content=content, timestamp=NOW, **extra),
        ],
    )


def _page(session: UnifiedSession) -> str:
    enrich_session_for_detail(
        session, {}, format_message_content, format_tool_calls, format_thinking
    )
    return "".join(
        resp.formatted_content
        for pair in session.pairs
        for resp in pair["responses"]
        if not resp.merged_into_group
    )


# Crush is absent: it stores the call and the answer after it as separate messages.
@pytest.mark.parametrize("tool", ["zed", "goose", "cline", "roo-code", "kilo-code"])
def test_answer_after_a_call_is_prose_exported_and_found(tool, tmp_path, monkeypatch):
    home = tmp_path / "home"
    audit_home.build(home)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
    monkeypatch.chdir(home)
    session = next(
        s for e in get_all_extractors() for s in e.extract_sessions() if s.tool.value == tool
    )
    needle = "trailing newline" if tool == "zed" else "what goes missing"
    content = next(m.content for m in session.messages if needle in m.content)
    assert content.index("[Tool: ") < content.index(needle)  # same stored message

    assert needle in strip_tool_blocks(content)
    markdown = MarkdownExporter(output_dir=str(tmp_path / "out"))._generate_markdown(session)
    assert needle in markdown
    write_sessions(v2_db_path(tmp_path), [session])
    assert search_messages(tmp_path, needle).hits
    page = _page(session)
    assert needle in _visible(page) and OLD_TEXT_LABEL not in page
    assert find_session_matches(session, needle)["matches"]


# Real shapes: an empty second line of the value, and one further down.
_OLD_VALUES = [
    "new_string=### Changed\n\n- **Bunkers** are held <b>\n new_string=## [Unreleased]",
    "contents=# SPDX\n# Copyright\n\n## heading\n\n```\nfence\n```\n- item",
    "command=python3 - << 'PY'\n# comment\nif __name__ == '__main__':\n    go()\nPY",
]


@pytest.mark.parametrize("value", _OLD_VALUES)
def test_old_multi_line_arguments_are_one_verbatim_block(value):
    head, rest = value.split("\n", 1)
    content = f"[Tool: StrReplace] {value}\n[Tool: view] path=b"
    session = _session(Tool.CURSOR, content)
    page = _page(session)

    assert rest.strip("\n") in _visible(page)  # whole, as written, outside any fold
    assert page.count(OLD_TEXT_LABEL) == 1
    assert page.count("tool-action") == 2
    exported = render_session_html(_session(Tool.CURSOR, content))
    markdown = MarkdownExporter(output_dir="unused")._generate_markdown(
        _session(Tool.CURSOR, content)
    )
    for output in (page, exported.split("<body", 1)[1]):
        assert not re.search(r"<(h1|h2|h3|ul|strong)\b", output.split("<pre", 1)[1])
    assert OLD_TEXT_LABEL in markdown and rest.strip("\n") in markdown
    assert find_session_matches(session, rest.split()[-1])["matches"]
    (summary,) = from_unified(_session(Tool.CURSOR, content).messages)[1:]
    assert summary.content.startswith(f"[Tool: StrReplace] {head}")
    assert rest.strip() not in summary.content


def test_structured_record_with_truncated_input_shows_the_rest_verbatim():
    call = {"tool": "apply_patch", "input": {"_truncated": True}, "output": "ok"}
    page = _page(
        _session(Tool.CODEX, "[Tool: apply_patch] *** Begin\n## heading", tool_calls=[call])
    )

    assert "## heading" in _visible(page) and "<h2" not in page


def test_the_tenth_card_shows_its_own_call():
    page = format_message_content(
        "\n".join(call_line("view", f" path=file{i}.py") for i in range(12))
    )

    targets = re.findall(r'<span class="truncate opacity-75">([^<]*)</span>', page)
    assert targets == [f"path=file{i}.py" for i in range(12)]


def test_tool_output_stored_as_text_parts_shows_as_text():
    parts = [
        {"type": "input_text", "text": "Script completed"},
        {"type": "input_text", "text": "x"},
    ]

    card = format_tool_result(json.dumps(parts))

    assert ">Script completed</span>" in card and "input_text" not in card
    for kept in (json.dumps(parts)[:-3], json.dumps([{"type": "image", "url": "u"}])):
        assert unwrap_text_parts(kept) == kept


@pytest.mark.parametrize("tail", ["half a li", "a\\", "a\\u00", "a\\\\"])
def test_a_cut_part_list_still_shows_its_text(tail):
    stored = '[{"type": "input_text", "text": "Script completed\\n' + tail + "\n[truncated]"

    shown = unwrap_text_parts(stored)

    assert shown.startswith("Script completed\n") and shown.endswith("\n[truncated]")
    assert "input_text" not in shown


def test_an_image_part_shows_as_a_placeholder():
    parts = [{"type": "input_text", "text": "Saved"}, {"type": "input_image", "image_url": "data:"}]

    assert unwrap_text_parts(json.dumps(parts)) == "Saved\n[image]"
    assert (
        unwrap_text_parts(json.dumps(parts)[:-3] + "\n[truncated]") == "Saved\n[image]\n[truncated]"
    )


def test_the_bash_fence_is_the_command_and_what_follows_is_answer():
    content = "[Tool: Bash]\n```bash\nls -la\n```\nTwo files."

    assert strip_tool_blocks(content) == "Two files."
    page = format_message_content(content)
    assert "ls -la" not in _DETAILS_RE.sub("", page)
    assert "Two files." in _DETAILS_RE.sub("", page)


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_structured_multi_line_arguments_go_with_their_card(newline):
    patch = newline.join(["*** Begin Patch", "- old", "* new", "x" * 300])
    content = f"[Tool: apply_patch] {patch[:200]}\nPatched it."
    call = {"tool": "apply_patch", "input": patch, "output": "ok"}

    page = _page(_session(Tool.CODEX, content, tool_calls=[call]))

    assert _visible(page).strip() == "Patched it."
    assert strip_tool_blocks("[Tool: Bash]\n```bash\nls\n```\nDone.", []) == "Done."
    keyed = "[Tool: edit] filePath=a, old=1\n2, new=3\n4\nEdited."
    inputs = [{"tool": "edit", "input": {"filePath": "a", "old": "1\n2", "new": "3\n4"}}]
    assert strip_tool_blocks(keyed, inputs) == "Edited."


def test_a_call_record_with_its_output_folds_the_output():
    content = "[Tool: Bash]\n```bash\nls\n```\n# not a heading"

    page = _page(_session(Tool.PI, content, role=Role.TOOL))

    assert "<h1" not in page
    assert "# not a heading" not in _visible(page)
    assert "# not a heading" in page


def test_new_rows_keep_arguments_on_the_header_line_and_the_answer_as_markdown():
    suffix = render_tool_arguments({"command": "cat <<'A'\r\nb\nA"}, lambda key: False)
    content = call_line("Shell", suffix) + "\n- a **point**\n  wrapped onto <b> a second line;"

    assert content.startswith("[Tool: Shell] command=cat <<'A' ⏎ b ⏎ A\u00a0\n\n")
    page = format_message_content(content)
    assert "<strong>point</strong>" in page and OLD_TEXT_LABEL not in page


def test_answer_text_is_not_read_as_the_command():
    message = SummaryMessage(1, "assistant", "[Tool: bash] command=ls\nThe answer.")

    assert extract_artifacts([message]).commands == ("command=ls",)
