#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 André Semek (erdlabs) and contributors
# SPDX-License-Identifier: MIT
"""Build a throwaway HOME with one invented session per tool in its native storage format.

For checking by eye how a session page renders for tools without real data at hand. The
formats are the ones the extractor tests build, so they show the maintainers' reading of
each tool's storage, not a recording of the tool. Usage:

    python scripts/audit_home.py /tmp/annuli-audit-home   # writes and exports

then browse it with the command the script prints.
"""

from __future__ import annotations

import json
import shlex
import sqlite3
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

from demo_home import NOW, isolated_env

PROMPTS = (
    "Why does the tide table importer drop the last row of every file?",
    "Run the importer tests and show me what fails.",
    "Write down the fix in the README so the next person finds it.",
)
THINKING = "The last row is probably lost because the file has no trailing newline."
FILE_TEXT = """## Import notes

The table is split on newlines.
12: rows = text.split("\\n")[:-1]
13: return [parse(row) for row in rows]

- empty files yield no rows
- the header is skipped"""
TEST_TEXT = """$ pytest tests/test_import.py
collected 4 items
tests/test_import.py ..F.
E   assert 23 == 24
## 1 failed, 3 passed
12: assert len(rows) == 24"""
ANSWER = """## Cause

The slice `[:-1]` assumes a trailing newline:

- files **with** one lose an empty string
- files without one lose the last reading

```python
rows = text.splitlines()
```"""
# Said in the same stored message as a tool call, after it.
AFTER_CALL = "Reading the importer first: the **last row** is what goes missing."
ANSWERS = (
    ANSWER,
    "One test fails: `test_last_row` expects 24 rows and gets 23.",
    "Added a **Known pitfalls** section to the README.",
)
READ_ARGS = {"path": "tide/importer.py"}
TEST_ARGS = {"command": "pytest tests/test_import.py"}


def _time(offset_minutes: int = 0):
    return NOW - timedelta(days=1, hours=3) + timedelta(minutes=offset_minutes)


def _iso(minute: int) -> str:
    return _time(minute).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _epoch(minute: int) -> float:
    return _time(minute).timestamp()


def _jsonl(path: Path, records: list[Any]) -> None:
    _text(path, "".join(json.dumps(r) + "\n" for r in records))


def _text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _db(path: Path, tables: dict[str, list[dict[str, Any]]]) -> None:
    """Create one table per key, with the columns of its first row."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    with conn:
        for table, rows in tables.items():
            columns = list(rows[0])
            conn.execute(f"CREATE TABLE {table} ({', '.join(columns)})")
            conn.executemany(
                f"INSERT INTO {table} VALUES ({', '.join('?' * len(columns))})",
                [[row[c] for c in columns] for row in rows],
            )
    conn.close()


def gemini_cli(home: Path, project: Path) -> None:
    def call(cid: str, name: str, args: dict, output: str, status: str = "success") -> dict:
        response = {"id": cid, "name": name, "response": {"output": output}}
        result = [{"functionResponse": response}]
        return {"id": cid, "name": name, "args": args, "result": result, "status": status}

    calls = [
        [call("g1", "read_file", READ_ARGS, FILE_TEXT)],
        [call("g2", "run_shell_command", TEST_ARGS, TEST_TEXT, "error")],
        [],
    ]
    messages = []
    for i, (prompt, answer) in enumerate(zip(PROMPTS, ANSWERS)):
        messages.append(
            {"id": f"u{i}", "timestamp": _iso(i * 5), "type": "user", "content": prompt}
        )
        reply = {"id": f"a{i}", "timestamp": _iso(i * 5 + 2), "type": "gemini", "content": answer}
        if calls[i]:
            reply["toolCalls"] = calls[i]
            reply["thoughts"] = [{"subject": "Plan", "description": THINKING}]
        messages.append(reply)
    header = {
        "sessionId": "audit-gemini-0001",
        "projectHash": "f" * 64,
        "startTime": _iso(0),
        "lastUpdated": _iso(15),
        "kind": "main",
    }
    root = home / ".gemini" / "tmp" / "tide-tracker"
    _jsonl(root / "chats" / "session-audit0001.jsonl", [header, {"$set": {"messages": messages}}])
    _text(root / ".project_root", str(project))


def vscode_copilot(home: Path, project: Path) -> None:
    def tool(cid: str, tool_id: str, minute: int) -> dict:
        return {
            "kind": "toolInvocationSerialized",
            "toolCallId": cid,
            "toolId": tool_id,
            "invocationMessage": {"value": "Working"},
            "isConfirmed": {"type": 1},
            "isComplete": True,
            "startedAt": int(_epoch(minute) * 1000),
            "completedAt": int(_epoch(minute) * 1000) + 800,
        }

    steps = [
        ("copilot_readFile", "read_file", READ_ARGS, FILE_TEXT),
        ("run_in_terminal", "run_in_terminal", TEST_ARGS, TEST_TEXT),
    ]
    ws = home / ".config" / "Code" / "User" / "workspaceStorage" / "audit-ws"
    _text(ws / "workspace.json", json.dumps({"folder": project.as_uri()}))
    state = {
        "version": 3,
        "sessionId": "audit-vscode-0001",
        "creationDate": int(_epoch(0) * 1000),
        "requests": [],
    }
    records: list[dict] = [{"kind": 0, "v": state}]
    for i, (prompt, answer) in enumerate(zip(PROMPTS, ANSWERS)):
        request = {
            "requestId": f"req-{i}",
            "timestamp": int(_epoch(i * 5) * 1000),
            "message": {"text": prompt, "parts": []},
            "modelId": "copilot/example-model",
            "response": [],
        }
        records.append({"kind": 2, "k": ["requests"], "v": [request]})
        response: list[dict] = [{"value": answer}]
        if i < len(steps):
            tool_id, name, args, output = steps[i]
            response = [
                {"kind": "thinking", "value": THINKING, "id": f"th{i}"},
                tool(f"c{i}", tool_id, i * 5 + 1),
                {"value": answer},
            ]
            call = {"id": f"c{i}", "name": name, "arguments": json.dumps(args)}
            metadata = {
                "toolCallRounds": [{"id": f"round-{i}", "response": "", "toolCalls": [call]}],
                "toolCallResults": {f"c{i}": {"content": [{"value": output}]}},
            }
            records.append({"kind": 1, "k": ["requests", i, "result"], "v": {"metadata": metadata}})
        records.append({"kind": 2, "k": ["requests", i, "response"], "v": response})
        done = {"value": 1, "completedAt": int(_epoch(i * 5 + 2) * 1000)}
        records.append({"kind": 1, "k": ["requests", i, "modelState"], "v": done})
    _jsonl(ws / "chatSessions" / "audit-vscode-0001.jsonl", records)


def visual_studio_copilot(home: Path, project: Path) -> None:
    import msgpack

    def call(cid: int, name: str, args: dict, output: str) -> list:
        value = {"ValueContainer": ["string", msgpack.packb(output), False]}
        return [
            7,
            {
                "Id": bytes([cid]),
                "State": "Completed",
                "Status": 1,
                "Function": {"Name": name, "Arguments": [0, {"json": json.dumps(args)}]},
                "Result": [0, {"Value": value}],
            },
        ]

    extra = [
        [
            [10, {"Content": THINKING}],
            call(1, "read_file", {"path": "tide/importer.py"}, FILE_TEXT),
        ],
        [call(2, "run_command_in_terminal", TEST_ARGS, TEST_TEXT)],
        [],
    ]
    records = []
    for i, (prompt, answer) in enumerate(zip(PROMPTS, ANSWERS)):
        records.append([0, {"MessageId": f"u{i}", "Content": [[3, {"Content": prompt}]]}])
        content = [*extra[i], [3, {"Content": answer}]]
        records.append([1, {"MessageId": f"a{i}", "Content": content}])
    header = {
        "Name": "",
        "TimeCreated": msgpack.Timestamp.from_datetime(_time()),
        "TimeUpdated": msgpack.Timestamp.from_datetime(_time(15)),
    }
    solution = home / "source" / "repos" / "TideTracker"
    path = solution / ".vs" / "TideTracker" / "copilot-chat" / "owner" / "sessions"
    path.mkdir(parents=True, exist_ok=True)
    (path / "00000000-0000-4000-8000-000000000001").write_bytes(
        b"".join(msgpack.packb(x, use_bin_type=True) for x in [1, header, *records])
    )


def copilot_cli(home: Path, project: Path) -> None:
    records: list[dict] = []

    def add(kind: str, minute: int, **data: Any) -> None:
        parent = f"e{len(records) - 1}" if records else None
        event = {"type": kind, "id": f"e{len(records)}", "parentId": parent, "data": data}
        records.append({**event, "timestamp": _iso(minute)})

    tools = [("view", READ_ARGS, FILE_TEXT, True), ("bash", TEST_ARGS, TEST_TEXT, False)]
    add(
        "session.start",
        0,
        sessionId="audit-cp-0001",
        copilotVersion="1.0.98",
        startTime=_iso(0),
        context={"cwd": str(project), "branch": "main"},
    )
    for i, (prompt, answer) in enumerate(zip(PROMPTS, ANSWERS)):
        add("user.message", i * 5, content=prompt)
        if i < len(tools):
            name, args, output, success = tools[i]
            add(
                "assistant.message",
                i * 5 + 1,
                messageId=f"t{i}",
                content="",
                model="example-model",
                reasoningText=THINKING,
                toolRequests=[
                    {"toolCallId": f"c{i}", "name": name, "arguments": args, "type": "function"}
                ],
            )
            start = {"toolCallId": f"c{i}", "toolName": name, "arguments": args}
            add("tool.execution_start", i * 5 + 1, **start)
            result: dict[str, Any] = {"toolCallId": f"c{i}", "success": success}
            result["result"] = {"content": output, "detailedContent": output}
            if not success:
                result["shellExecution"] = {"exitCode": 1}
            add("tool.execution_complete", i * 5 + 2, **result)
        add("assistant.message", i * 5 + 2, messageId=f"a{i}", content=answer, toolRequests=[])
    _jsonl(home / ".copilot" / "session-state" / "audit-cp-0001" / "events.jsonl", records)


def aider(home: Path, project: Path) -> None:
    # Aider ends its own lines with two spaces; the answer is written as it is.
    lines = [f"# aider chat started at {_time():%Y-%m-%d %H:%M:%S}", ""]
    notes = [
        "Added tide/importer.py to the chat.",
        "Applied edit to tide/importer.py",
        "Tokens: 2.1k sent, 180 received.",
    ]
    for prompt, answer, note in zip(PROMPTS, ANSWERS, notes):
        lines += [f"#### {prompt}  ", "", answer, "", f"> {note}  ", ""]
    _text(project / ".aider.chat.history.md", "\n".join(lines))


def _cline_like(home: Path, project: Path, extension: str, task_id: str, *, roo: bool) -> None:
    """A task folder: Roo and Kilo store times and native calls, Cline text-form ones as well."""

    def text(value: str) -> dict:
        return {"type": "text", "text": value}

    label = "Workspace" if roo else "Working"
    env = text(
        "<environment_details>\n# VSCode Visible Files\ntide/importer.py\n\n"
        f"# Current {label} Directory ({project}) Files\ntide/\n</environment_details>"
    )
    use = {"type": "tool_use", "id": "t1", "name": "read_file", "input": READ_ARGS}
    done = {"type": "tool_result", "tool_use_id": "t1", "content": [text(FILE_TEXT)]}
    if roo:
        test = {"type": "tool_use", "id": "t2", "name": "execute_command", "input": TEST_ARGS}
        failed = {"type": "tool_result", "tool_use_id": "t2", "content": TEST_TEXT}
        tested = [{**failed, "is_error": True}]
    else:
        command = TEST_ARGS["command"]
        test = text(
            f"<execute_command>\n<command>{command}</command>\n"
            "<requires_approval>false</requires_approval>\n</execute_command>"
        )
        tested = [text(f"[execute_command for '{command}'] Result:"), text(TEST_TEXT)]
    history: list[dict] = [
        {"role": "user", "content": [text(f"<task>\n{PROMPTS[0]}\n</task>"), env]},
        {
            "role": "assistant",
            "content": [{"type": "thinking", "thinking": THINKING}, use, text(AFTER_CALL)],
        },
        {"role": "user", "content": [done, env]},
        {"role": "assistant", "content": [text(ANSWERS[0])]},
        {"role": "user", "content": [text(PROMPTS[1]), env]},
        {"role": "assistant", "content": [test]},
        {"role": "user", "content": [*tested, env]},
        {"role": "assistant", "content": [text(ANSWERS[1])]},
        {"role": "user", "content": [text(PROMPTS[2])]},
        {"role": "assistant", "content": [text(ANSWERS[2])]},
    ]
    storage = home / ".config" / "Code" / "User" / "globalStorage" / extension
    task = storage / "tasks" / task_id
    first = int(_epoch(0) * 1000)
    ui = [{"ts": first, "type": "say", "say": "task", "text": PROMPTS[0]}]
    for index in range(len(history)):
        shown = {"ts": int(_epoch(index) * 1000), "type": "say", "say": "text", "text": "..."}
        if roo:
            history[index]["ts"] = shown["ts"]
        else:  # the index of the last stored record, see cline src/core/task/message-state.ts
            shown["conversationHistoryIndex"] = index - index % 2
        ui.append(shown)
    _text(task / "api_conversation_history.json", json.dumps(history))
    _text(task / "ui_messages.json", json.dumps(ui))
    if roo:
        item = {"id": task_id, "ts": first, "task": PROMPTS[0], "workspace": str(project)}
        _text(task / "history_item.json", json.dumps(item))
    else:
        item = {"id": task_id, "ts": first, "task": PROMPTS[0]}
        item["cwdOnTaskInitialization"] = str(project)
        _text(storage / "state" / "taskHistory.json", json.dumps([item]))


def cline(home: Path, project: Path) -> None:
    _cline_like(home, project, "saoudrizwan.claude-dev", "1740000000001", roo=False)


def roo_code(home: Path, project: Path) -> None:
    _cline_like(home, project, "rooveterinaryinc.roo-cline", "1740000000002", roo=True)


def kilo_code(home: Path, project: Path) -> None:
    _cline_like(home, project, "kilocode.kilo-code", "1740000000003", roo=True)


def goose(home: Path, project: Path) -> None:
    def request(cid: str, name: str, args: dict) -> dict:
        value = {"name": name, "arguments": args}
        return {
            "type": "toolRequest",
            "id": cid,
            "toolCall": {"status": "success", "value": value},
        }

    def response(cid: str, text: str, is_error: bool = False) -> dict:
        value = {"content": [{"type": "text", "text": text}], "isError": is_error}
        return {
            "type": "toolResponse",
            "id": cid,
            "toolResult": {"status": "success", "value": value},
        }

    def text(value: str) -> dict:
        return {"type": "text", "text": value}

    turns = [
        ("user", [text(PROMPTS[0])]),
        (
            "assistant",
            [
                {"type": "thinking", "thinking": THINKING, "signature": "sig"},
                request("c1", "developer__text_editor", READ_ARGS),
                text(AFTER_CALL),
            ],
        ),
        ("user", [response("c1", FILE_TEXT)]),
        ("assistant", [text(ANSWERS[0])]),
        ("user", [text(PROMPTS[1])]),
        ("assistant", [request("c2", "developer__shell", TEST_ARGS)]),
        ("user", [response("c2", TEST_TEXT, True)]),
        ("assistant", [text(ANSWERS[1])]),
        ("user", [text(PROMPTS[2])]),
        ("assistant", [text(ANSWERS[2])]),
    ]
    session = {
        "id": "audit-goose-0001",
        "name": "",
        "working_dir": str(project),
        "created_at": f"{_time():%Y-%m-%d %H:%M:%S}",
        "updated_at": f"{_time(15):%Y-%m-%d %H:%M:%S}",
        "session_type": "user",
        "schedule_id": None,
        "parent_session_id": None,
        "model_config_json": json.dumps({"model_name": "example-model"}),
    }
    messages = [
        {
            "id": i + 1,
            "session_id": session["id"],
            "role": role,
            "content_json": json.dumps(blocks),
            "created_timestamp": int(_epoch(i)),
            "metadata_json": None,
        }
        for i, (role, blocks) in enumerate(turns)
    ]
    path = home / ".local" / "share" / "goose" / "sessions" / "sessions.db"
    _db(path, {"sessions": [session], "messages": messages})


def crush(home: Path, project: Path) -> None:
    def part(kind: str, **data: Any) -> dict:
        return {"type": kind, "data": data}

    def call(cid: str, name: str, args: dict) -> dict:
        data = {"id": cid, "name": name, "input": json.dumps(args), "finished": True}
        return {"type": "tool_call", "data": data}

    def result(cid: str, name: str, output: str, is_error: bool) -> dict:
        data = {"tool_call_id": cid, "name": name, "content": output, "is_error": is_error}
        return {"type": "tool_result", "data": data}

    turns = [
        ("user", [part("text", text=PROMPTS[0])]),
        ("assistant", [part("reasoning", thinking=THINKING), call("c1", "view", READ_ARGS)]),
        ("tool", [result("c1", "view", FILE_TEXT, False)]),
        ("assistant", [part("text", text=ANSWERS[0])]),
        ("user", [part("text", text=PROMPTS[1])]),
        ("assistant", [call("c2", "bash", TEST_ARGS)]),
        ("tool", [result("c2", "bash", TEST_TEXT, True)]),
        ("assistant", [part("text", text=ANSWERS[1])]),
        ("user", [part("text", text=PROMPTS[2])]),
        ("assistant", [part("text", text=ANSWERS[2])]),
    ]
    session = {
        "id": "audit-crush-0001",
        "parent_session_id": None,
        "title": "",
        "created_at": int(_epoch(0)),
        "updated_at": int(_epoch(15)),
    }
    messages = [
        {
            "id": f"m{i}",
            "session_id": session["id"],
            "role": role,
            "parts": json.dumps(parts),
            "model": "example-model" if role == "assistant" else None,
            "created_at": int(_epoch(i)),
            "is_summary_message": 0,
        }
        for i, (role, parts) in enumerate(turns)
    ]
    _db(project / ".crush" / "crush.db", {"sessions": [session], "messages": messages})
    registry = {"projects": [{"path": str(project), "data_dir": ".crush"}]}
    _text(home / ".local" / "share" / "crush" / "projects.json", json.dumps(registry))


def qwen(home: Path, project: Path) -> None:
    sid = "a1b2c3d4-e5f6-4890-abcd-ef1234567890"
    records: list[dict] = []

    def add(rtype: str, role: str, parts: list, **extra: Any) -> None:
        records.append(
            {
                "uuid": f"r{len(records)}",
                "parentUuid": f"r{len(records) - 1}" if records else None,
                "sessionId": sid,
                "timestamp": _iso(len(records)),
                "type": rtype,
                "cwd": str(project),
                "version": "0.4.1",
                "message": {"role": role, "parts": parts},
                **extra,
            }
        )

    tools = [("read_file", READ_ARGS, FILE_TEXT), ("run_shell_command", TEST_ARGS, TEST_TEXT)]
    for i, (prompt, answer) in enumerate(zip(PROMPTS, ANSWERS)):
        add("user", "user", [{"text": prompt}])
        if i < len(tools):
            name, args, output = tools[i]
            call = {"functionCall": {"id": f"fc{i}", "name": name, "args": args}}
            add("assistant", "model", [{"text": THINKING, "thought": True}, call])
            reply = {"id": f"fc{i}", "name": name, "response": {"output": output}}
            add(
                "tool_result",
                "user",
                [{"functionResponse": reply}],
                toolCallResult={"callId": f"fc{i}", "status": ("success", "error")[i]},
            )
        add("assistant", "model", [{"text": answer}])
    _jsonl(home / ".qwen" / "projects" / "tide-tracker" / "chats" / f"{sid}.jsonl", records)


def zed(home: Path, project: Path) -> None:
    def user(uid: str, text: str) -> dict:
        return {"User": {"id": uid, "content": [{"Text": text}]}}

    def agent(blocks: list, results: dict | None = None) -> dict:
        return {"Agent": {"content": blocks, "tool_results": results or {}}}

    def step(
        cid: str, name: str, args: dict, output: str, answer: str, is_error: bool = False
    ) -> dict:
        use = {
            "id": cid,
            "name": name,
            "raw_input": json.dumps(args),
            "input": {"type": "json", "value": args},
            "is_input_complete": True,
        }
        result = {
            "tool_use_id": cid,
            "tool_name": name,
            "is_error": is_error,
            "content": [{"Text": output}],
        }
        blocks = [{"Thinking": {"text": THINKING}}, {"ToolUse": use}, {"Text": answer}]
        return agent(blocks, {cid: result})

    data = {
        "title": "",
        "messages": [
            user("u1", PROMPTS[0]),
            step("c1", "read_file", READ_ARGS, FILE_TEXT, ANSWERS[0]),
            user("u2", PROMPTS[1]),
            step("c2", "terminal", TEST_ARGS, TEST_TEXT, ANSWERS[1], True),
            user("u3", PROMPTS[2]),
            agent([{"Text": ANSWERS[2]}]),
        ],
        "updated_at": _iso(15),
        "model": {"provider": "example", "model": "example-model"},
    }
    row = {
        "id": "audit-zed-0001",
        "summary": "",
        "updated_at": _iso(15),
        "data_type": "json",  # Zed itself compresses with zstd, an optional dependency here
        "data": json.dumps(data).encode("utf-8"),
        "parent_id": None,
        "folder_paths": str(project),
        "created_at": _iso(0),
    }
    _db(home / ".local" / "share" / "zed" / "threads" / "threads.db", {"threads": [row]})


def factory_droid(home: Path, project: Path) -> None:
    records: list[dict] = [
        {
            "type": "session_start",
            "id": "b1b2c3d4-e5f6-4890-abcd-ef1234567890",
            "version": 2,
            "title": "",
            "cwd": str(project),
        }
    ]

    def add(role: str, content: list) -> None:
        n = len(records)
        records.append(
            {
                "type": "message",
                "id": f"m{n}",
                "timestamp": _iso(n),
                "message": {"role": role, "content": content},
            }
        )

    tools = [("Read", READ_ARGS, FILE_TEXT), ("Execute", TEST_ARGS, TEST_TEXT)]
    for i, (prompt, answer) in enumerate(zip(PROMPTS, ANSWERS)):
        add("user", [{"type": "text", "text": prompt}])
        if i < len(tools):
            name, args, output = tools[i]
            use = {"type": "tool_use", "id": f"t{i}", "name": name, "input": args}
            add("assistant", [{"type": "thinking", "thinking": THINKING}, use])
            result = {"type": "tool_result", "tool_use_id": f"t{i}", "is_error": bool(i)}
            body = [{"type": "text", "text": output}] if i == 0 else output  # both are written
            add("user", [{**result, "content": body}])
        add("assistant", [{"type": "text", "text": answer}])
    sid = "b1b2c3d4-e5f6-4890-abcd-ef1234567890"
    _jsonl(home / ".factory" / "sessions" / "tide-tracker" / f"{sid}.jsonl", records)


def hermes(home: Path, project: Path) -> None:
    def row(role: str, content: str, minute: int, **extra: Any) -> dict:
        base = dict.fromkeys(
            ("tool_call_id", "tool_calls", "tool_name", "reasoning", "reasoning_content")
        )
        base.update(
            session_id="audit-hermes-0001",
            role=role,
            content=content,
            timestamp=_epoch(minute),
            active=1,
            compacted=0,
            _compressed_summary=0,
            message_uid=f"{role}-{minute}",
        )
        return {**base, **extra}

    def calls(cid: str, name: str, args: dict) -> str:
        function = {"name": name, "arguments": json.dumps(args)}
        return json.dumps([{"id": cid, "call_id": cid, "type": "function", "function": function}])

    # A tool reports its outcome inside its own JSON; plain text has none.
    test_run = json.dumps({"output": TEST_TEXT, "exit_code": 1, "error": None})
    messages = [
        row("user", PROMPTS[0], 0),
        row(
            "assistant",
            "",
            1,
            reasoning=THINKING,
            reasoning_content=THINKING,
            tool_calls=calls("c1", "read_file", READ_ARGS),
        ),
        row("tool", FILE_TEXT, 2, tool_call_id="c1", tool_name="read_file"),
        row("assistant", ANSWERS[0], 3),
        row("user", PROMPTS[1], 5),
        row("assistant", "", 6, tool_calls=calls("c2", "terminal", TEST_ARGS)),
        row("tool", test_run, 7, tool_call_id="c2", tool_name="terminal"),
        row("assistant", ANSWERS[1], 8),
        row("user", PROMPTS[2], 10),
        row("assistant", ANSWERS[2], 11),
    ]
    session = {
        "id": "audit-hermes-0001",
        "source": "cli",
        "title": "",
        "cwd": str(project),
        "git_branch": "main",
        "model": "example-model",
        "started_at": _epoch(0),
        "ended_at": _epoch(15),
        "last_activity_at": _epoch(15),
        "parent_session_id": None,
    }
    numbered = [{"id": i, **message} for i, message in enumerate(messages, 1)]
    _db(home / ".hermes" / "state.db", {"sessions": [session], "messages": numbered})


WRITERS = (
    gemini_cli,
    vscode_copilot,
    visual_studio_copilot,
    copilot_cli,
    aider,
    cline,
    roo_code,
    kilo_code,
    goose,
    crush,
    qwen,
    zed,
    factory_droid,
    hermes,
)


def build(home: Path) -> None:
    """Write one session per tool under ``home``."""
    project = home / "code" / "tide-tracker"
    project.mkdir(parents=True, exist_ok=True)
    for write in WRITERS:
        write(home, project)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    target = Path(sys.argv[1]).expanduser().resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        sys.exit(f"Refusing to write into {target}: not an empty directory")
    build(target)
    cli = Path(__file__).resolve().parents[1] / "annuli_cli.py"
    env = isolated_env(target)
    # cwd matters: the Visual Studio extractor also scans the current directory.
    subprocess.run([sys.executable, str(cli), "export", "--all"], env=env, cwd=target, check=True)
    pairs = " ".join(
        f"{k}={shlex.quote(v)}" for k, v in env.items() if k == "HOME" or k.startswith("XDG_")
    )
    print(f"Audit archive ready. Browse it with:\n  env {pairs} annuli-web --port 5084")
