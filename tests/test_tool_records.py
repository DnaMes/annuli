# SPDX-License-Identifier: MIT
"""Shared pairing of tool calls with result records, and how both are shown once (#225)."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from annuli.core.models import Role, UnifiedMessage
from annuli.exporters.tool_calls import canonical_tool_calls
from annuli.extractors.tool_records import OpenCalls, call_record, json_args, public_args
from annuli.formatting.turns import _segments_from_responses
from annuli.interfaces.web_services import group_flat_tool_steps

NOW = datetime(2026, 1, 1)


def test_public_args_drops_secret_fields_at_any_depth():
    args = {"path": "a", "api_key": "x", "env": [{"PASSWORD": "y", "HOME": "/h"}]}
    assert public_args(args) == {"path": "a", "env": [{"HOME": "/h"}]}


def test_json_args_keeps_text_that_is_not_json():
    assert json_args('{"a": 1}') == {"a": 1}
    assert json_args("*** Begin Patch") == "*** Begin Patch"


def test_results_go_to_the_call_with_their_id():
    calls = OpenCalls()
    first = calls.add(call_record("c1", "read", {}))
    second = calls.add(call_record("c2", "bash", {}))
    assert calls.finish("c2", "boom", "failed", exit_code=2) == "failed"
    assert calls.finish("c1", "text about an error", None) == "unknown"
    assert calls.finish("c1", "again", "completed") == "unmatched"
    assert (second["is_error"], second["exit_code"]) == (True, 2)
    assert (first["output"], first["status"]) == ("text about an error", None)


def _rows(content: str = "Reading it."):
    call = {**call_record("c1", "read", {}), "output": "the file", "status": "completed"}
    return [
        UnifiedMessage(role=Role.ASSISTANT, content=content, timestamp=NOW, tool_calls=[call]),
        UnifiedMessage(role=Role.TOOL, content="the file", timestamp=NOW, status="ok"),
        UnifiedMessage(role=Role.TOOL, content="orphan", timestamp=NOW, status="unmatched"),
    ]


def test_markdown_shows_a_paired_output_once_and_keeps_an_orphan():
    for content in ("Reading it.", ""):
        segments = _segments_from_responses(_rows(content))
        outputs = [c["output"] for s in segments for c in s.tool_calls]
        assert outputs == ["the file", "orphan"]


def test_page_hides_a_paired_result_row_but_not_an_orphan():
    for content in ("Reading it.", ""):
        rows = [
            SimpleNamespace(**vars(row), display_role=row.role.value, original_content=None)
            for row in _rows(content)
        ]
        group_flat_tool_steps([{"user": None, "responses": rows}], lambda calls: "cards")
        assert [getattr(r, "merged_into_group", False) for r in rows] == [False, True, False]


def test_export_does_not_print_the_rendering_hint():
    [call] = canonical_tool_calls(_rows()[0])
    assert call.extra == {}
