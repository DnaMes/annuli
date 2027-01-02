"""An incremental update must leave the same index as a full rebuild, and lose nothing.

Covers every command that rewrites the index (export, reindex, mv, sync, watch): each
one used to re-parse all sources, and all but ``export`` dropped sessions whose source
file was already gone from ``index.json``.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from argparse import Namespace
from pathlib import Path

import pytest

import annuli_cli
from annuli.extractors.base import BaseExtractor
from annuli.extractors.claude import ClaudeCodeExtractor
from annuli.services import extraction
from annuli.services.discovery import read_last_discovery
from annuli.storage.writer import StreamingV2Writer, v2_db_path
from annuli.utils.home_discovery import _discover_cached

KEY = "-home-user-app"


def _rows(session_id: str, prompts: int) -> str:
    rows = []
    for i in range(prompts):
        for role in ("user", "assistant"):
            rows.append(
                {
                    "type": role,
                    "timestamp": f"2025-06-15T10:{i:02d}:00",
                    "sessionId": session_id,
                    "message": {"role": role, "content": f"{session_id} {role} text {i}"},
                    "uuid": f"{session_id}-{role}-{i}",
                }
            )
    return "\n".join(json.dumps(row) for row in rows)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(BaseExtractor, "MIN_USER_PROMPTS", 3)
    monkeypatch.setenv("HOME", str(tmp_path))
    _discover_cached.cache_clear()
    project = tmp_path / ".claude" / "projects" / KEY
    project.mkdir(parents=True)
    for name in ("kept", "grows", "gone"):
        (project / f"{name}.jsonl").write_text(_rows(name, 3), encoding="utf-8")
    (project / "short.jsonl").write_text(_rows("short", 1), encoding="utf-8")
    for module in (annuli_cli, extraction):
        monkeypatch.setattr(module, "get_all_extractors", lambda: [ClaudeCodeExtractor()])

    parsed: list[str] = []
    original = ClaudeCodeExtractor._parse_session

    def counting(self, path, *args, **kwargs):
        parsed.append(Path(path).stem)
        return original(self, path, *args, **kwargs)

    monkeypatch.setattr(ClaudeCodeExtractor, "_parse_session", counting)
    return tmp_path / "out", project, parsed


def _args(out: Path, **extra) -> Namespace:
    base = {"output_dir": str(out), "tool": None, "project": None, "session_id": None}
    return Namespace(**{**base, **extra})


def _touch(path: Path, text: str) -> None:
    before = path.stat().st_mtime_ns if path.exists() else 0
    path.write_text(text, encoding="utf-8")
    os.utime(path, ns=(before + 5_000_000_000,) * 2 if before else None)


def _snapshot(out: Path) -> dict:
    """Everything a reader can see in the three stores, without write times and row ids."""
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    sessions = {
        e["id"]: {**e, "keywords": sorted(e.get("keywords") or [])} for e in index["sessions"]
    }
    keywords = {word: sorted(ids) for word, ids in index["search_index"].items()}
    legacy = sqlite3.connect(out / "index.sqlite")
    v2 = sqlite3.connect(v2_db_path(out))
    try:
        columns = [
            row[1]
            for row in v2.execute("PRAGMA table_info(sessions)")
            if row[1] != "source_revision_id"
        ]
        return {
            "json": sessions,
            "stats": index["stats"],
            "keywords": keywords,
            "legacy": sorted(legacy.execute("SELECT * FROM sessions").fetchall()),
            "legacy_fts": sorted(legacy.execute("SELECT * FROM sessions_fts").fetchall()),
            "v2": v2.execute(f"SELECT {', '.join(columns)} FROM sessions ORDER BY id").fetchall(),
            "messages": v2.execute(
                "SELECT session_id, seq, role, content, timestamp FROM messages "
                "ORDER BY session_id, seq"
            ).fetchall(),
            "fts": sorted(
                v2.execute(
                    "SELECT entity_type, entity_id, tool, project, title, body FROM search_index"
                ).fetchall()
            ),
        }
    finally:
        legacy.close()
        v2.close()


def _message_count(out: Path, session_id: str) -> int:
    conn = sqlite3.connect(v2_db_path(out))
    try:
        return conn.execute(
            "SELECT count(*) FROM messages WHERE session_id = ?", (session_id,)
        ).fetchone()[0]
    finally:
        conn.close()


def _change_sources(project: Path) -> None:
    _touch(project / "grows.jsonl", _rows("grows", 5))
    (project / "new.jsonl").write_text(_rows("new", 4), encoding="utf-8")
    (project / "gone.jsonl").unlink()


@pytest.mark.parametrize("command", ["cmd_export", "cmd_reindex"])
def test_incremental_update_equals_full_rebuild(env, command):
    out, project, parsed = env
    annuli_cli.cmd_export(_args(out))
    _change_sources(project)
    parsed.clear()

    getattr(annuli_cli, command)(_args(out, full=False))
    incremental = _snapshot(out)
    assert sorted(parsed) == ["grows", "new"]

    parsed.clear()
    getattr(annuli_cli, command)(_args(out, full=True))

    assert sorted(parsed) == ["grows", "kept", "new", "short"]
    assert sorted(incremental["json"]) == ["gone", "grows", "kept", "new"]
    assert _snapshot(out) == incremental


def test_mv_equals_full_rebuild_and_parses_nothing(env):
    out, _project, parsed = env
    annuli_cli.cmd_export(_args(out))
    parsed.clear()

    rc = annuli_cli.cmd_mv(_args(out, old_project="/home/user/app", new_project="/home/user/new"))
    moved = _snapshot(out)

    assert not rc
    assert parsed == []
    paths = [entry["export_path"] for entry in moved["json"].values()]
    assert paths and all("/projects/home-user-new/" in p and Path(p).is_file() for p in paths)

    annuli_cli.cmd_reindex(_args(out, full=True))
    assert _snapshot(out) == moved
    assert not (out / "projects" / "home-user-app").exists()


@pytest.mark.parametrize("command", ["cmd_reindex", "cmd_sync"])
def test_rebuild_keeps_sessions_and_messages_of_deleted_sources(env, command):
    out, project, _parsed = env
    annuli_cli.cmd_export(_args(out))
    before = _snapshot(out)
    shutil.rmtree(project)

    getattr(annuli_cli, command)(_args(out, tool="claude-code", full=True))

    assert sorted(_snapshot(out)["json"]) == sorted(before["json"])
    assert _message_count(out, "gone") == 6


def test_rows_missing_from_the_json_index_come_back_from_the_store(env):
    out, project, _parsed = env
    annuli_cli.cmd_export(_args(out))
    (project / "gone.jsonl").unlink()
    index_file = out / "index.json"
    payload = json.loads(index_file.read_text(encoding="utf-8"))
    payload["sessions"] = [s for s in payload["sessions"] if s["id"] != "gone"]
    index_file.write_text(json.dumps(payload), encoding="utf-8")
    store = _snapshot(out)

    annuli_cli.cmd_export(_args(out))

    after = _snapshot(out)
    assert sorted(after["json"]) == ["gone", "grows", "kept"]
    for part in ("v2", "messages", "fts"):
        assert after[part] == store[part]


def test_short_sessions_are_parsed_once_until_they_change(env, monkeypatch, capsys):
    out, project, parsed = env
    annuli_cli.cmd_export(_args(out))
    parsed.clear()
    capsys.readouterr()

    annuli_cli.cmd_export(_args(out))
    assert parsed == []
    assert "Skipped 1 session" in capsys.readouterr().err

    monkeypatch.setenv("ANNULI_MIN_USER_PROMPTS", "1")
    annuli_cli.cmd_export(_args(out))
    assert parsed == ["short"]
    assert "short" in _snapshot(out)["json"]

    monkeypatch.delenv("ANNULI_MIN_USER_PROMPTS")
    (project / "late.jsonl").write_text(_rows("late", 2), encoding="utf-8")
    annuli_cli.cmd_export(_args(out))
    _touch(project / "late.jsonl", _rows("late", 3))
    annuli_cli.cmd_export(_args(out))
    assert "late" in _snapshot(out)["json"]


def test_list_reads_unchanged_sessions_from_the_index(env, capsys):
    out, project, parsed = env
    annuli_cli.cmd_export(_args(out))
    _change_sources(project)
    parsed.clear()
    capsys.readouterr()

    annuli_cli.cmd_list(_args(out, since=None, format="json"))

    listed = {row["session_id"]: row["messages"] for row in json.loads(capsys.readouterr().out)}
    assert sorted(parsed) == ["grows", "new"]
    assert listed == {"grows": 10, "kept": 6, "new": 8}


def test_a_second_copy_of_a_session_is_not_written_again(env, monkeypatch):
    out, project, _parsed = env
    copy = project.parent / "-home-user-moved"
    shutil.copytree(project, copy)
    annuli_cli.cmd_export(_args(out))
    before = _snapshot(out)
    written = []
    original = StreamingV2Writer.add_full
    monkeypatch.setattr(
        StreamingV2Writer, "add_full", lambda self, s: (written.append(s), original(self, s))
    )

    annuli_cli.cmd_export(_args(out))

    assert written == []
    assert _snapshot(out) == before


def test_message_rows_stay_together_and_unchanged_ones_keep_their_ids(env):
    out, project, _parsed = env
    annuli_cli.cmd_export(_args(out))

    def row_ids(session_id: str) -> list[int]:
        conn = sqlite3.connect(v2_db_path(out))
        try:
            sql = "SELECT id FROM messages WHERE session_id = ? ORDER BY seq"
            return [row[0] for row in conn.execute(sql, (session_id,))]
        finally:
            conn.close()

    before = row_ids("kept")
    _touch(project / "grows.jsonl", _rows("grows", 5))
    annuli_cli.cmd_export(_args(out, full=True))

    assert row_ids("kept") == before
    grown = row_ids("grows")
    assert len(grown) == 10
    assert grown == list(range(grown[0], grown[0] + 10))


def test_sync_of_one_tool_records_its_counters(env):
    out, project, _parsed = env
    annuli_cli.cmd_export(_args(out))
    (project / "new.jsonl").write_text(_rows("new", 4), encoding="utf-8")

    annuli_cli.cmd_sync(_args(out, tool="claude-code"))

    assert read_last_discovery(out)["claude-code"]["files_matched"] == 5
    assert "new" in _snapshot(out)["json"]
