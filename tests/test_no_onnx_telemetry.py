"""ONNX Runtime must never upload usage events on behalf of Annuli."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
VAR = "ORT_DISABLE_TELEMETRY"

# A fake onnxruntime that records the switch at the moment it is imported.
_PROBE = """
import importlib, os, sys, types
class Finder:
    def find_spec(self, name, path=None, target=None):
        if name in ("onnxruntime", "fastembed"):
            print(name, os.environ.get("ORT_DISABLE_TELEMETRY"))
        return None
sys.meta_path.insert(0, Finder())
importlib.import_module(sys.argv[1])
from annuli.storage.embeddings import embeddings_available
embeddings_available()
print("end", os.environ.get("ORT_DISABLE_TELEMETRY"))
"""


def _run(module: str, tmp_path: Path, value: str | None = None) -> list[str]:
    env = {k: v for k, v in os.environ.items() if k != VAR}
    env.update(HOME=str(tmp_path), PYTHONPATH=str(REPO))
    if value is not None:
        env[VAR] = value
    else:
        # Nothing may leave the test machine even when the switch is missing.
        env.update({k: "http://127.0.0.1:9" for k in ("https_proxy", "http_proxy")})
    proc = subprocess.run(
        [sys.executable, "-c", _PROBE, module],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.splitlines()


@pytest.mark.parametrize(
    "module",
    [
        "annuli",
        "annuli_cli",
        "annuli_session_cli",
        "annuli.cli.web",
        "annuli.cli.mcp",
        "annuli.interfaces.web",
        "annuli.services.worker",
    ],
)
def test_switch_is_set_before_onnxruntime_can_load(module, tmp_path):
    lines = _run(module, tmp_path)
    assert lines and all(line.endswith(" 1") for line in lines), lines


def test_a_value_the_user_set_is_kept(tmp_path):
    assert _run("annuli", tmp_path, value="0")[-1] == "end 0"


def test_image_sets_the_switch_in_both_stages():
    dockerfile = (REPO / "Dockerfile").read_text(encoding="utf-8")
    assert dockerfile.count(f"ENV {VAR}=1") == 2
