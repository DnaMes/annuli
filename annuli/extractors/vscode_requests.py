# SPDX-License-Identifier: MIT
"""VS Code's stored chat model: replay of the ``.jsonl`` log, and one request's messages.

Format source: microsoft/vscode ``src/vs/workbench/contrib/chat/common/model/`` —
``objectMutationLog.ts`` (log records), ``chatModel.ts`` (request fields); tool arguments and
outputs are in the ``toolCallRounds`` metadata of microsoft/vscode-copilot-chat.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..core.models import Role, UnifiedMessage
from ..utils.datetime import make_naive
from .tool_records import call_record, json_args

# isConfirmed.type values that mean the tool never ran (ToolConfirmKind).
_NOT_RUN = {0: "denied", 5: "skipped"}


def _container(state: Any, path: List[Any]) -> Any:
    for key in path:
        state = state[key]
    return state


def _apply(state: Dict[str, Any], entry: Dict[str, Any]) -> None:
    """Apply one Set (1), Push (2) or Delete (3) record to the state."""
    *parents, key = entry["k"]
    target = _container(state, parents)
    kind, value = entry["kind"], entry.get("v")
    if kind == 1:
        if isinstance(target, list) and key == len(target):
            target.append(value)
        else:
            target[key] = value
    elif kind == 2:
        if isinstance(target, dict):
            target.setdefault(key, [])
        items = target[key]
        if isinstance(entry.get("i"), int):
            del items[entry["i"] :]
        items.extend(value or [])
    else:
        del target[key]


def _apply_without_path(state: Dict[str, Any], values: List[Any]) -> int:
    """Push records without a path, as older Annuli fixtures have them: by their shape."""
    unknown = 0
    for value in values:
        if isinstance(value, dict) and "requestId" in value and "message" in value:
            state["requests"].append(value)
        elif state["requests"] and isinstance(value, dict):
            state["requests"][-1].setdefault("response", []).append(value)
        else:
            unknown += 1
    return unknown


def replay(lines: Iterable[str]) -> Tuple[Dict[str, Any], int]:
    """Final chat state of a mutation log, and how many records could not be applied."""
    state: Dict[str, Any] = {"requests": []}
    unknown = 0
    for line in lines:
        try:
            entry = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(entry, dict):
            continue
        kind, value, path = entry.get("kind"), entry.get("v"), entry.get("k")
        if kind == 0 and isinstance(value, dict):
            state = value
            if not isinstance(state.get("requests"), list):
                state["requests"] = []
        elif kind in (1, 2, 3) and isinstance(path, list) and path:
            try:
                _apply(state, entry)
            except (KeyError, IndexError, TypeError, AttributeError):
                unknown += 1
        elif kind == 2 and isinstance(value, list):
            unknown += _apply_without_path(state, value)
        elif kind != 1:
            unknown += 1
    return state, unknown


def epoch_ms(value: Any) -> Optional[datetime]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    try:
        return make_naive(datetime.fromtimestamp(value / 1000))
    except (OverflowError, OSError, ValueError):
        return None


def _markdown(value: Any) -> str:
    """Text of a string or an IMarkdownString."""
    if isinstance(value, dict):
        value = value.get("value")
    return value if isinstance(value, str) else ""


def _prompt_tsx_text(node: Any) -> str:
    """Text of a serialised @vscode/prompt-tsx tree."""
    if not isinstance(node, dict):
        return ""
    if isinstance(node.get("text"), str):
        return ("\n" if node.get("lineBreakBefore") else "") + node["text"]
    return "".join(_prompt_tsx_text(child) for child in node.get("children") or [])


def _result_text(result: Any) -> str:
    parts = result.get("content") if isinstance(result, dict) else None
    texts = []
    for part in parts if isinstance(parts, list) else []:
        value = part.get("value") if isinstance(part, dict) else None
        if isinstance(value, dict):
            value = _prompt_tsx_text(value.get("node")).lstrip("\n")
        if isinstance(value, str) and value:
            texts.append(value)
    return "\n".join(texts)


def _tool_key(name: Any) -> str:
    """``copilot_readFile`` and ``read_file`` are the ids of the same tool."""
    text = name if isinstance(name, str) else ""
    return re.sub(r"[^a-z0-9]", "", re.sub(r"^copilot_", "", text).lower())


def _model_calls(request: Dict[str, Any], tools: List[Dict[str, Any]]) -> Dict[int, dict]:
    """The model's own record of each tool part: ``{id(part): {name, arguments, output}}``."""
    result = request.get("result")
    metadata = result.get("metadata") if isinstance(result, dict) else None
    if not isinstance(metadata, dict):
        return {}
    outputs = metadata.get("toolCallResults")
    outputs = outputs if isinstance(outputs, dict) else {}
    by_id: Dict[str, dict] = {}
    by_tool: Dict[str, List[dict]] = defaultdict(list)
    for turn in metadata.get("toolCallRounds") or []:
        for call in (turn.get("toolCalls") if isinstance(turn, dict) else None) or []:
            if not isinstance(call, dict):
                continue
            record = {**call, "output": _result_text(outputs.get(call.get("id")))}
            by_id[str(call.get("id"))] = record
            by_tool[_tool_key(call.get("name"))].append(record)
    parts_by_tool: Dict[str, List[dict]] = defaultdict(list)
    for part in tools:
        parts_by_tool[_tool_key(part.get("toolId"))].append(part)
    found: Dict[int, dict] = {}
    for key, parts in parts_by_tool.items():
        for index, part in enumerate(parts):
            matched: Optional[dict] = by_id.get(str(part.get("toolCallId")))
            # Older builds give the part an id of its own: pair by order, if nothing is missing.
            if matched is None and len(parts) == len(by_tool[key]):
                matched = by_tool[key][index]
            if matched is not None:
                found[id(part)] = matched
    return found


def _tool_call(part: Dict[str, Any], model_call: Optional[dict]) -> Dict[str, Any]:
    details = part.get("resultDetails")
    details = details if isinstance(details, dict) else {}
    specific = part.get("toolSpecificData")
    specific = specific if isinstance(specific, dict) else {}
    name = part.get("toolId")
    if model_call:
        name = model_call.get("name") or name
        arguments = json_args(model_call.get("arguments"))
    elif details.get("input"):
        arguments = json_args(details["input"])
    elif isinstance(specific.get("commandLine"), dict):
        line = specific["commandLine"]
        command = line.get("userEdited") or line.get("toolEdited") or line.get("original")
        arguments = {"command": command}
    elif specific.get("rawInput") is not None or specific.get("input") is not None:
        raw = specific.get("rawInput")
        arguments = json_args(raw if raw is not None else specific["input"])
    else:  # only the sentence the chat shows for this step
        said = _markdown(part.get("pastTenseMessage")) or _markdown(part.get("invocationMessage"))
        arguments = {"description": said} if said else {}

    call = call_record(part.get("toolCallId"), name, arguments)
    output = (model_call or {}).get("output") or ""
    if not output and isinstance(details.get("output"), list):
        output = "\n".join(
            item["value"]
            for item in details["output"]
            if isinstance(item, dict)
            and item.get("isText") is not False
            and isinstance(item.get("value"), str)
        )
    if not output:
        terminal = specific.get("terminalCommandOutput")
        for value in (details.get("output"), specific.get("output"), terminal):
            text = value.get("text") if isinstance(value, dict) else value
            if isinstance(text, str) and text:
                output = text
                break

    error = part.get("resultError")
    confirmed = part.get("isConfirmed")
    reason = confirmed.get("type") if isinstance(confirmed, dict) else None
    if error or details.get("isError"):
        call.update(status="failed", is_error=True)
        if isinstance(error, str):
            output = output or error
    elif confirmed is False or reason in _NOT_RUN:
        call.update(status="cancelled")
        label = _NOT_RUN.get(reason, "denied") if isinstance(reason, int) else "denied"
        output = output or f"({label} by the user)"
    elif part.get("isComplete"):
        call.update(status="completed")
    call["output"] = output or None
    exit_code = (specific.get("terminalCommandState") or {}).get("exitCode")
    if isinstance(exit_code, int):
        call["exit_code"] = exit_code
        if exit_code and call["status"] == "completed":
            call.update(status="failed", is_error=True)
    started, ended = part.get("startedAt"), part.get("completedAt")
    if (
        isinstance(started, (int, float))
        and isinstance(ended, (int, float))
        and epoch_ms(started)
        and epoch_ms(ended)
        and ended >= started
    ):
        call["duration_ms"] = int(ended - started)
    return call


def _reference_text(part: Dict[str, Any]) -> str:
    """An inline file or symbol link, as the name the chat shows."""
    if isinstance(part.get("name"), str) and part["name"]:
        return f"`{part['name']}`"
    target = part.get("inlineReference")
    target = target if isinstance(target, dict) else {}
    if isinstance(target.get("name"), str):
        return f"`{target['name']}`"
    uri = target.get("uri") if isinstance(target.get("uri"), dict) else target
    path = uri.get("path") if isinstance(uri, dict) else None
    return f"`{path.rsplit('/', 1)[-1]}`" if isinstance(path, str) else ""


def _parts(payload: Any) -> List[Dict[str, Any]]:
    """Response parts as a flat list; very old files nest them or store plain strings."""
    if isinstance(payload, str):
        return [{"value": payload}]
    if isinstance(payload, list):
        return [part for item in payload for part in _parts(item)]
    if not isinstance(payload, dict):
        return []
    if payload.get("kind"):
        return [payload]
    found = []
    for key in ("content", "value", "markdown"):
        text = _markdown(payload.get(key))
        if text:
            found.append({"value": text})
    for key in ("parts", "response", "message", "items"):
        found.extend(_parts(payload.get(key)))
    return found


class _Answer:
    """Splits one response into messages: text that follows tool calls starts a new one."""

    def __init__(self, model: Optional[str], start: datetime) -> None:
        self.messages: List[UnifiedMessage] = []
        self._model = model
        self._time = start
        self._reset()

    def _reset(self) -> None:
        self._text = ""
        self._thinking: List[str] = []
        self._calls: List[Dict[str, Any]] = []
        self._after_reference = False

    def text(self, value: str, *, inline: bool = False) -> None:
        if not value.strip() and (self._calls or not self._text):
            return
        if self._calls:
            self.flush()
        # Separate Markdown parts are separate paragraphs, unless a link joins them.
        joined = inline or self._after_reference or not self._text
        if not joined and not self._text[-1].isspace() and not value[:1].isspace():
            self._text += "\n\n"
        self._text += value
        self._after_reference = inline

    def thinking(self, value: Any) -> None:
        if self._calls or self._text.strip():
            self.flush()
        chunks = value if isinstance(value, list) else [value]
        self._thinking.extend(c for c in chunks if isinstance(c, str) and c.strip())

    def call(self, record: Dict[str, Any], started: Optional[datetime]) -> None:
        if not self._calls and started:
            self._time = max(self._time, started)
        self._calls.append(record)

    def flush(self, ended: Optional[datetime] = None) -> None:
        text = self._text.strip()
        if ended:
            self._time = max(self._time, ended)
        if text or self._thinking or self._calls:
            self.messages.append(
                UnifiedMessage(
                    role=Role.ASSISTANT,
                    content=text,
                    timestamp=self._time,
                    model=self._model,
                    reasoning="\n".join(self._thinking) or None,
                    tool_calls=self._calls,
                )
            )
        self._reset()


# The other part kinds VS Code saves: they draw the chat (progress, undo stops, edit previews)
# and hold no words of the answer. From chatModel.ts and chatService.ts in microsoft/vscode.
_DISPLAY_KINDS = frozenset(
    "autoModeResolution changesSummary clearToPreviousToolInvocation codeblockUri command"
    " confirmation elicitation elicitationSerialized extensions externalEdit externalEdits hook"
    " info mcpServersStarting multiDiffData notebookEditGroup planReview prepareToolInvocation"
    " progressMessage progressTask progressTaskSerialized pullRequest questionCarousel"
    " systemNotification textEditGroup treeData undoStop warning workspaceEdit".split()
)
_READ_KINDS = frozenset(
    [None, "inlineReference", "markdownContent", "markdownVuln", "thinking"]
    + ["toolInvocationSerialized"]
)


def _response_parts(request: Dict[str, Any]) -> List[Dict[str, Any]]:
    response = request.get("response")
    return _parts(request.get("responseParts") if response is None else response)


def unknown_parts(request: Dict[str, Any]) -> int:
    """How many answer parts have a kind this module neither reads nor skips on purpose."""
    kinds = [part.get("kind") for part in _response_parts(request)]
    return sum(
        not isinstance(kind, (str, type(None))) or kind not in _READ_KINDS | _DISPLAY_KINDS
        for kind in kinds
    )


def request_messages(request: Dict[str, Any], fallback: datetime) -> List[UnifiedMessage]:
    """The prompt and the answer of one request, tool calls and thinking included."""
    asked = epoch_ms(request.get("timestamp")) or fallback
    messages: List[UnifiedMessage] = []
    message = request.get("message")
    prompt = message if isinstance(message, str) else ""
    if isinstance(message, dict) and isinstance(message.get("text"), str):
        prompt = message["text"]
    if prompt.strip():
        hidden = request.get("isSystemInitiated") or request.get("hiddenFromTranscript")
        messages.append(
            UnifiedMessage(
                role=Role.USER,
                content=prompt.strip(),
                timestamp=asked,
                message_id=request.get("requestId"),
                kind="injected_context" if hidden else "text",
            )
        )

    parts = _response_parts(request)
    model = request.get("modelId")
    answer = _Answer(model if isinstance(model, str) else None, asked)
    tools = [part for part in parts if part.get("kind") == "toolInvocationSerialized"]
    model_calls = _model_calls(request, tools)
    for part in parts:
        kind = part.get("kind")
        if kind == "toolInvocationSerialized":
            answer.call(
                _tool_call(part, model_calls.get(id(part))), epoch_ms(part.get("startedAt"))
            )
        elif kind == "thinking":
            answer.thinking(part.get("value"))
        elif kind == "inlineReference":
            answer.text(_reference_text(part), inline=True)
        elif kind in (None, "markdownContent", "markdownVuln"):
            text = _markdown(part.get("value")) or _markdown(part.get("content"))
            # Fences around an applied edit, which is a part of its own, would show empty.
            if text and set(text.strip()) != {"`"}:
                answer.text(text)
        # Every other kind is display only or counted by unknown_parts().
    state = request.get("modelState")
    answer.flush(epoch_ms(state.get("completedAt")) if isinstance(state, dict) else None)

    tokens = {
        key: request[name]
        for key, name in (("input", "promptTokens"), ("output", "completionTokens"))
        if isinstance(request.get(name), int)
    }
    if tokens and answer.messages:
        answer.messages[-1].tokens = tokens
    return messages + answer.messages
