"""Tests for session triage storage and the Focus Board routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from annuli.interfaces import web
from annuli.storage.triage import (
    all_triage_by_session,
    clear_session_triage,
    get_session_triage,
    group_sessions_for_board,
    set_session_triage,
)

SID_1 = "11111111-1111-4111-8111-111111111111"
SID_2 = "22222222-2222-4222-8222-222222222222"


def _index_payload() -> dict:
    return {
        "sessions": [
            {
                "id": SID_1,
                "tool": "claude-code",
                "title": "Fix sqlite lock",
                "display_title": "Fix sqlite lock",
                "created": "2026-12-20T10:00:00",
                "updated": "2026-12-20T11:00:00",
                "project": "/repo/alpha",
                "messages": 4,
                "prompts": 2,
            },
            {
                "id": SID_2,
                "tool": "codex",
                "title": "Add dark theme",
                "display_title": "Add dark theme",
                "created": "2026-12-21T10:00:00",
                "updated": "2026-12-21T11:00:00",
                "project": "/repo/beta",
                "messages": 6,
                "prompts": 3,
            },
        ],
        "stats": {"total_sessions": 2, "total_messages": 10},
        "generated_at": "2026-12-21T12:00:00Z",
    }


def test_triage_storage_roundtrip_and_note_preservation(tmp_path):
    assert get_session_triage(tmp_path, "sess-1") is None

    created = set_session_triage(tmp_path, "sess-1", "waiting", note="Wait for CI")
    assert created["status"] == "waiting"
    assert created["note"] == "Wait for CI"

    # Changing status without note preserves the existing note.
    updated = set_session_triage(tmp_path, "sess-1", "active")
    assert updated["status"] == "active"
    assert updated["note"] == "Wait for CI"

    # Leaving snoozed clears snooze_until.
    set_session_triage(tmp_path, "sess-1", "snoozed", snooze_until="2027-01-01T00:00:00Z")
    cleared_snooze = set_session_triage(tmp_path, "sess-1", "done")
    assert cleared_snooze["snooze_until"] == ""

    assert "sess-1" in all_triage_by_session(tmp_path)

    clear_session_triage(tmp_path, "sess-1")
    assert get_session_triage(tmp_path, "sess-1") is None


def test_triage_rejects_invalid_status(tmp_path):
    with pytest.raises(ValueError):
        set_session_triage(tmp_path, "sess-1", "unknown")


def test_group_sessions_for_board_promotes_expired_snooze():
    now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    past = (now - timedelta(hours=1)).isoformat()
    future = (now + timedelta(days=2)).isoformat()
    sessions = [
        {"id": "a", "updated": "2026-12-28T10:00:00"},
        {"id": "b", "updated": "2026-12-28T09:00:00"},
        {"id": "c", "updated": "2026-12-28T08:00:00"},
    ]
    triage_map = {
        "a": {"session_id": "a", "status": "snoozed", "note": "", "snooze_until": past},
        "b": {"session_id": "b", "status": "snoozed", "note": "", "snooze_until": future},
    }
    buckets = group_sessions_for_board(sessions, triage_map, now=now)
    assert [s["id"] for s in buckets["active"]] == ["a"]
    assert [s["id"] for s in buckets["snoozed"]] == ["b"]
    assert [s["id"] for s in buckets["recent"]] == ["c"]


@pytest.fixture()
def client(monkeypatch, tmp_path):
    fake_output = tmp_path / ".annuli"
    fake_output.mkdir()
    fake_index = fake_output / "index.json"
    fake_index.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(web, "OUTPUT_DIR", fake_output)
    monkeypatch.setattr(web, "INDEX_PATH", fake_index)
    monkeypatch.setattr(web, "load_index", lambda: _index_payload())
    with web.app.test_client() as c:
        yield c


def test_board_page_and_api_triage_lifecycle(client):
    # Initial GET /board works and lists untriaged sessions under Recent.
    resp = client.get("/board")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Fix sqlite lock" in body
    assert "Add dark theme" in body

    # PATCH sets active triage state.
    patch_resp = client.patch(
        f"/api/sessions/{SID_1}/triage",
        json={"status": "active", "note": "Review PR"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.get_json()["triage"]["status"] == "active"

    # GET /api/board reflects the new bucket assignment.
    board_resp = client.get("/api/board")
    assert board_resp.status_code == 200
    data = board_resp.get_json()
    assert data["counts"]["active"] == 1
    assert data["counts"]["recent"] == 1
    assert data["buckets"]["active"][0]["id"] == SID_1
    assert data["buckets"]["active"][0]["triage"]["note"] == "Review PR"

    # DELETE clears triage state back to recent.
    del_resp = client.delete(f"/api/sessions/{SID_1}/triage")
    assert del_resp.status_code == 200
    assert del_resp.get_json()["triage"] is None


def test_api_triage_rejects_cross_origin_and_bad_input(client):
    cross = client.patch(
        f"/api/sessions/{SID_1}/triage",
        json={"status": "done"},
        headers={"Origin": "https://evil.example"},
    )
    assert cross.status_code == 403

    bad_id = client.get("/api/sessions/-bad/triage")
    assert bad_id.status_code == 400

    bad_status = client.patch(
        f"/api/sessions/{SID_1}/triage",
        json={"status": "bogus"},
    )
    assert bad_status.status_code == 400
