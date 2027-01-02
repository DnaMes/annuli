"""Per-tool discovery telemetry: record it at sync time, read it back for ``annuli check``.

The counters come from ``BaseExtractor.discovery``. They are stored in the v2
``store_meta`` table under ``discovery:<tool>`` so ``annuli check`` can show the last
sync run without scanning. Recording is best-effort and never creates the database.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from annuli.extractors.base import BaseExtractor
from annuli.storage.writer import v2_db_path

logger = logging.getLogger(__name__)

KEY_PREFIX = "discovery:"
REJECTED_PREFIX = "rejected_sources:"


def discovery_snapshot(extractor: BaseExtractor) -> dict[str, Any]:
    """The counters of the extractor's last run as a JSON-serialisable dict."""
    return {
        **getattr(extractor, "discovery", {}),
        "sessions": getattr(extractor, "sessions_yielded", 0),
        "skip_counts": dict(getattr(extractor, "skip_counts", {}) or {}),
        "min_user_prompts": extractor._effective_thresholds()[2],
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def short_session_line(count: int, min_prompts: int) -> str:
    """The sentence that explains sessions dropped by the prompt floor."""
    return (
        f"Skipped {count} session{'' if count == 1 else 's'} with fewer than "
        f"{min_prompts} user prompts (set ANNULI_MIN_USER_PROMPTS=1 to include them)"
    )


def last_run_short_session_line(output_dir: Path, tool: str = "") -> str:
    """:func:`short_session_line` for the last sync (all tools or one); ``""`` if none skipped."""
    count, floor = 0, 0
    for name, run in read_last_discovery(output_dir).items():
        skipped = (run.get("skip_counts") or {}).get("too_few_user_prompts", 0)
        if skipped and (not tool or name == tool):
            count += skipped
            floor = max(floor, run.get("min_user_prompts") or BaseExtractor.MIN_USER_PROMPTS)
    return short_session_line(count, floor) if count else ""


def record_discovery(output_dir: Path, extractors: Iterable[BaseExtractor]) -> None:
    """Write each extractor's counters and rejected sources to ``store_meta``; never raises, never creates the DB."""
    try:
        db = v2_db_path(output_dir)
        if not db.exists():
            return
        rows = [
            (f"{KEY_PREFIX}{extractor.tool.value}", json.dumps(discovery_snapshot(extractor)))
            for extractor in extractors
        ] + [
            (f"{REJECTED_PREFIX}{extractor.tool.value}", json.dumps(extractor.rejected_sources()))
            for extractor in extractors
        ]
        conn = sqlite3.connect(str(db), timeout=5)
        try:
            conn.executemany(
                "INSERT INTO store_meta(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                rows,
            )
            conn.commit()
        finally:
            conn.close()
    except (sqlite3.Error, OSError, AttributeError, TypeError, ValueError) as exc:
        logger.warning("Could not record discovery telemetry: %s", type(exc).__name__)


def read_last_discovery(output_dir: Path) -> dict[str, dict[str, Any]]:
    """Last recorded run per tool value; ``{}`` when there is no store or no record."""
    return _read_per_tool(output_dir, KEY_PREFIX)


def read_rejected_sources(output_dir: Path) -> dict[str, dict[str, Any]]:
    """Per tool value: the sources the last run dropped (``BaseExtractor.rejected_sources``)."""
    return _read_per_tool(output_dir, REJECTED_PREFIX)


def _read_per_tool(output_dir: Path, prefix: str) -> dict[str, dict[str, Any]]:
    db = v2_db_path(output_dir)
    if not db.exists():
        return {}
    result: dict[str, dict[str, Any]] = {}
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "SELECT key, value FROM store_meta WHERE key LIKE ?", (f"{prefix}%",)
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
    for key, value in rows:
        try:
            data = json.loads(value)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            result[str(key)[len(prefix) :]] = data
    return result
