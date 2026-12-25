"""Blocking tool calls and malformed input must not hang or crash the HTTP servers."""

from __future__ import annotations

import asyncio
import threading
import time

import pytest

from annuli.interfaces import web
from annuli.interfaces.mcp_http import create_http_app
from annuli.interfaces.server import MCPServer

HEADERS = {"Host": "127.0.0.1"}
NESTED = "[" * 200_000


def _body(method="tools/call", **extra):
    return {"jsonrpc": "2.0", "id": 7, "method": method, **extra}


@pytest.fixture
def server():
    server = MCPServer()

    async def echo(_args):
        return "ok"

    server.register_tool("echo", "d", {"type": "object"}, echo)
    return server


def test_blocking_tool_is_answered_at_the_deadline_and_keeps_its_slot(server):
    release = threading.Event()

    async def blocked(_args):
        release.wait(20)
        return "late"

    server.register_tool("blocked", "d", {"type": "object"}, blocked)
    client = create_http_app(server, request_timeout=0.3, max_concurrent=1).test_client()
    call = _body(params={"name": "blocked"})
    started = time.monotonic()
    first = client.post("/mcp", json=call, headers=HEADERS)
    assert time.monotonic() - started < 10
    assert first.get_json()["error"]["code"] == -32000
    assert client.post("/mcp", json=call, headers=HEADERS).status_code == 503

    release.set()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        response = client.post("/mcp", json=_body(params={"name": "echo"}), headers=HEADERS)
        if response.status_code == 200:
            break
        time.sleep(0.05)
    assert response.get_json()["result"]["content"][0]["text"] == "ok"


@pytest.mark.parametrize(
    "extra",
    [
        {"params": []},
        {"params": "x"},
        {"params": 5},
        {"params": {"name": ["echo"]}},
        {"params": {"name": "echo", "arguments": []}},
    ],
)
def test_wrong_param_types_are_invalid_params(server, extra):
    response = (
        create_http_app(server).test_client().post("/mcp", json=_body(**extra), headers=HEADERS)
    )
    assert response.status_code == 200
    assert response.get_json()["error"]["code"] == -32602
    assert response.get_json()["id"] == 7


def test_null_params_mean_none(server):
    response = asyncio.run(server.handle_request(_body("tools/list", params=None)))
    assert response["result"]["tools"]
    assert asyncio.run(server.handle_request([1]))["error"]["code"] == -32600


def test_nested_json_is_a_client_error(server):
    mcp = create_http_app(server).test_client()
    response = mcp.post("/mcp", data=NESTED, content_type="application/json", headers=HEADERS)
    assert (response.status_code, response.get_json()["error"]["code"]) == (400, -32700)

    client = web.app.test_client()
    response = client.post(
        "/api/noise-rules/preview", data=NESTED, content_type="application/json", headers=HEADERS
    )
    assert response.status_code == 400


def test_web_body_size_is_bounded():
    client = web.app.test_client()
    response = client.post(
        "/api/noise-rules/preview",
        data=b"x" * (4 * 1024 * 1024 + 1),
        content_type="application/json",
        headers=HEADERS,
    )
    assert response.status_code == 413
