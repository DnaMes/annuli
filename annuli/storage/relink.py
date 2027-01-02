"""Follow moved export folders in every store without rebuilding the index (``annuli mv``)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Mapping, Optional

from .freshness import stamp_store
from .schema import open_v2_connection
from .writer import v2_db_path


def _relinked(export_path: Optional[str], folders: Mapping[str, str]) -> Optional[str]:
    """``export_path`` with its ``projects/<folder>`` part replaced, or None if unaffected."""
    parts = Path(export_path).parts if export_path else ()
    if len(parts) < 4 or parts[-4] != "projects" or parts[-3] not in folders:
        return None
    return str(Path(*parts[:-3], folders[parts[-3]], *parts[-2:]))


def _update_rows(conn: sqlite3.Connection, folders: Mapping[str, str]) -> int:
    rows = conn.execute("SELECT id, export_path FROM sessions WHERE export_path IS NOT NULL")
    changes = [(new, row[0]) for row in rows if (new := _relinked(row[1], folders))]
    conn.executemany("UPDATE sessions SET export_path = ? WHERE id = ?", changes)
    return len(changes)


@contextmanager
def relinked_exports(output_dir: Path, folders: Mapping[str, str]) -> Iterator[list[int]]:
    """Lock the stores, let the caller move ``folders`` (old -> new key), then relink the rows.

    The write locks come first: if a sync is running this raises
    ``sqlite3.OperationalError`` before anything was moved. Yields a list whose only item
    is the number of relinked sessions, set on exit.
    """
    from ..exporters.index import write_index_json

    relinked = [0]
    index_path = output_dir / "index.json"
    conns: list[sqlite3.Connection] = []
    try:
        v2: Optional[sqlite3.Connection] = None
        if v2_db_path(output_dir).exists():
            v2 = open_v2_connection(v2_db_path(output_dir))
            conns.append(v2)
        if (output_dir / "index.sqlite").exists():
            conns.append(
                sqlite3.connect(output_dir / "index.sqlite", timeout=30, isolation_level=None)
            )
        for conn in conns:
            conn.execute("BEGIN IMMEDIATE")

        yield relinked

        relinked[0] = max((_update_rows(conn, folders) for conn in conns), default=0)
        if index_path.exists():
            index = json.loads(index_path.read_text(encoding="utf-8"))
            for entry in index.get("sessions") or []:
                entry["export_path"] = _relinked(entry.get("export_path"), folders) or entry.get(
                    "export_path"
                )
            write_index_json(index_path, index)
        if v2 is not None:
            stamp_store(v2)  # after index.json: an older stamp would mark the store stale
        for conn in conns:
            conn.execute("COMMIT")
    finally:
        for conn in conns:
            conn.close()  # rolls back whatever was not committed
