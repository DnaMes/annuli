# SPDX-License-Identifier: MIT
"""Structured tool calls shared by extractors whose store keeps calls and results apart."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from ..core.models import Role, UnifiedMessage
from .cursor_agent import is_secret_field_name


def public_args(value: Any) -> Any:
    """Tool arguments without secret-named fields, at any depth."""
    if isinstance(value, dict):
        return {
            key: public_args(item)
            for key, item in value.items()
            if isinstance(key, str) and not is_secret_field_name(key)
        }
    if isinstance(value, list):
        return [public_args(item) for item in value]
    return value


def json_args(value: Any) -> Any:
    """Arguments some tools store as a JSON string, decoded; other text stays as it is."""
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (ValueError, RecursionError):
        return value


def call_record(call_id: Any, name: Any, arguments: Any = None) -> Dict[str, Any]:
    """One ``tool_calls`` entry; its status stays unknown until the store reports one."""
    return {
        "id": call_id if isinstance(call_id, str) else None,
        "name": name if isinstance(name, str) and name else "tool",
        "input": {} if arguments is None else arguments,
        "output": None,
        "status": None,
        # Never read a failure out of the words of an output.
        "infer_from_text": False,
    }


class OpenCalls:
    """Calls waiting for the result record that names their id."""

    def __init__(self) -> None:
        self._open: Dict[str, List[Dict[str, Any]]] = {}

    def add(self, call: Dict[str, Any]) -> Dict[str, Any]:
        if call["id"]:
            self._open.setdefault(call["id"], []).append(call)
        return call

    def finish(self, call_id: Any, output: str, status: Optional[str], **details: Any) -> str:
        """Give a result to its call; returns the status for the result's own TOOL message."""
        waiting = self._open.get(call_id) if isinstance(call_id, str) else None
        if not waiting:
            return "unmatched"
        call = waiting.pop(0)
        call.update(output=output, status=status, is_error=status == "failed", **details)
        return "ok" if status == "completed" else status or "unknown"

    def result_message(
        self, call_id: Any, output: str, status: Optional[str], timestamp: datetime, **details: Any
    ) -> UnifiedMessage:
        """Finish the call and return the TOOL message of its result."""
        return UnifiedMessage(
            role=Role.TOOL,
            content=output,
            timestamp=timestamp,
            status=self.finish(call_id, output, status, **details),
        )
