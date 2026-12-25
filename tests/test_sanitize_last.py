"""Message HTML: nothing edits it after the sanitiser, and it cannot dress up as the UI."""

from __future__ import annotations

import re
from datetime import datetime

import pytest

from annuli.core.models import Role, Tool, UnifiedMessage, UnifiedSession
from annuli.interfaces.web_formatting import format_message_content, format_tool_calls
from annuli.interfaces.web_services import (
    _clean_rendered_noise,
    _clean_transcript_noise,
    enrich_session_for_detail,
)
from annuli.utils.html_sanitize import sanitize_html
from annuli.utils.text_processing import format_thinking


def _render(content: str, role: Role = Role.ASSISTANT) -> str:
    message = UnifiedMessage(role=role, content=content, timestamp=datetime(2026, 1, 1))
    session = UnifiedSession(
        tool=Tool.CLAUDE_CODE,
        session_id="s",
        created_at=datetime(2026, 1, 1),
        last_updated=datetime(2026, 1, 1),
        messages=[message],
    )
    enrich_session_for_detail(
        session, {}, format_message_content, format_tool_calls, format_thinking
    )
    return message.formatted_content


@pytest.mark.parametrize("role", [Role.USER, Role.ASSISTANT])
@pytest.mark.parametrize(
    "href",
    [
        "java[Tool [Tool Result]Result]script:x()",
        "java[tool result]script:x()",
        "java\nPrompt\nscript:x()",
        "java\nNo files found\nscript:x()",
    ],
)
def test_noise_removal_cannot_build_a_script_link(role, href):
    rendered = _render(f'open <a href="{href}">here</a>', role)
    for value in re.findall(r'href="([^"]*)"', rendered):
        assert not re.sub(r"\s", "", value).lower().startswith("javascript:"), rendered


def test_noise_removal_never_edits_a_tag():
    tag = '<a title="[Tool Result] &lt;local-command-x" href="https://a.example/">'
    assert _clean_rendered_noise(f"{tag}[Tool Result]b</a>") == f"{tag}b</a>"
    noisy = "<p>a</p>\nPrompt\n[Tool Result]\n<pre>x</pre>\nNo files found\n<p>Prompt</p>"
    assert _clean_rendered_noise(noisy) == _clean_transcript_noise(noisy)


def test_message_cannot_use_layout_classes():
    overlay = '<div class="fixed inset-0 z-50 bg-white tool-row"><p>Sign in</p></div>'
    assert _render(overlay) == '<div class="tool-row"><p>Sign in</p></div>'
    assert 'class="' not in sanitize_html(
        '<pre class="fixed"><code class="absolute">x</code></pre>'
    )


def test_generated_markup_keeps_its_classes():
    card = format_tool_calls(
        [{"name": "Edit", "input": {"file_path": "a.py", "old_string": "a", "new_string": "b"}}]
        + [{"name": "Bash", "input": {"command": "ls"}, "output": "x\n" * 60, "is_error": True}]
    )
    for source in (card, format_thinking("why"), format_message_content("```python\nx=1\n```")):
        wanted = {c for value in re.findall(r'class="([^"]*)"', source) for c in value.split()}
        kept = sanitize_html(source)
        # The chevron sits on a tag the allowlist never had.
        assert wanted and wanted - {"action-chevron"} == {
            c for value in re.findall(r'class="([^"]*)"', kept) for c in value.split()
        }
