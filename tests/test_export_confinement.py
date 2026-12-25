"""A stored export_path may only ever name an export file (serve, read, delete, import)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from annuli.interfaces import web, web_data
from annuli.storage import initialise
from annuli.storage.portable import create_portable_bundle, import_bundle
from annuli.storage.writer import v2_db_path

SID = "confined-session-01"
EXPORT = f"projects/p/claude-code/2026-01-01_title_{SID[-12:]}.md"
CONTROL = [
    "index_v2.sqlite",
    "index.sqlite",
    "index.json",
    "ignored.json",
    "rules.md",
    "backups/2026-01-01_a_b.md",
    "projects/p/claude-code/notes.md",
    "projects/2026-01-01_a_b.md",
]


def _plant(root: Path, relative: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.name == "index_v2.sqlite":
        initialise(path).close()  # the delete route writes its tombstone here
    else:
        path.write_text("STORE-CONTENT", encoding="utf-8")
    return path


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    root = tmp_path / ".annuli"
    root.mkdir()
    for module in (web, web_data):
        monkeypatch.setattr(module, "OUTPUT_DIR", root)
        monkeypatch.setattr(module, "INDEX_PATH", root / "index.json")
        monkeypatch.setattr(module, "DELETED_SESSIONS_PATH", root / "deleted_sessions.json")
    return root


def _client(monkeypatch, export_path: str):
    entry = {"id": SID, "tool": None, "title": "t", "export_path": export_path}
    monkeypatch.setattr(web, "load_index", lambda: {"sessions": [dict(entry)], "stats": {}})
    return web.app.test_client()


@pytest.mark.parametrize("prefix", ["{root}/", "/x/.annuli/", "/home/other/.lore/"])
@pytest.mark.parametrize("name", CONTROL)
def test_other_files_are_neither_served_nor_deleted(home, monkeypatch, name, prefix):
    planted = _plant(home, name)
    client = _client(monkeypatch, prefix.format(root=home) + name)

    response = client.get(f"/export/{SID}")
    assert response.status_code == 404
    assert client.post(f"/session/{SID}/delete").status_code == 302
    assert client.post("/sessions/bulk-delete", data={"session_id": SID}).status_code == 302
    assert planted.stat().st_size > 0


def test_a_real_export_is_served_and_deleted(home, monkeypatch):
    planted = _plant(home, EXPORT)
    client = _client(monkeypatch, str(planted))
    response = client.get(f"/export/{SID}")
    assert response.data == b"STORE-CONTENT"
    assert response.mimetype == "text/markdown"
    assert client.post(f"/session/{SID}/delete").status_code == 302
    assert not planted.exists()


def test_a_symlinked_export_is_refused(home, monkeypatch):
    store = _plant(home, "index_v2.sqlite")
    link = home / EXPORT
    link.parent.mkdir(parents=True)
    link.symlink_to(store)
    assert web_data.resolve_export_path(str(link)) is None


@pytest.mark.parametrize("mode", ["merge", "replace"])
@pytest.mark.parametrize(
    ("claimed", "kept"),
    [
        ("/x/.annuli/index_v2.sqlite", False),
        ("/x/.annuli/projects/p/claude-code/2026-01-01_other_someoneelse.md", False),
        (f"/x/.annuli/{EXPORT}", True),
    ],
)
def test_bundle_import_keeps_only_the_sessions_own_export(tmp_path, mode, claimed, kept):
    source, target = tmp_path / "a", tmp_path / ".annuli"
    source.mkdir()
    initialise(v2_db_path(source)).close()
    conn = sqlite3.connect(v2_db_path(source))
    conn.execute(
        "INSERT INTO sessions (id, tool, project, created, updated, export_path) "
        "VALUES (?, 'claude-code', '/p', '2026-01-01', '2026-01-01', ?)",
        (SID, claimed),
    )
    conn.commit()
    conn.close()
    _plant(target, EXPORT)
    _plant(target, "projects/p/claude-code/2026-01-01_other_someoneelse.md")

    bundle = create_portable_bundle(source, tmp_path / "b.zip").bundle
    import_bundle(bundle, target, mode=mode)
    conn = sqlite3.connect(v2_db_path(target))
    (stored,) = conn.execute("SELECT export_path FROM sessions WHERE id = ?", (SID,)).fetchone()
    conn.close()
    assert stored == (str((target / EXPORT).resolve()) if kept else None), json.dumps(claimed)
