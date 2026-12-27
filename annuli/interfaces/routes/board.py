"""Focus Board and session triage routes."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from annuli.interfaces import web as _web
from annuli.utils.security import validate_session_id

bp = Blueprint("board", __name__)

_BUCKET_META = (
    ("active", "Active"),
    ("waiting", "Waiting"),
    ("snoozed", "Snoozed"),
    ("recent", "Recent"),
    ("done", "Done"),
)


def _board_payload() -> dict:
    from ...storage.triage import all_triage_by_session, group_sessions_for_board

    idx = _web._visible_index()
    sessions = idx.get("sessions", [])
    triage_map = all_triage_by_session(_web.OUTPUT_DIR)
    buckets = group_sessions_for_board(sessions, triage_map)
    return {
        "buckets": buckets,
        "counts": {name: len(items) for name, items in buckets.items()},
    }


@bp.route("/board")
def board_page():
    """Render the Focus Board page."""
    payload = _board_payload()
    return _web.render(
        "board",
        active="board",
        title="Board",
        bucket_meta=_BUCKET_META,
        buckets=payload["buckets"],
        counts=payload["counts"],
    )


@bp.route("/api/board")
def api_board():
    """Return Focus Board buckets and counts as JSON."""
    return jsonify(_board_payload())


@bp.route("/api/sessions/<session_id>/triage", methods=["GET", "PATCH", "DELETE"])
def api_session_triage(session_id: str):
    """Read, update, or clear triage state for one session.

    GET    → {"triage": {...} | null}
    PATCH  {"status": "active|waiting|snoozed|done", "note"?: str, "snooze_until"?: str}
    DELETE → clears triage row, returns {"triage": null}
    """
    if not validate_session_id(session_id):
        return jsonify({"error": "Invalid session ID"}), 400

    from ...storage.triage import clear_session_triage, get_session_triage, set_session_triage

    if request.method == "GET":
        return jsonify({"triage": get_session_triage(_web.OUTPUT_DIR, session_id)})

    if (err := _web._check_local_origin()) is not None:
        return err

    if request.method == "DELETE":
        clear_session_triage(_web.OUTPUT_DIR, session_id)
        return jsonify({"triage": None})

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "JSON object body is required"}), 400
    status = body.get("status")
    if not isinstance(status, str) or not status.strip():
        return jsonify({"error": "a non-empty 'status' is required"}), 400

    raw_note = body.get("note")
    note = raw_note if isinstance(raw_note, str) else None
    raw_snooze = body.get("snooze_until")
    snooze_until = raw_snooze if isinstance(raw_snooze, str) else None

    try:
        triage = set_session_triage(
            _web.OUTPUT_DIR,
            session_id,
            status,
            note=note,
            snooze_until=snooze_until,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"triage": triage})
