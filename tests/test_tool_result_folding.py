"""Tool results render folded and preformatted, never as Markdown (#221)."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import pytest

from annuli.core.models import Role, Tool, UnifiedMessage, UnifiedSession
from annuli.exporters.html import render_session_html
from annuli.exporters.markdown import MarkdownExporter
from annuli.interfaces.session_find import find_session_matches
from annuli.interfaces.web_formatting import (
    format_message_content,
    format_tool_calls,
)
from annuli.interfaces.web_services import enrich_session_for_detail
from annuli.utils.text_processing import format_thinking

_OUTPUT = "Read file /x.py, lines 1-4\n## heading\n1: foo\n\n\n\n<script>error</script>"
_TOOLS = [(Tool.OPENCODE, "read"), (Tool.ANTIGRAVITY, "view_file"), (Tool.PI, "bash")]
_CARD_RE = re.compile(r'<details class="action-block tool-result [^>]*>')


def _session(tool: Tool, assistant_text: str, output: str = _OUTPUT, is_error: bool = False):
    now = datetime(2026, 12, 24, 10, 0)
    event = {"name": dict(_TOOLS)[tool], "status": "completed", "is_error": is_error}
    return UnifiedSession(
        tool=tool,
        session_id="tool-results",
        created_at=now,
        last_updated=now,
        messages=[
            UnifiedMessage(role=Role.USER, content="Go", timestamp=now),
            UnifiedMessage(
                role=Role.ASSISTANT, content=assistant_text, timestamp=now, tool_events=[event]
            ),
            UnifiedMessage(role=Role.TOOL, content=output, timestamp=now),
        ],
    )


def _detail_html(session: UnifiedSession) -> str:
    enrich_session_for_detail(
        session, {}, format_message_content, format_tool_calls, format_thinking
    )
    return "".join(
        resp.formatted_content
        for pair in session.pairs
        for resp in pair["responses"]
        if not resp.merged_into_group
    )


@pytest.mark.parametrize(("tool", "name"), _TOOLS)
def test_result_after_prose_is_folded_and_verbatim(tool, name):
    session = _session(tool, f"I will read it.\n[Tool: {name}] path=/x.py")
    html = _detail_html(session)

    cards = _CARD_RE.findall(html)
    assert len(cards) == 1
    assert " open" not in cards[0]
    assert "<h2" not in html
    assert "<script>" not in html
    # Verbatim in <pre>: blank lines survive, markup is escaped.
    assert "## heading\n1: foo\n\n\n\n&lt;script&gt;error&lt;/script&gt;</code></pre>" in html
    assert re.search(r"Tool result · \w+", html)
    assert find_session_matches(session, "## heading")["matches"]


@pytest.mark.parametrize(("tool", "name"), _TOOLS)
def test_result_attached_to_its_call_stays_closed_despite_the_word_error(tool, name):
    html = _detail_html(_session(tool, f"[Tool: {name}] path=/x.py"))

    cards = _CARD_RE.findall(html)
    assert len(cards) == 1
    assert " open" not in cards[0]
    assert "<h2" not in html


def test_attached_result_of_a_failed_call_still_opens():
    html = _detail_html(_session(Tool.PI, "[Tool: bash] command=false", is_error=True))

    assert " open" in _CARD_RE.findall(html)[0]


def test_summary_skips_antigravity_timestamps():
    output = "Created At: 2026-12-24T10:00:00\nCompleted At: 2026-12-24T10:00:01\nFile Path: /x"
    html = _detail_html(_session(Tool.ANTIGRAVITY, "Reading.\n[Tool: view_file] a=1", output))

    assert '<span class="truncate opacity-75">File Path: /x</span>' in html


@pytest.mark.parametrize(("tool", "name"), _TOOLS)
def test_exports_keep_the_result_preformatted(tool, name):
    session = _session(tool, f"I will read it.\n[Tool: {name}] path=/x.py")

    standalone = render_session_html(session)
    assert "<h2" not in standalone
    assert "<script>" not in standalone
    assert "<pre><code>Read file /x.py, lines 1-4\n## heading\n1: foo" in standalone

    markdown = MarkdownExporter(Path("."))._generate_markdown(session)
    assert re.search(r"```text\nRead file /x\.py, lines 1-4\n## heading\n1: foo", markdown)
