# SPDX-License-Identifier: MIT
"""The text form of a tool call inside a message: ``[Tool: name] args``.

A call is its header line; a ``[Tool: Bash]`` header with nothing else on it also owns the
```bash fence that follows. Extractors write calls with :func:`call_line`, which marks the
header: what follows a marked one is answer text. Older imports cut arguments across lines,
so what follows an unmarked header may be input or answer. Without structured calls to tell
them apart it is shown as written (:func:`legacy_spans`), never as Markdown.
"""

from __future__ import annotations

import re
from typing import Any, Iterator, List, Optional, Sequence, Tuple

_CALL_RE = re.compile(r"^[ \t]*\[Tool:[ \t]*([^\]\n]+)\]", re.MULTILINE)
_BASH_FENCE_RE = re.compile(r"```bash\n.*?^```[ \t]*$", re.DOTALL | re.MULTILINE)
_RESULT_LINE_RE = re.compile(r"^\[Tool Result\]", re.MULTILINE)
# The length extractors cut one argument value to in the text form.
_ARG_CAP = 200
# A no-break space ends a header written by call_line. Every reader treats it as whitespace.
# A blank line alone cannot mark this: an old multi-line value often has one there.
_MARK = "\u00a0"
OLD_TEXT_LABEL = "Call input or following text (older import)"


def one_line(text: str) -> str:
    """Keep rendered arguments on the header line; line breaks stay visible as ``⏎``."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", " ⏎ ")


def call_line(name: str, args: str = "") -> str:
    """The stored text of one call, marked so that what follows it reads as answer text."""
    return f"[Tool: {name}]{one_line(args)}{_MARK}\n"


def iter_calls(content: str) -> Iterator[Tuple[str, int, int, int]]:
    """Yield ``(name, start, args_start, end)`` for every call in ``content``."""
    end = 0
    for match in _CALL_RE.finditer(content):
        if match.start() < end:
            continue
        end = content.find("\n", match.end())
        if end < 0:
            end = len(content)
        elif match.group(1).strip() == "Bash" and not content[match.end() : end].strip():
            fence = _BASH_FENCE_RE.match(content, end + 1)
            if fence:
                end = fence.end()
        yield match.group(1), match.start(), match.end(), end


def remove_calls(content: str) -> str:
    """``content`` without its calls; answer text stays."""
    kept = []
    position = 0
    for _name, start, _args_start, end in iter_calls(content):
        kept.append(content[position:start])
        position = end
    kept.append(content[position:])
    return "".join(kept)


def legacy_spans(content: str) -> List[Tuple[int, int]]:
    """Text after unmarked headers, each up to the next call, result marker or the end."""
    calls = list(iter_calls(content))
    spans = []
    for number, (_name, _start, _args_start, end) in enumerate(calls):
        if content.startswith(_MARK, end - 1):
            continue
        stop = calls[number + 1][1] if number + 1 < len(calls) else len(content)
        result = _RESULT_LINE_RE.search(content, end, stop)
        if result:
            stop = result.start()
        if content[end:stop].strip():
            spans.append((end, stop))
    return spans


def drop_legacy(content: str) -> str:
    """``content`` without legacy text, for readers that take it for the assistant's words."""
    for start, end in reversed(legacy_spans(content)):
        content = f"{content[:start]}\n{content[end:]}"
    return content


def fence_legacy(content: str) -> str:
    """Legacy text as labelled code blocks, for Markdown renderers."""
    for start, end in reversed(legacy_spans(content)):
        body = content[start:end].strip("\n")
        fence = "`" * max(3, max(map(len, re.findall("`+", body)), default=0) + 1)
        block = f"*{OLD_TEXT_LABEL}*\n\n{fence}text\n{body}\n{fence}"
        content = f"{content[:start]}\n\n{block}\n\n{content[end:]}"
    return content


def input_truncated(tool_calls: Optional[Sequence[Any]]) -> bool:
    """True when storage replaced a call's input by a stub, so no copy of it can be matched."""
    from annuli.storage.envelope import is_truncation_stub

    for raw in tool_calls or []:
        args = raw.get("input", raw.get("arguments")) if isinstance(raw, dict) else None
        values = args.values() if isinstance(args, dict) else []
        if is_truncation_stub(args) or any(map(is_truncation_stub, values)):
            return True
    return False


def join_call_args(content: str, tool_calls: Optional[Sequence[Any]]) -> str:
    """Put multi-line arguments that a structured call card already shows on one line.

    Codex, OpenCode and Gemini write them into the text verbatim (whole or cut to 200
    characters). Only such an exact copy is joined, so it can be removed with its call.
    """
    from annuli.core.models import normalize_tool_call

    for raw in tool_calls or []:
        args = normalize_tool_call(raw)["input"]
        items = args.items() if isinstance(args, dict) else [("", args)]
        for key, value in items:
            if not isinstance(value, str) or "\n" not in value:
                continue
            # key=value, "name] value" and the Bash fence are the three written forms.
            for lead in (f"{key}=" if key else "] ", "] ", "```bash\n"):
                for copy in (value, value[:_ARG_CAP]):
                    if lead + copy in content:
                        joined = copy if lead == "```bash\n" else one_line(copy)
                        content = content.replace(lead + copy, lead + joined, 1)
                        break
                else:
                    continue
                break
    return content
