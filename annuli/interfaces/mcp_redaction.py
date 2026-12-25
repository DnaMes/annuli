"""Remove secret-shaped strings from MCP tool results.

The calling agent is usually a cloud model, so an archived key in a result would leave the
machine without the cloud opt-in. ``ANNULI_MCP_REDACT=0`` turns this off.

Limit: a search excerpt that starts or ends inside a secret can hold a fragment of it that no
longer looks like one.
"""

from __future__ import annotations

import json
import os
from typing import Any

from ..utils.redact import RedactionResult, redact, redact_value

MCP_REDACT_ENV = "ANNULI_MCP_REDACT"
_MAX_DEPTH = 60


def redaction_enabled() -> bool:
    """On unless ``ANNULI_MCP_REDACT`` is ``0``, ``false``, ``no`` or ``off``."""
    return os.environ.get(MCP_REDACT_ENV, "").strip().lower() not in {"0", "false", "no", "off"}


def _redact_string(value: str, key: Any) -> RedactionResult:
    result = redact_value(key, value)
    if "«" in value:
        # Search marks around a hit split a secret so that no pattern matches it.
        bare = redact_value(key, value.replace("«", "").replace("»", ""))
        if bare.count > result.count:
            return bare
    return result


def _walk(value: Any, key: Any = None, depth: int = 0) -> tuple[Any, int]:
    if isinstance(value, str):
        result = _redact_string(value, key)
        return result.text, result.count
    if not isinstance(value, (dict, list)):
        return value, 0
    if depth >= _MAX_DEPTH:
        return "[REDACTED:too_deep]", 1
    total = 0
    if isinstance(value, list):
        items = []
        for item in value:
            cleaned, count = _walk(item, key, depth + 1)
            items.append(cleaned)
            total += count
        return items, total
    fields = {}
    for name, item in value.items():
        cleaned, count = _walk(item, name, depth + 1)
        name_result = redact(name)
        fields[name_result.text] = cleaned
        total += count + name_result.count
    return fields, total


def redact_tool_result(text: str) -> str:
    """``text`` of one tool result without secret-shaped strings; JSON stays valid JSON."""
    if not redaction_enabled():
        return text
    try:
        payload = json.loads(text) if text[:1] == "{" else None
    except ValueError:
        payload = None
    if payload is None:
        return redact(text).text
    cleaned, count = _walk(payload)
    return json.dumps(cleaned, indent=2, ensure_ascii=False) if count else text
