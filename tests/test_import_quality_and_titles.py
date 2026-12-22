from datetime import datetime
from pathlib import Path

from annuli.core.models import Role, Tool, UnifiedMessage, UnifiedSession
from annuli.exporters.index import IndexBuilder
from annuli.extractors.base import BaseExtractor
from annuli_cli import _is_low_value_index_entry


class _DummyExtractor(BaseExtractor):
    @property
    def tool(self) -> Tool:
        return Tool.CODEX

    def extract_sessions(self):
        return iter(())


def _session(messages, title=None):
    now = datetime(2026, 3, 4, 12, 0, 0)
    return UnifiedSession(
        tool=Tool.GEMINI_CLI,
        session_id="ses_test_abcdef12",
        created_at=now,
        last_updated=now,
        messages=messages,
        title=title,
    )


def test_extract_prompt_outline_skips_kryptic_command_markup():
    builder = IndexBuilder(Path("/tmp"))
    messages = [
        UnifiedMessage(
            role=Role.USER,
            content="<command-name>login</command-name> <command-message>login</command-message>",
            timestamp=datetime(2026, 3, 4, 12, 0, 0),
        ),
        UnifiedMessage(
            role=Role.USER,
            content="please fix docker compose startup crash",
            timestamp=datetime(2026, 3, 4, 12, 1, 0),
        ),
    ]

    outline = builder._extract_prompt_outline(_session(messages))

    assert outline == "please fix docker compose startup crash"


def test_infer_title_rejects_low_quality_native_title():
    builder = IndexBuilder(Path("/tmp"))
    session = _session([], title="<command-name>login</command-name>")

    title = builder._infer_title(session, "clean install on fedora 43")

    assert "clean install on fedora 43" in title
    assert title.endswith("abcdef12")


def test_should_import_session_allows_single_prompt_session_after_relaxation():
    extractor = _DummyExtractor()
    session = _session(
        [
            UnifiedMessage(
                role=Role.USER,
                content="one prompt only",
                timestamp=datetime(2026, 3, 4, 12, 0, 0),
            ),
            UnifiedMessage(
                role=Role.ASSISTANT,
                content="long answer " * 400,
                timestamp=datetime(2026, 3, 4, 12, 1, 0),
            ),
        ]
    )

    assert extractor.should_import_session(session) is True


def _thin_session():
    """A session with a single user prompt and little content."""
    return _session(
        [
            UnifiedMessage(
                role=Role.USER,
                content="hi",
                timestamp=datetime(2026, 3, 4, 12, 0, 0),
            ),
        ]
    )


def test_skip_counts_tracks_dropped_sessions(monkeypatch):
    """Capture retains thin sessions while post-capture quality evaluation flags them (#153)."""
    monkeypatch.setenv("ANNULI_MIN_USER_PROMPTS", "3")
    extractor = _DummyExtractor()

    assert extractor.should_import_session(_thin_session()) is True
    assert extractor.quality_filter_reason(_thin_session()) == "too_few_user_prompts"


def test_min_user_prompts_env_override(monkeypatch):
    """ANNULI_MIN_USER_PROMPTS adjusts post-capture quality evaluation without dropping capture."""
    extractor = _DummyExtractor()
    session = _session(
        [
            UnifiedMessage(
                role=Role.USER,
                content="single but meaningful prompt",
                timestamp=datetime(2026, 3, 4, 12, 0, 0),
            ),
        ]
    )

    monkeypatch.setenv("ANNULI_MIN_USER_PROMPTS", "3")
    assert extractor.should_import_session(session) is True
    assert extractor.quality_filter_reason(session) == "too_few_user_prompts"

    monkeypatch.setenv("ANNULI_MIN_USER_PROMPTS", "1")
    assert extractor.quality_filter_reason(session) is None


def test_min_user_prompts_invalid_override_falls_back(monkeypatch):
    """A garbage override is ignored, falling back to the class/profile default."""
    monkeypatch.setenv("ANNULI_MIN_USER_PROMPTS", "not-a-number")
    monkeypatch.setenv("ANNULI_IMPORT_PROFILE", "relaxed")
    # Pin the relaxed default to 3 so the single-prompt session is flagged by relaxed.
    monkeypatch.setattr(BaseExtractor, "MIN_USER_PROMPTS", 3, raising=True)
    extractor = _DummyExtractor()
    assert extractor.should_import_session(_thin_session()) is True
    assert extractor.quality_filter_reason(_thin_session()) == "too_few_user_prompts"


def test_is_low_value_index_entry_flags_thin_sessions():
    assert _is_low_value_index_entry({"id": "x", "prompts": 1, "messages": 2}) is True
    assert (
        _is_low_value_index_entry(
            {
                "id": "x",
                "prompts": 2,
                "messages": 3,
                "prompt_outline": "ok",
                "search_text": "small",
            }
        )
        is True
    )
    assert (
        _is_low_value_index_entry(
            {
                "id": "x",
                "prompts": 3,
                "messages": 6,
                "prompt_outline": "real debugging session",
                "search_text": "x" * 800,
            }
        )
        is False
    )


def test_infer_title_drops_copilot_mode_preamble_titles():
    builder = IndexBuilder(Path("/tmp"))
    session = _session([], title="/home/user on-request workspace-write restricted")

    title = builder._infer_title(session, "")

    assert title.startswith("Gemini Cli 2026-03-04")


def test_infer_title_drops_login_successful_titles():
    builder = IndexBuilder(Path("/tmp"))
    session = _session([], title="Login successful")

    title = builder._infer_title(session, "")

    assert title.startswith("Gemini Cli 2026-03-04")


def test_infer_title_drops_agents_template_prompt_titles():
    builder = IndexBuilder(Path("/tmp"))
    session = _session(
        [], title="Generate a file named AGENTS.md that serves as a contributor guide"
    )

    title = builder._infer_title(session, "")

    assert title.startswith("Gemini Cli 2026-03-04")


def test_is_low_quality_title_catches_wrapped_caveat():
    """#68 — the <local-command-caveat> wrapper must not slip past the filter."""
    from annuli.exporters.index import is_low_quality_title

    assert is_low_quality_title(
        "<local-command-caveat>Caveat: The messages below were generated by the user"
    )
    assert is_low_quality_title("Caveat: The messages below were generated")
    assert is_low_quality_title("<local-command-stdout></local-command-stdout>")
    # Real titles survive.
    assert not is_low_quality_title("Refactor auth middleware")
    assert not is_low_quality_title("live title for a cursor session")


def _four_capture_fixtures():
    """Return fixtures for one-message, one-prompt, subagent, and metadata-only sessions."""
    now = datetime(2026, 3, 4, 12, 0, 0)
    one_message = UnifiedSession(
        tool=Tool.CODEX,
        session_id="ses_one_message",
        created_at=now,
        last_updated=now,
        messages=[UnifiedMessage(role=Role.ASSISTANT, content="Done.", timestamp=now)],
        origin="interactive",
    )
    one_prompt = UnifiedSession(
        tool=Tool.CODEX,
        session_id="ses_one_prompt",
        created_at=now,
        last_updated=now,
        messages=[
            UnifiedMessage(role=Role.USER, content="fix typo", timestamp=now),
            UnifiedMessage(role=Role.ASSISTANT, content="Fixed.", timestamp=now),
        ],
        origin="interactive",
    )
    subagent = UnifiedSession(
        tool=Tool.CODEX,
        session_id="ses_subagent",
        created_at=now,
        last_updated=now,
        messages=[UnifiedMessage(role=Role.USER, content="run check", timestamp=now)],
        origin="subagent",
    )
    metadata_only = UnifiedSession(
        tool=Tool.CODEX,
        session_id="ses_metadata_only",
        created_at=now,
        last_updated=now,
        messages=[],
        origin="interactive",
        title="Metadata only session",
    )
    return [one_message, one_prompt, subagent, metadata_only]


def test_capture_retains_all_four_session_fixtures(monkeypatch):
    """Capture retains one-message, one-prompt, subagent, and metadata-only sessions (#153)."""
    monkeypatch.setenv("ANNULI_IMPORT_PROFILE", "strict")
    monkeypatch.setenv("ANNULI_MIN_USER_PROMPTS", "5")
    extractor = _DummyExtractor()

    for fixture in _four_capture_fixtures():
        assert extractor.should_import_session(fixture) is True


def test_post_capture_quality_profiles_are_reversible(monkeypatch):
    """Named profiles (all/relaxed/strict) filter post-capture without losing archive data."""
    from annuli.services.quality import filter_sessions_by_quality

    monkeypatch.delenv("ANNULI_MIN_USER_PROMPTS", raising=False)
    fixtures = _four_capture_fixtures()

    kept_all, counts_all = filter_sessions_by_quality(fixtures, profile="all")
    assert [s.session_id for s in kept_all] == [
        "ses_one_message",
        "ses_one_prompt",
        "ses_subagent",
        "ses_metadata_only",
    ]
    assert counts_all == {}

    kept_relaxed, counts_relaxed = filter_sessions_by_quality(
        fixtures, profile="relaxed", base_min_prompts=3
    )
    assert [s.session_id for s in kept_relaxed] == ["ses_subagent"]
    assert counts_relaxed == {
        "too_few_user_prompts": 3,
    }

    kept_strict, counts_strict = filter_sessions_by_quality(fixtures, profile="strict")
    assert [s.session_id for s in kept_strict] == []
    assert counts_strict == {
        "too_few_user_prompts": 3,
        "too_little_content": 1,
    }


def test_cmd_sync_retains_all_and_reports_four_way_counts(tmp_path, monkeypatch, capsys):
    """sync retains all 4 fixtures, records filtered state, and prints 4-way counts (#153)."""
    import argparse
    import json

    import annuli_cli
    from annuli.storage.schema import open_v2_connection
    from annuli.storage.source_health import source_health_summary

    fixtures = _four_capture_fixtures()
    for idx, s in enumerate(fixtures):
        src = tmp_path / f"src_{idx}.jsonl"
        src.write_text("{}", encoding="utf-8")
        s.source_path = str(src)

    class _FixtureExtractor(BaseExtractor):
        @property
        def tool(self) -> Tool:
            return Tool.CODEX

        def is_available(self) -> bool:
            return True

        def extract_sessions(self):
            return iter(fixtures)

    monkeypatch.setenv("ANNULI_MIN_USER_PROMPTS", "3")
    monkeypatch.setattr(annuli_cli, "_get_extractors_for_tool", lambda _t: [_FixtureExtractor()])
    monkeypatch.setattr(annuli_cli, "get_all_extractors", lambda: [_FixtureExtractor()])

    out_dir = tmp_path / "archive"
    args = argparse.Namespace(
        tool="codex",
        output_dir=str(out_dir),
        project=None,
        session_id=None,
        profile="relaxed",
    )
    annuli_cli.cmd_sync(args)

    out = capsys.readouterr().out
    assert "captured=4, filtered=3, unsupported=0, failed=0" in out

    index_data = json.loads((out_dir / "index.json").read_text(encoding="utf-8"))
    archived_ids = {entry["id"] for entry in index_data["sessions"]}
    assert archived_ids == {
        "ses_one_message",
        "ses_one_prompt",
        "ses_subagent",
        "ses_metadata_only",
    }

    conn = open_v2_connection(out_dir / "index_v2.sqlite")
    try:
        summary = source_health_summary(conn)
    finally:
        conn.close()
    assert summary["states"]["filtered"]["sessions_filtered"] == 3


def test_cmd_sync_reread_failure_keeps_this_runs_sessions_in_index(tmp_path, monkeypatch, capsys):
    """A re-read that fails after capture must not drop this run's sessions from index.json (AB#461)."""
    import argparse
    import json

    import annuli_cli

    fixtures = _four_capture_fixtures()
    for idx, s in enumerate(fixtures):
        src = tmp_path / f"src_{idx}.jsonl"
        src.write_text("{}", encoding="utf-8")
        s.source_path = str(src)

    class _FlakyExtractor(BaseExtractor):
        def __init__(self):
            self.calls = 0

        @property
        def tool(self) -> Tool:
            return Tool.CODEX

        def is_available(self) -> bool:
            return True

        def extract_sessions(self):
            self.calls += 1
            if self.calls > 1:
                raise OSError("source vanished between capture and index")
            return iter(fixtures)

    extractor = _FlakyExtractor()
    monkeypatch.setenv("ANNULI_MIN_USER_PROMPTS", "3")
    monkeypatch.setattr(annuli_cli, "_get_extractors_for_tool", lambda _t: [extractor])
    monkeypatch.setattr(annuli_cli, "get_all_extractors", lambda: [extractor])

    out_dir = tmp_path / "archive"
    args = argparse.Namespace(
        tool="codex",
        output_dir=str(out_dir),
        project=None,
        session_id=None,
        profile="relaxed",
    )
    annuli_cli.cmd_sync(args)

    out = capsys.readouterr().out
    assert "failed=1" in out
    index_data = json.loads((out_dir / "index.json").read_text(encoding="utf-8"))
    assert {entry["id"] for entry in index_data["sessions"]} == {
        "ses_one_message",
        "ses_one_prompt",
        "ses_subagent",
        "ses_metadata_only",
    }
