# SPDX-License-Identifier: MIT
"""Regressions from the per-tool readability audit (#221), and the coverage tables."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

from annuli.core.models import Role, Tool
from annuli.extractors.factory import get_all_extractors
from annuli.utils.formatting import format_message
from annuli.utils.text_processing import format_tool_result

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_home  # noqa: E402

LEGACY_WITHOUT_EXTRACTOR = {Tool.WARP, Tool.KIMI}


@pytest.fixture(scope="module")
def sessions(tmp_path_factory):
    """Every invented audit session, read back by its real extractor."""
    home = tmp_path_factory.mktemp("audit-home")
    audit_home.build(home)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HOME", str(home))
        patch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))
        patch.delenv("ANNULI_MIN_USER_PROMPTS", raising=False)
        patch.chdir(home)
        found = {}
        for extractor in get_all_extractors():
            for session in extractor.extract_sessions():
                found[session.tool.value] = session
    return found


def test_audit_home_yields_one_session_per_writer(sessions):
    expected = {write.__name__.replace("_", "-") for write in audit_home.WRITERS}
    assert set(sessions) == expected
    for session in sessions.values():
        assert session.user_prompt_count == 3, session.tool


@pytest.mark.parametrize("tool", ["cline", "roo-code", "kilo-code"])
def test_tool_results_survive_the_environment_details_block(sessions, tool):
    results = [m.content for m in sessions[tool].messages if m.role == Role.TOOL]
    assert len(results) == 2
    assert "## Import notes" in results[0]
    assert "environment_details" not in "".join(results)


def test_gemini_tool_output_is_text_not_json(sessions):
    outputs = [c["output"] for m in sessions["gemini-cli"].messages for c in m.tool_calls]
    assert outputs == [audit_home.FILE_TEXT, audit_home.TEST_TEXT]
    assert not any(audit_home.THINKING in m.content for m in sessions["gemini-cli"].messages)


# Tools whose store reports no outcome for the first call: Hermes reads a file as plain text.
@pytest.mark.parametrize(
    ("tool", "statuses"),
    [
        ("vscode-copilot", ["completed", "completed"]),
        ("copilot-cli", ["completed", "failed"]),
        ("cline", ["completed", "completed"]),
        ("roo-code", ["completed", "failed"]),
        ("kilo-code", ["completed", "failed"]),
        ("goose", ["completed", "failed"]),
        ("crush", ["completed", "failed"]),
        ("qwen", ["completed", "failed"]),
        ("zed", ["completed", "failed"]),
        ("factory-droid", ["completed", "failed"]),
        ("hermes", [None, "failed"]),
    ],
)
def test_calls_keep_input_output_and_reported_status(sessions, tool, statuses):
    session = sessions[tool]
    read, test = [c for m in session.messages for c in m.tool_calls]
    assert read["input"] == audit_home.READ_ARGS
    assert test["input"]["command"] == audit_home.TEST_ARGS["command"]
    assert read["output"] == audit_home.FILE_TEXT
    assert "1 failed, 3 passed" in test["output"]
    assert [read["status"], test["status"]] == statuses
    assert session.project_path
    assert any(audit_home.THINKING in (m.reasoning or "") for m in session.messages)
    assert not any(audit_home.THINKING in m.content for m in session.messages)


@pytest.mark.parametrize("tool", ["cline", "roo-code", "kilo-code"])
def test_task_records_have_their_own_times(sessions, tool):
    times = [m.timestamp for m in sessions[tool].messages if m.role != Role.TOOL]
    assert times == sorted(times)
    assert len(set(times)) > 5


def test_qwen_ends_at_its_last_record_not_at_the_file_time(sessions):
    session = sessions["qwen"]
    assert session.last_updated == max(m.timestamp for m in session.messages)


def test_markdown_normalisation_leaves_blank_lines_emphasis_and_code_alone():
    source = (
        "Intro:\n\n- a\n  - nested\n\n**Bold** start\n\n*em* start\n\n---\n\n"
        "```diff\n-    old\n+    new\n#include <x>\n```"
    )
    assert format_message(source, tool="vscode-copilot") == source
    assert format_message("* one\n  * two", tool="codex") == "- one\n  - two"


def test_markdown_list_in_a_file_is_not_labelled_as_a_diff():
    assert "diff +" not in format_tool_result("## Notes\n\n- one\n- two")
    assert "diff +0/-1" in format_tool_result("@@ -1 +0,0 @@\n-gone")


def test_session_page_styles_headings_and_lists():
    css = (ROOT / "annuli" / "templates" / "base.html").read_text(encoding="utf-8")
    assert ".prose ul { list-style: disc; }" in css
    assert ".prose h2 {" in css


def test_every_tool_has_a_coverage_row_and_a_readme_row():
    coverage = (ROOT / "docs" / "TOOL-COVERAGE.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    readme = readme.split("## Supported tools", 1)[1].split("\n## ", 1)[0]
    supported = {t.value for t in Tool if t not in LEGACY_WITHOUT_EXTRACTOR}

    def rows(text: str) -> dict[str, list[str]]:
        found = {}
        for line in text.splitlines():
            match = re.match(r"\| `([a-z0-9-]+)` \|(.*)\|\s*$", line)
            if match:
                found[match.group(1)] = [c.strip() for c in match.group(2).split("|")]
        return found

    covered, listed = rows(coverage), rows(readme)
    assert set(covered) == supported
    assert set(listed) == supported
    for tool in supported:  # README's last column repeats the coverage evidence
        assert listed[tool][-1] == covered[tool][0], tool
