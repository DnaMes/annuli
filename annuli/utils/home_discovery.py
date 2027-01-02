import os
import time
from collections import deque
from functools import lru_cache
from pathlib import Path
from typing import List


def _scan_depth(default: int) -> int:
    raw = os.environ.get("ANNULI_HOME_SCAN_DEPTH", str(default)).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return default


def _scan_limit(default: int) -> int:
    raw = os.environ.get("ANNULI_HOME_SCAN_LIMIT", str(default)).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return default


def _scan_node_limit(default: int) -> int:
    raw = os.environ.get("ANNULI_HOME_SCAN_NODE_LIMIT", str(default)).strip()
    try:
        return max(100, int(raw))
    except ValueError:
        return default


def _scan_time_budget_seconds(default: float) -> float:
    raw = os.environ.get("ANNULI_HOME_SCAN_TIME_BUDGET_SECONDS", str(default)).strip()
    try:
        return max(1.0, float(raw))
    except ValueError:
        return default


_SKIP_DIRNAMES = {
    ".cache",
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "Downloads",
    "Library",
    "dist",
    "build",
    "target",
}


@lru_cache(maxsize=8)
def _home_directories(home: str, max_depth: int) -> tuple[str, ...]:
    """Directories below ``home``, breadth first. Walked once for all markers."""
    queue = deque([(home, 0)])
    found: List[str] = []
    node_limit = _scan_node_limit(25000)
    deadline = time.monotonic() + _scan_time_budget_seconds(10.0)

    while queue and len(found) < node_limit and time.monotonic() < deadline:
        current, depth = queue.popleft()
        found.append(current)
        if depth >= max_depth:
            continue
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if entry.name not in _SKIP_DIRNAMES and entry.is_dir(follow_symlinks=False):
                        queue.append((entry.path, depth + 1))
        except OSError:
            continue  # unreadable: skip instead of aborting the whole export
    return tuple(found)


@lru_cache(maxsize=64)
def _discover_cached(home: str, marker: str, max_depth: int, max_hits: int) -> tuple[str, ...]:
    home_path = Path(home).expanduser()
    marker_rel = marker.strip("/")
    if not marker_rel or not home_path.exists():
        return ()

    discovered: List[str] = []
    for directory in _home_directories(str(home_path), max_depth):
        candidate = os.path.join(directory, marker_rel)
        if os.path.exists(candidate):
            resolved = os.path.realpath(candidate)
            if resolved not in discovered:
                discovered.append(resolved)
                if len(discovered) >= max_hits:
                    break
    return tuple(discovered)


def discover_home_marker_paths(
    marker: str, default_depth: int = 4, default_limit: int = 64
) -> List[Path]:
    max_depth = _scan_depth(default_depth)
    max_hits = _scan_limit(default_limit)
    paths = _discover_cached(str(Path.home()), marker, max_depth, max_hits)
    return [Path(path) for path in paths]
