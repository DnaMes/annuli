# SPDX-License-Identifier: MIT
"""Result shapes found in the tools' sources that the audit HOME does not have (#225)."""

from __future__ import annotations

from datetime import datetime

from annuli.core.models import Role
from annuli.extractors.crush import _parse_crush_parts
from annuli.extractors.goose import _parse_row_blocks
from annuli.extractors.qwen import QwenExtractor
from annuli.extractors.tool_records import OpenCalls, call_record
from annuli.extractors.zed import _tool_input, _tool_result_text

NOW = datetime(2026, 1, 1)


def _open(*ids: str) -> tuple[OpenCalls, list[dict]]:
    calls = OpenCalls()
    return calls, [calls.add(call_record(call_id, "run", {})) for call_id in ids]


def test_goose_call_that_could_not_be_read_failed():
    """crates/oi-kit-provider-types/src/conversation/tool_result_serde.rs in block/goose."""
    block = {"type": "toolRequest", "id": "c1", "toolCall": {"status": "error", "error": "bad"}}
    parsed = _parse_row_blocks([block], "assistant", NOW, "text", None, set(), OpenCalls())
    [call] = parsed.main.tool_calls
    assert (call["status"], call["output"]) == ("failed", "bad")


def test_crush_outcome_and_sub_agent_report():
    """internal/message/content.go in charmbracelet/crush."""
    calls, [call] = _open("c1")
    result = {"tool_call_id": "c1", "content": "denied", "is_error": True, "outcome": "denied"}
    report = {"label": "Search", "output": "found it"}
    parts = [
        {"type": "tool_result", "data": result},
        {"type": "sub_agent_report", "data": report},
        {"type": "tool_result", "data": {"tool_call_id": "gone", "content": "late"}},
    ]
    parsed = _parse_crush_parts(parts, "tool", NOW, None, set(), calls)
    assert call["status"] == "cancelled"
    assert [(m.role, m.content, m.status) for m in parsed.extras] == [
        (Role.TOOL, "denied", "cancelled"),
        (Role.INFO, "Search\nfound it", None),
        (Role.TOOL, "late", "unmatched"),
    ]


def test_qwen_result_keeps_every_part_and_a_cancelled_state():
    """packages/core/src/services/chatRecordingService.ts in QwenLM/qwen-code."""
    parts = [
        {"functionResponse": {"id": "c1", "response": {"output": "half", "error": "stopped"}}},
        {"functionResponse": {"id": "c1", "response": {"rows": [1, 2]}}},
    ]
    record = {"message": {"parts": parts}, "toolCallResult": {"status": "cancelled"}}
    expected = ("c1", 'half\nstopped\n{"rows": [1, 2]}', "cancelled")
    assert QwenExtractor()._tool_result(record) == expected


def test_zed_reads_old_and_new_values():
    """crates/language_model_core/src/request.rs in zed-industries/zed."""
    assert _tool_result_text({"Text": "old"}) == "old"
    assert (
        _tool_result_text([{"Text": "a"}, {"Image": {}}, {"type": "text", "text": "b"}]) == "a\nb"
    )
    assert _tool_input({"type": "json", "value": {"path": "a"}}) == {"path": "a"}
    assert _tool_input({"type": "bug", "value": 1}) == {"type": "bug", "value": 1}
