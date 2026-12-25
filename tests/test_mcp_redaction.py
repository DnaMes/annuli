"""MCP results carry no archived secret unless the user turned redaction off."""

from __future__ import annotations

import asyncio
import json

import pytest

from annuli.interfaces.mcp_redaction import redact_tool_result
from annuli.interfaces.server import MCPServer

KEY = "sk-ant-api03-" + "A" * 40


def _call(payload) -> str:
    server = MCPServer()

    async def handler(_args):
        return payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)

    server.register_tool("t", "d", {"type": "object"}, handler)
    request = {"id": 1, "method": "tools/call", "params": {"name": "t", "arguments": {}}}
    return asyncio.run(server.handle_request(request))["result"]["content"][0]["text"]


@pytest.mark.parametrize(
    "payload",
    [
        {"messages": [{"content": f"my key is {KEY} ok"}]},
        {"messages": [{"tool_calls": [{"input": {"env": {"deep": [{"x": KEY}]}}}]}]},
        {"results": [{"title": KEY, "snippet": f"key «sk»-«ant»{KEY[6:]} end"}]},
        {"tool_calls": [{"input": {"password": KEY}}]},
        {KEY: 1},
        f"plain text {KEY}",
    ],
)
def test_secrets_are_removed(payload):
    text = _call(payload)
    assert "A" * 40 not in text
    assert "[REDACTED:" in text
    if isinstance(payload, dict):
        json.loads(text)


def test_opt_out(monkeypatch):
    monkeypatch.setenv("ANNULI_MCP_REDACT", "0")
    assert KEY in _call({"content": KEY})


def test_ordinary_results_are_returned_unchanged():
    text = json.dumps(
        {
            "id": "5a1f2c3d-0000-4000-8000-1234567890ab",
            "thread_id": "project:" + "a" * 64,
            "snippet": "the «token» budget «password» reset page",
            "tokens": 12,
        },
        indent=2,
        ensure_ascii=False,
    )
    assert redact_tool_result(text) == text
