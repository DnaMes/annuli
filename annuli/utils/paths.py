import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Optional

_HOME_NAME = ".annuli"
# Pre-rebrand data dir. Kept as a fallback for good: stores hold absolute ``/.lore/`` paths.
LEGACY_HOME_NAME = ".lore"
_STORE_MARKERS = ("index_v2.sqlite", "index.json")


def _has_store(path: Path) -> bool:
    return any((path / marker).exists() for marker in _STORE_MARKERS)


def annuli_home() -> Path:
    """Return the data directory: ``~/.annuli``, or the legacy ``~/.annuli`` store.

    A bare ``~/.annuli`` (no store file) does not hide an existing legacy store.
    """
    home = Path.home() / _HOME_NAME
    legacy = Path.home() / LEGACY_HOME_NAME
    if not _has_store(home) and _has_store(legacy):
        return legacy
    return home


def secure_dir(path: Path) -> Path:
    """Create ``path`` (and parents) and restrict it to the owner (0700).

    The output directory holds full session transcripts and the v2 SQLite
    store — sensitive on a multi-user host. Best-effort: a chmod failure
    (e.g. on a filesystem without POSIX modes) is ignored (#41).
    """
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(0o700)
    except OSError:
        pass
    return path


def restrict_file(path: Path) -> None:
    """Restrict a file to owner read/write (0600). Best-effort (#41).

    Used for data files that contain session content — index.json, the
    deleted-sessions list, the v2 SQLite database.
    """
    try:
        if path.exists():
            os.chmod(path, 0o600)
    except OSError:
        pass


def atomic_write_text(path: Path, content: str) -> None:
    """Replace ``path`` with ``content`` so that no reader sees a partial file.

    The temp name is unique per call: with a shared name, two writers of the same
    file move each other's temp file away and one fails (#223).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


# Export files are named "<date>_<title>_<id>.md" inside "projects/", so none of
# these prefixes can belong to an export. Store and control files never can.
_PROTECTED_NAME_PREFIXES = (
    "index",
    "ignored",
    "deleted_sessions",
    "title_cache",
    "memory",
    "memories",
    "opencode_state",
    "rules",
)

# Export-file heuristic, mirroring MarkdownExporter._candidate_path
# (annuli/exporters/markdown.py): the exporter writes
# <root>/projects/<project dir>/<tool dir>/<YYYY-MM-DD>_<title>_<id>.md.
# Both the basename pattern and the directory layout are checked, so a stray
# .md anywhere else in the archive (e.g. backups/notes.md) is never served or deleted.
_EXPORT_FILENAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_.+_.+\.md$")
_EXPORT_LAYOUT_DIR = "projects"
_EXPORT_LAYOUT_DEPTH = 4  # projects/<project dir>/<tool dir>/<filename>


def confined_export_path(export_path: str | Path, export_root: Path) -> Path | None:
    """Return the resolved export file behind ``export_path``, or ``None`` to refuse.

    The one check before a stored path is served, read or deleted. An export is a regular ``.md`` file under ``export_root`` whose basename
    matches the exporter's naming scheme and whose path follows the exporter's
    ``projects/<project>/<tool>/`` layout (``export_path`` always comes from an
    index entry, which is the source of the path). Anything else — including
    store and control file names — is refused. A symlink at the entry is
    refused outright; parent directories are resolved, so a link chain that
    leaves the root is refused as well.
    """
    root = export_root.expanduser().resolve()
    raw = Path(export_path).expanduser()
    try:
        if raw.is_symlink():
            return None
        resolved = raw.resolve()
    except (OSError, RuntimeError):
        return None
    if not resolved.is_relative_to(root) or resolved.parent == root:
        return None
    if resolved.suffix != ".md" or resolved.name.endswith(("-wal", "-shm")):
        return None
    if not _EXPORT_FILENAME_RE.match(resolved.name):
        return None
    if resolved.name.startswith(_PROTECTED_NAME_PREFIXES):
        return None
    relative = resolved.relative_to(root)
    if len(relative.parts) != _EXPORT_LAYOUT_DEPTH or relative.parts[0] != _EXPORT_LAYOUT_DIR:
        return None
    if not resolved.is_file() or resolved.is_symlink():
        return None
    return resolved


def locate_export(export_path: str | Path | None, export_root: Path) -> Path | None:
    """:func:`confined_export_path`, also for a path written under another mount or home.

    A host sync records host paths (/home/<user>/.lore/...); a container mounts the same tree
    elsewhere. The part after the last data-dir name is re-anchored under ``export_root``.
    """
    if not export_path:
        return None
    found = confined_export_path(export_path, export_root)
    if found:
        return found
    parts = Path(export_path).parts
    for anchor in (export_root.name, LEGACY_HOME_NAME):
        if anchor in parts:
            rest = parts[len(parts) - parts[::-1].index(anchor) :]
            if rest:
                return confined_export_path(export_root.joinpath(*rest), export_root)
    return None


def get_current_project(cwd: Optional[Path] = None) -> str:
    """Detect current project directory."""
    if cwd is None:
        cwd = Path.cwd()

    # Try to find git root
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
            cwd=cwd,
            timeout=5,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass

    return str(cwd)


def sanitize_filename(name: str) -> str:
    """Sanitize string for use as filename."""
    # Remove or replace invalid characters
    name = re.sub(r'[<>:"/\\|?*]', "", name)
    name = re.sub(r"\s+", "-", name)
    name = name[:50]  # Limit length
    return name or "untitled"


def project_to_dirname(project_path: Optional[str]) -> str:
    """Convert project path to directory name."""
    if not project_path:
        return "_unknown"
    # /home/user/projects/foo -> home-user-projects-foo
    clean = project_path.strip("/").replace("/", "-")
    return clean or "_unknown"


def make_thread_id(
    project_path: Optional[str] = None, project_hash: Optional[str] = None
) -> Optional[str]:
    """Create a stable thread id for cross-tool continuity."""
    if project_path:
        digest = hashlib.sha256(project_path.encode()).hexdigest()
        return f"project:{digest}"
    if project_hash:
        return f"project:{project_hash}"
    return None


def safe_copy_db(source_path: Path) -> Path:
    """Copy database to temp dir to avoid locking/permission issues."""
    try:
        if not source_path.exists():
            return source_path

        temp_dir = Path(tempfile.gettempdir())
        suffix = f"_{uuid.uuid4().hex}"
        dest_path = temp_dir / f"copy_{source_path.stem}{suffix}{source_path.suffix}"

        # Copy file
        shutil.copy2(source_path, dest_path)

        # Try to copy WAL/SHM files if they exist
        # Note: source_path is like 'state.vscdb', wal is 'state.vscdb-wal'
        # The logic source_path.with_suffix(...) replaces suffix, we want to append

        wal_source = Path(str(source_path) + "-wal")
        shm_source = Path(str(source_path) + "-shm")

        if wal_source.exists():
            shutil.copy2(wal_source, str(dest_path) + "-wal")
        if shm_source.exists():
            shutil.copy2(shm_source, str(dest_path) + "-shm")

        return dest_path
    except Exception as e:
        print(f"Warning: Failed to copy DB {source_path}: {e}", file=sys.stderr)
        return source_path
