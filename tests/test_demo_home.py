# SPDX-FileCopyrightText: 2026 André Semek (erdlabs) and contributors
# SPDX-License-Identifier: MIT
"""The demo HOME behind the README screenshots must stay readable by the real extractors."""

import importlib.util
import os
from collections import Counter
from pathlib import Path

from annuli.extractors.claude import ClaudeCodeExtractor
from annuli.extractors.codex import CodexExtractor
from annuli.extractors.gemini import GeminiCLIExtractor

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "demo_home.py"


def _load_demo():
    spec = importlib.util.spec_from_file_location("demo_home", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_sessions_are_found_with_their_projects(tmp_path, monkeypatch):
    demo = _load_demo()
    for key in [k for k in os.environ if k.startswith(("ANNULI_", "LORE_"))]:
        monkeypatch.delenv(key)
    for key, value in demo.isolated_env(tmp_path).items():
        monkeypatch.setenv(key, value)
    demo.build(tmp_path)

    found = [
        s
        for extractor in (ClaudeCodeExtractor(), CodexExtractor(), GeminiCLIExtractor())
        for s in extractor.extract_sessions()
    ]
    assert Counter(s.tool.value for s in found) == Counter(tool for tool, *_ in demo.SESSIONS)
    projects = {Path(s.project_path).name for s in found if s.project_path}
    assert projects == {name for _, name, *_ in demo.SESSIONS}
