"""Several threads or processes open a store that does not exist or is outdated (#223).

The web UI, the worker, the CLI and the MCP server all create and migrate the store
on first use, so a new user's first page load used to fail with ``UNIQUE constraint
failed: schema_version.version``, ``duplicate column name`` or ``database is locked``.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

from annuli.core.models import Role, Tool, UnifiedMessage, UnifiedSession
from annuli.exporters.index import IndexBuilder
from annuli.exporters.markdown import MarkdownExporter
from annuli.services import index as index_service
from annuli.storage import add_memory, list_memory
from annuli.storage import schema as schema_module
from annuli.storage.schema import (
    MIGRATIONS,
    SCHEMA_VERSION,
    apply_migrations,
    current_version,
    initialise,
    open_connection,
    open_v2_connection,
)

ROOT = Path(__file__).resolve().parents[1]
OPENERS = {"initialise": initialise, "open_v2_connection": open_v2_connection}


def _race(count, work):
    """Run ``work(i)`` in ``count`` threads released together; return the exceptions."""
    barrier = threading.Barrier(count)
    errors: list[Exception] = []

    def run(i):
        barrier.wait()
        try:
            work(i)
        except Exception as exc:  # noqa: BLE001 - collected for the assertion
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return errors


def _recorded_versions(db):
    conn = sqlite3.connect(db)
    try:
        return [r[0] for r in conn.execute("SELECT version FROM schema_version ORDER BY version")]
    finally:
        conn.close()


ALL_VERSIONS = [version for version, _, _ in MIGRATIONS]


@pytest.mark.parametrize("opener", OPENERS)
def test_threads_create_the_store_together(tmp_path, opener):
    for round_no in range(5):
        db = tmp_path / str(round_no) / "index_v2.sqlite"
        errors = _race(12, lambda _i, db=db: OPENERS[opener](db).close())
        assert errors == []
        assert _recorded_versions(db) == ALL_VERSIONS


_CHILD = """
import sys
from pathlib import Path
from annuli.storage import schema
print("ready", flush=True)
sys.stdin.readline()
conn = getattr(schema, sys.argv[2])(Path(sys.argv[1]))
print(schema.current_version(conn), flush=True)
"""


@pytest.mark.parametrize("opener", OPENERS)
def test_processes_create_the_store_together(tmp_path, opener):
    children = []
    for _ in range(8):
        children.append(
            subprocess.Popen(
                [sys.executable, "-c", _CHILD, str(tmp_path / "index_v2.sqlite"), opener],
                cwd=ROOT,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        )
    for child in children:
        assert child.stdout.readline().strip() == "ready"
    for child in children:
        child.stdin.write("go\n")
        child.stdin.flush()
    results = [child.communicate(timeout=60) for child in children]

    assert [err for _, err in results if err] == []
    assert [out.strip() for out, _ in results] == [str(SCHEMA_VERSION)] * len(children)
    assert _recorded_versions(tmp_path / "index_v2.sqlite") == ALL_VERSIONS


def test_threads_upgrade_an_old_store_once_and_keep_its_rows(tmp_path, monkeypatch):
    db = tmp_path / "index_v2.sqlite"
    with monkeypatch.context() as patch:
        patch.setattr(schema_module, "MIGRATIONS", MIGRATIONS[:16])
        conn = initialise(db)
    conn.execute(
        "INSERT INTO sessions(id, tool, title, created, updated) VALUES ('s', 'codex', 't', '', '')"
    )
    conn.execute(
        "INSERT INTO messages(session_id, seq, role, content) VALUES ('s', 0, 'user', 'x')"
    )
    conn.close()

    assert _race(12, lambda _i: open_v2_connection(db).close()) == []

    assert _recorded_versions(db) == ALL_VERSIONS
    conn = open_connection(db)
    assert conn.execute("SELECT content FROM messages").fetchall()[0][0] == "x"
    conn.close()


def test_migration_waits_longer_than_the_normal_busy_timeout(tmp_path):
    """Another process may need more than ``busy_timeout`` to upgrade a large archive."""
    db = tmp_path / "index_v2.sqlite"
    holder = open_connection(db)
    holder.execute("BEGIN IMMEDIATE")
    result: list[object] = []

    def migrate():
        conn = open_connection(db)
        conn.execute("PRAGMA busy_timeout = 50")
        try:
            result.append(apply_migrations(conn))
            result.append(conn.execute("PRAGMA busy_timeout").fetchone()[0])
        except sqlite3.Error as exc:
            result.append(exc)
        finally:
            conn.close()

    thread = threading.Thread(target=migrate)
    thread.start()
    time.sleep(0.5)
    holder.execute("COMMIT")
    thread.join()
    holder.close()
    assert result == [SCHEMA_VERSION, 50]


def test_an_up_to_date_store_opens_while_another_writer_holds_the_lock(tmp_path):
    db = tmp_path / "index_v2.sqlite"
    writer = initialise(db)
    writer.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    conn = open_v2_connection(db)
    assert current_version(conn) == SCHEMA_VERSION
    assert time.monotonic() - started < 2
    conn.close()
    writer.close()


def test_first_memories_written_together_are_all_stored(tmp_path):
    assert _race(10, lambda i: add_memory(tmp_path, "fact", f"Memory {i}", f"body {i}")) == []
    assert len(list_memory(tmp_path)) == 10


def _session(sid="race-session"):
    when = datetime(2026, 1, 1)
    return UnifiedSession(
        tool=Tool.CLAUDE_CODE,
        session_id=sid,
        created_at=when,
        last_updated=when,
        project_path="/p",
        title="A realistic session title",
        messages=[UnifiedMessage(role=Role.USER, content="body " * 2000, timestamp=when)],
    )


def test_threads_open_an_old_legacy_index_together(tmp_path):
    for round_no in range(5):
        builder = IndexBuilder(tmp_path / str(round_no))
        builder.output_dir.mkdir()
        conn = sqlite3.connect(builder.sqlite_path)  # before "prompts" and "prompt_outline"
        conn.execute(
            "CREATE TABLE sessions (id TEXT PRIMARY KEY, tool TEXT, project TEXT, thread_id TEXT, "
            "title TEXT, created TEXT, updated TEXT, messages INTEGER, export_path TEXT, "
            "search_text TEXT)"
        )
        conn.close()
        assert _race(12, lambda _i, b=builder: b._open_legacy_sqlite().close()) == []


def test_a_running_build_does_not_lock_the_legacy_index(tmp_path):
    """The write lock was held for the whole extraction: a second build failed after 5 s."""
    seen = []

    def sessions():
        other = sqlite3.connect(tmp_path / "index.sqlite", timeout=0)
        other.execute("BEGIN IMMEDIATE")
        other.rollback()
        other.close()
        seen.append(True)
        yield _session()

    for _ in range(2):  # the second build replaces the rows of the first
        IndexBuilder(tmp_path).build_index(sessions(), {})

    assert len(seen) == 2
    conn = sqlite3.connect(tmp_path / "index.sqlite")
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM sessions_fts").fetchone()[0] == 1
    conn.close()


def test_two_exports_of_one_session_do_not_steal_each_others_temp_file(tmp_path):
    exporter = MarkdownExporter(tmp_path)
    session = _session()

    def export(_i):
        for _ in range(20):
            exporter.export_session(session, force=True)

    assert _race(8, export) == []
    assert [p.suffix for p in tmp_path.rglob("*") if p.is_file()] == [".md"]


def _errors_reading_json_while(path, write):
    """Parse ``path`` in a loop while ``write()`` replaces it; return the parse errors."""
    stop = threading.Event()
    errors: list[Exception] = []

    def read():
        while not stop.is_set():
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except ValueError as exc:
                errors.append(exc)

    reader = threading.Thread(target=read)
    reader.start()
    try:
        for _ in range(20):
            write()
    finally:
        stop.set()
        reader.join()
    return errors


def test_index_json_stays_readable_during_a_web_reload(tmp_path, monkeypatch):
    from annuli.interfaces import web
    from annuli.interfaces.routes import jobs

    payload = {"sessions": [{"id": f"s{i}", "tool": "codex"} for i in range(3000)]}
    web.INDEX_PATH.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(web, "load_index", lambda: payload)
    monkeypatch.setattr(jobs, "_build_index_from_extractors", lambda **_kwargs: [])

    assert _errors_reading_json_while(web.INDEX_PATH, jobs._reload_sessions_index) == []
    if sys.platform != "win32":
        assert web.INDEX_PATH.stat().st_mode & 0o777 == 0o600


def test_deleted_sessions_json_stays_readable_while_it_is_saved(tmp_path):
    path = tmp_path / "deleted_sessions.json"
    ids = {f"session-{i}" for i in range(20000)}
    index_service.save_deleted_session_ids(ids, tmp_path, path)
    save = lambda: index_service.save_deleted_session_ids(ids, tmp_path, path)  # noqa: E731
    assert _errors_reading_json_while(path, save) == []


def test_parallel_first_loads_build_the_index_once(tmp_path, monkeypatch):
    builds = []

    def build(output_dir, _index_path, **_kwargs):
        builds.append(True)
        time.sleep(0.1)
        IndexBuilder(output_dir).build_index([_session()], {})

    monkeypatch.setattr(index_service, "build_search_index", build)
    loaded = []
    errors = _race(
        10,
        lambda _i: loaded.append(
            index_service.load_index(tmp_path / "index.json", tmp_path, set())["sessions"]
        ),
    )

    assert errors == []
    assert len(builds) == 1
    assert [len(sessions) for sessions in loaded] == [1] * 10


def test_a_store_that_was_never_indexed_is_not_served_as_an_empty_archive(tmp_path, monkeypatch):
    """The first build creates the store long before it commits the sessions."""
    add_memory(tmp_path, "fact", "Only a memory", "no session was indexed yet")
    monkeypatch.setattr(
        index_service,
        "build_search_index",
        lambda output_dir, *_a, **_k: IndexBuilder(output_dir).build_index([_session()], {}),
    )
    index = index_service.load_index(tmp_path / "index.json", tmp_path, set())
    assert [entry["id"] for entry in index["sessions"]] == ["race-session"]


def test_dashboard_renders_when_the_first_index_build_fails(monkeypatch):
    from annuli.interfaces import web

    def build(*_args, **_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(index_service, "build_search_index", build)
    index_service.clear_index_cache()
    assert web.app.test_client().get("/").status_code == 200
