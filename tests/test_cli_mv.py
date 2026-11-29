"""``annuli mv`` moves export folders; ``annuli reindex`` warns about orphaned keys (#66).

A project that moved on disk kept its old folder under ``projects/`` forever,
including the ``<key>--claude-worktrees-*`` variants. ``mv`` renames them and
reindexes; ``reindex`` reports folders whose source path is gone.
"""

from __future__ import annotations

from argparse import Namespace
from pathlib import Path

import annuli_cli


def _args(output_dir: Path, **extra) -> Namespace:
    base = {"output_dir": str(output_dir), "old_project": "", "new_project": ""}
    base.update(extra)
    return Namespace(**base)


def _export_folder(root: Path, key: str, project: str, session_id: str) -> Path:
    tool_dir = root / "projects" / key / "claude-code"
    tool_dir.mkdir(parents=True)
    export = tool_dir / f"2026-01-01_{session_id}.md"
    export.write_text(
        f"---\ntool: claude-code\nsession_id: {session_id}\nproject: {project}\n---\n",
        encoding="utf-8",
    )
    return export


class _UnavailableExtractor:
    def is_available(self) -> bool:
        return False


def _stub_extractors(monkeypatch) -> None:
    monkeypatch.setattr(annuli_cli, "OpenCodeExtractor", lambda **kwargs: _UnavailableExtractor())
    monkeypatch.setattr(annuli_cli, "_get_extractors_for_tool", lambda tool: [])


def test_mv_moves_folder_and_claude_worktree_variants(tmp_path, monkeypatch):
    _export_folder(tmp_path, "home-u-old", "/home/u/old", "s1")
    _export_folder(
        tmp_path, "home-u-old--claude-worktrees-feat", "/home/u/old/.claude/worktrees/feat", "s2"
    )
    reindexed = []
    monkeypatch.setattr(annuli_cli, "cmd_reindex", lambda args: reindexed.append(args))

    rc = annuli_cli.cmd_mv(_args(tmp_path, old_project="/home/u/old", new_project="/home/u/new"))

    assert rc is None
    assert reindexed, "mv must reindex after moving"
    assert (tmp_path / "projects" / "home-u-new" / "claude-code").is_dir()
    assert (tmp_path / "projects" / "home-u-new--claude-worktrees-feat" / "claude-code").is_dir()
    assert not (tmp_path / "projects" / "home-u-old").exists()


def test_mv_missing_key_fails_without_touching_anything(tmp_path, capsys):
    _export_folder(tmp_path, "home-u-other", "/home/u/other", "s1")

    rc = annuli_cli.cmd_mv(
        _args(tmp_path, old_project="/home/u/missing", new_project="/home/u/new")
    )

    assert rc == 1
    assert "no export folder" in capsys.readouterr().err
    assert (tmp_path / "projects" / "home-u-other").is_dir()
    assert not (tmp_path / "projects" / "home-u-new").exists()


def test_mv_refuses_to_overwrite_an_existing_folder(tmp_path, capsys):
    _export_folder(tmp_path, "home-u-old", "/home/u/old", "s1")
    _export_folder(tmp_path, "home-u-new", "/home/u/new", "s2")

    rc = annuli_cli.cmd_mv(_args(tmp_path, old_project="/home/u/old", new_project="/home/u/new"))

    assert rc == 1
    assert "already exists" in capsys.readouterr().err
    assert (tmp_path / "projects" / "home-u-old").is_dir()


def test_reindex_warns_about_orphaned_project_key(tmp_path, monkeypatch, capsys):
    _export_folder(tmp_path, "home-u-gone", "/home/u/gone", "s1")
    _export_folder(tmp_path, "home-u-alive", str(tmp_path), "s2")
    _stub_extractors(monkeypatch)

    annuli_cli.cmd_reindex(_args(tmp_path))

    err = capsys.readouterr().err
    assert "projects/home-u-gone" in err
    assert "no longer exists" in err
    assert "/home/u/gone" in err
    assert "home-u-alive" not in err
