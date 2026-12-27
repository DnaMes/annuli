"""User-editable session triage state for the Focus Board.

Stores lightweight workflow status (``active``, ``waiting``, ``snoozed``,
``done``), an optional next-step note, and an optional ``snooze_until`` ISO
timestamp in the v2 store's ``session_triage`` table (migration 31). Like
``session_tags``, rows are keyed loosely by ``session_id`` with no FK so
triage state survives index rebuilds.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .schema import open_v2_connection
from .writer import v2_db_path

TRIAGE_STATUSES = ("active", "waiting", "snoozed", "done")
BOARD_BUCKETS = ("active", "waiting", "snoozed", "recent", "done")
MAX_NOTE_CHARS = 500


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect(output_dir: Path) -> sqlite3.Connection:
    return open_v2_connection(v2_db_path(output_dir))


def _normalize_status(status: str) -> str:
    norm = (status or "").strip().lower()
    if norm not in TRIAGE_STATUSES:
        allowed = ", ".join(TRIAGE_STATUSES)
        raise ValueError(f"status must be one of: {allowed}")
    return norm


def _row_to_dict(row: sqlite3.Row | tuple[Any, ...]) -> Dict[str, Any]:
    return {
        "session_id": str(row[0]),
        "status": str(row[1]),
        "note": row[2] or "",
        "snooze_until": row[3] or "",
        "updated": str(row[4]),
    }


def set_session_triage(
    output_dir: Path,
    session_id: str,
    status: str,
    *,
    note: Optional[str] = None,
    snooze_until: Optional[str] = None,
) -> Dict[str, Any]:
    """Create or update triage state for ``session_id``."""
    if not session_id:
        raise ValueError("session_id is required")
    norm_status = _normalize_status(status)
    clean_note = (note or "").strip()[:MAX_NOTE_CHARS] or None
    clean_snooze = (snooze_until or "").strip() or None
    if norm_status != "snoozed":
        clean_snooze = None
    updated = _now()
    conn = _connect(output_dir)
    try:
        existing = conn.execute(
            "SELECT note FROM session_triage WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        # Preserve an existing note when the caller only changes status.
        if note is None and existing is not None:
            clean_note = existing[0]
        conn.execute(
            """
            INSERT INTO session_triage (session_id, status, note, snooze_until, updated)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                status = excluded.status,
                note = excluded.note,
                snooze_until = excluded.snooze_until,
                updated = excluded.updated
            """,
            (session_id, norm_status, clean_note, clean_snooze, updated),
        )
        conn.commit()
        row = conn.execute(
            "SELECT session_id, status, note, snooze_until, updated "
            "FROM session_triage WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return _row_to_dict(row) if row is not None else {}
    finally:
        conn.close()


def clear_session_triage(output_dir: Path, session_id: str) -> None:
    """Remove any saved triage state for ``session_id``."""
    if not session_id:
        return
    conn = _connect(output_dir)
    try:
        conn.execute("DELETE FROM session_triage WHERE session_id = ?", (session_id,))
        conn.commit()
    finally:
        conn.close()


def get_session_triage(output_dir: Path, session_id: str) -> Optional[Dict[str, Any]]:
    """Return triage state for one session, or ``None`` if untriaged."""
    if not session_id:
        return None
    conn = _connect(output_dir)
    try:
        row = conn.execute(
            "SELECT session_id, status, note, snooze_until, updated "
            "FROM session_triage WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return _row_to_dict(row) if row is not None else None
    finally:
        conn.close()


def all_triage_by_session(output_dir: Path) -> Dict[str, Dict[str, Any]]:
    """Return ``{session_id: triage_dict}`` for every triaged session."""
    conn = _connect(output_dir)
    try:
        rows = conn.execute(
            "SELECT session_id, status, note, snooze_until, updated FROM session_triage"
        ).fetchall()
    finally:
        conn.close()
    return {str(row[0]): _row_to_dict(row) for row in rows}


def _snooze_expired(snooze_until: str, now_dt: datetime) -> bool:
    if not snooze_until:
        return False
    try:
        parsed = datetime.fromisoformat(snooze_until.replace("Z", "+00:00"))
    except ValueError:
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed <= now_dt


def group_sessions_for_board(
    sessions: List[Dict[str, Any]],
    triage_map: Dict[str, Dict[str, Any]],
    *,
    recent_limit: int = 20,
    now: Optional[datetime] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Group sessions into Focus Board buckets (``active``, ``waiting``, ``snoozed``, ``recent``, ``done``)."""
    now_dt = now or datetime.now(timezone.utc)
    buckets: Dict[str, List[Dict[str, Any]]] = {name: [] for name in BOARD_BUCKETS}

    ordered = sorted(
        sessions,
        key=lambda s: str(s.get("updated") or s.get("created") or ""),
        reverse=True,
    )
    for session in ordered:
        sid = str(session.get("id") or "")
        if not sid:
            continue
        triage = triage_map.get(sid)
        card = {
            **session,
            "triage": triage
            or {"session_id": sid, "status": "recent", "note": "", "snooze_until": ""},
        }
        status = str(triage.get("status") or "recent") if triage else "recent"
        if status == "snoozed" and _snooze_expired(
            str((triage or {}).get("snooze_until") or ""), now_dt
        ):
            status = "active"
        if status not in buckets:
            status = "recent"
        buckets[status].append(card)

    if recent_limit > 0:
        buckets["recent"] = buckets["recent"][:recent_limit]
    return buckets
