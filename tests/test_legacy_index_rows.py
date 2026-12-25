"""Every build replaces the legacy index with all of its sessions (#223)."""

import sqlite3
from datetime import datetime

from annuli.core.models import Role, Tool, UnifiedMessage, UnifiedSession
from annuli.exporters.index import IndexBuilder


def _session(session_id):
    now = datetime(2026, 1, 1)
    return UnifiedSession(
        tool=Tool.CLAUDE_CODE,
        session_id=session_id,
        created_at=now,
        last_updated=now,
        project_path="/demo",
        messages=[UnifiedMessage(role=Role.USER, content=f"hello {session_id}", timestamp=now)],
    )


def test_legacy_index_holds_every_session_of_the_latest_build(tmp_path):
    def ids(table):
        conn = sqlite3.connect(tmp_path / "index.sqlite")
        try:
            return sorted(row[0] for row in conn.execute(f"SELECT id FROM {table}"))
        finally:
            conn.close()

    for build in (["a", "b", "c"], ["b", "c", "d", "e"]):
        IndexBuilder(tmp_path).build_index([_session(i) for i in build], {})
        assert ids("sessions") == build
        assert ids("sessions_fts") == build
