"""The web process must not wait for the embedding model (it is downloaded on first use)."""

import sys
import threading
import time
import types
from datetime import datetime

import pytest

from annuli.core.models import Role, Tool, UnifiedMessage, UnifiedSession
from annuli.storage import embeddings
from annuli.storage.schema import open_connection
from annuli.storage.writer import write_sessions


@pytest.fixture
def slow_model(monkeypatch, tmp_path):
    """fastembed whose model load blocks until the returned event is set."""
    release = threading.Event()

    class TextEmbedding:
        loads = 0

        def __init__(self, **_kwargs):
            type(self).loads += 1
            assert release.wait(20)

        def embed(self, texts):
            return [[0.1] * embeddings.EMBEDDING_DIM for _ in texts]

    module = types.ModuleType("fastembed")
    module.TextEmbedding = TextEmbedding
    monkeypatch.setitem(sys.modules, "fastembed", module)
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(tmp_path / "models"))
    monkeypatch.setattr(embeddings, "_model", None)
    monkeypatch.setattr(embeddings, "_model_failed", False)
    embeddings._embed_text_cached.cache_clear()
    embeddings.defer_model_load()
    yield release, TextEmbedding
    release.set()
    for thread in threading.enumerate():
        if thread.name == "annuli-embedding-model":
            thread.join(10)


def _wait_for(check):
    deadline = time.monotonic() + 10
    while not check():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.02)


def test_embed_text_returns_at_once_while_the_model_loads(slow_model):
    release, model = slow_model
    assert embeddings.embed_text("query") is None
    assert embeddings.embed_text("query") is None
    release.set()
    _wait_for(lambda: embeddings.embed_text("query") is not None)
    assert model.loads == 1


def test_index_write_returns_first_and_vectors_follow(slow_model, tmp_path):
    if not embeddings.sqlite_vec_available():
        pytest.skip("sqlite-vec not installed")
    release, _ = slow_model
    now = datetime(2026, 1, 1)
    message = UnifiedMessage(role=Role.USER, content="hello docker", timestamp=now)

    def session(session_id):
        return UnifiedSession(
            session_id=session_id,
            tool=Tool.CLAUDE_CODE,
            project_path="/demo",
            created_at=now,
            last_updated=now,
            messages=[message],
        )

    db = tmp_path / "index_v2.sqlite"
    assert write_sessions(db, [session("s1"), session("s2")]) == 2  # returns, model still loading

    conn = open_connection(db)
    try:
        # Deleted while the model was loading: it must not get a vector afterwards.
        conn.execute("DELETE FROM sessions WHERE id = 's2'")
        conn.commit()
        release.set()

        def vector_ids():
            try:
                return [r[0] for r in conn.execute("SELECT session_id FROM session_embedding_meta")]
            except Exception:  # noqa: BLE001 - table is created by the background pass
                return []

        _wait_for(vector_ids)
        _wait_for(
            lambda: not any(t.name == "annuli-embedding-model" for t in threading.enumerate())
        )
        assert vector_ids() == ["s1"]
    finally:
        conn.close()
