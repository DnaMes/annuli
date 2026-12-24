"""First-run UX: skip summaries, missing-index message, search output, semantic hint."""

from __future__ import annotations

import argparse
import builtins
import json
import logging
from pathlib import Path

import pytest

import annuli_cli
from annuli.extractors.base import BaseExtractor
from annuli.interfaces import web
from annuli.services.extraction import build_search_index
from annuli.storage import embeddings


class _FakeExtractor:
    def __init__(self, skip_counts: dict[str, int], min_prompts: int = 3) -> None:
        self.skip_counts = skip_counts
        self._min_prompts = min_prompts

    def _effective_thresholds(self) -> tuple[int, int, int]:
        return (1, 0, self._min_prompts)


def test_skip_summary_explains_too_few_prompts(capsys):
    annuli_cli._print_skip_summary([_FakeExtractor({"too_few_user_prompts": 2})])
    captured = capsys.readouterr()
    assert captured.out == ""
    assert (
        "Skipped 2 sessions with fewer than 3 user prompts "
        "(set ANNULI_MIN_USER_PROMPTS=1 to include them)"
    ) in captured.err


def test_skip_summary_sums_reasons_across_extractors(capsys):
    extractors = [
        _FakeExtractor({"too_few_user_prompts": 1, "parse_error": 1}),
        _FakeExtractor({"too_few_user_prompts": 1, "too_little_content": 3}),
    ]
    annuli_cli._print_skip_summary(extractors)
    err = capsys.readouterr().err
    assert "Skipped 2 sessions with fewer than 3 user prompts" in err
    assert "Skipped 3 sessions with too little content" in err
    assert "Skipped 1 (parse error)" in err


def test_skip_summary_silent_when_nothing_skipped(capsys):
    annuli_cli._print_skip_summary([_FakeExtractor({}), _FakeExtractor({"x": 0})])
    assert capsys.readouterr().err == ""


def test_search_without_index_prints_stats_message(tmp_path, capsys):
    args = argparse.Namespace(
        query="anything",
        output_dir=str(tmp_path),
        tool=None,
        project=None,
        include_automated=False,
    )
    rc = annuli_cli.cmd_search(args)
    assert rc is None
    assert capsys.readouterr().out.strip() == "No index found. Run 'annuli export --all' first."


def _search_args(tmp_path, query="q"):
    (tmp_path / "index.json").write_text("{}", encoding="utf-8")
    return argparse.Namespace(
        query=query,
        output_dir=str(tmp_path),
        tool=None,
        project=None,
        include_automated=False,
    )


def _hit(score: float) -> list[dict]:
    session = {
        "tool": "claude-code",
        "title": "Hit",
        "id": "abc123",
        "created": "2026-01-01",
        "messages": 3,
    }
    return [{"session": session, "score": score}]


def test_search_singular_result_and_rounded_score(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("annuli.services.index.search_index", lambda *a, **k: _hit(-1.63e-06))
    annuli_cli.cmd_search(_search_args(tmp_path))
    out = capsys.readouterr().out
    assert "Found 1 result for 'q':" in out
    assert "Score: -0.000 |" in out
    assert "e-06" not in out


def test_search_plural_results_keeps_three_decimals(tmp_path, capsys, monkeypatch):
    hits = _hit(0.123456) * 2
    monkeypatch.setattr("annuli.services.index.search_index", lambda *a, **k: hits)
    annuli_cli.cmd_search(_search_args(tmp_path))
    out = capsys.readouterr().out
    assert "Found 2 results for 'q':" in out
    assert out.count("Score: 0.123 |") == 2


def test_semantic_unavailable_hint_when_fastembed_missing(monkeypatch, caplog):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "fastembed":
            raise ImportError("No module named 'fastembed'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.setattr(embeddings, "_model", None)
    monkeypatch.setattr(embeddings, "_model_failed", False)
    with caplog.at_level(logging.WARNING, logger=embeddings.logger.name):
        assert embeddings._get_model() is None
    message = caplog.records[-1].getMessage()
    assert message.startswith(
        "Embedding model unavailable, semantic search disabled: No module named 'fastembed'"
    )
    assert "pipx inject annuli fastembed sqlite-vec" in message


@pytest.mark.parametrize("exc", [RuntimeError("boom")])
def test_semantic_hint_only_for_import_errors(monkeypatch, caplog, exc):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "fastembed":
            raise exc
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    monkeypatch.setattr(embeddings, "_model", None)
    monkeypatch.setattr(embeddings, "_model_failed", False)
    with caplog.at_level(logging.WARNING, logger=embeddings.logger.name):
        assert embeddings._get_model() is None
    assert "pip install" not in caplog.records[-1].getMessage()


def _one_prompt_session(home: Path) -> None:
    records = [
        {
            "type": kind,
            "uuid": f"solo-{kind}",
            "sessionId": "solo-session-0001",
            "timestamp": "2026-01-01T10:00:00Z",
            "message": {"role": kind, "content": "Why is the build slow?"},
        }
        for kind in ("user", "assistant")
    ]
    path = home / ".claude" / "projects" / "-repo-solo" / "solo-session-0001.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")


def test_empty_list_and_empty_web_views_name_the_short_sessions(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(BaseExtractor, "MIN_USER_PROMPTS", 3)
    monkeypatch.delenv("ANNULI_MIN_USER_PROMPTS", raising=False)
    home = tmp_path / "home"
    _one_prompt_session(home)
    monkeypatch.setenv("HOME", str(home))
    line = (
        "Skipped 1 session with fewer than 3 user prompts "
        "(set ANNULI_MIN_USER_PROMPTS=1 to include them)"
    )

    annuli_cli.cmd_list(
        argparse.Namespace(tool="claude-code", since=None, project=None, format="table")
    )
    assert line in capsys.readouterr().err

    out_dir = tmp_path / "out"
    build_search_index(out_dir, out_dir / "index.json", incremental=False)
    monkeypatch.setattr(web, "OUTPUT_DIR", out_dir)
    monkeypatch.setattr(web, "INDEX_PATH", out_dir / "index.json")
    web.clear_index_cache()
    client = web.app.test_client()
    for url in ("/", "/sessions"):
        assert line in client.get(url).get_data(as_text=True), url


def test_check_without_any_tool_says_what_to_do_next(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(annuli_cli, "get_all_extractors", lambda: [])
    annuli_cli.cmd_check(argparse.Namespace(deep=False, output_dir=str(tmp_path)))
    out = capsys.readouterr().out
    assert "Summary: 0/0 tools available." in out
    assert "No AI tool data directories found" in out
    assert "docs/INSTALL.md" in out
