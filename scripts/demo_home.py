#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 André Semek (erdlabs) and contributors
# SPDX-License-Identifier: MIT
"""Build a throwaway HOME full of invented AI coding sessions for screenshots and demos.

Every session, project and memory here is made up, so README images never show anyone's
real history. Usage:

    python scripts/demo_home.py /tmp/annuli-demo      # sessions, export, memories
    HOME=/tmp/annuli-demo annuli-web --port 5077     # browse it

Export and memories run with HOME and the XDG roots pointed at the target and every
ANNULI_*/LORE_* variable dropped, so nothing reaches the real archive.
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

NOW = datetime.now(timezone.utc).replace(microsecond=0)

# (tool, project folder under <home>/code, days ago, [(prompt, answer), ...])
SESSIONS: list[tuple[str, str, int, list[tuple[str, str]]]] = [
    (
        "claude-code",
        "weather-dashboard",
        0,
        [
            (
                "The hourly chart flickers on every refresh. Find out why.",
                "The chart is re-created on each poll because `useForecast` returns a new "
                "array every time. Memoising it fixes the flicker:\n\n```ts\nconst hours = "
                "useMemo(() => forecast.hourly.slice(0, 24), [forecast.hourly]);\n```",
            ),
            (
                "Good. Add a test so it stays fixed.",
                "Added `chart.test.tsx`: it renders twice with the same data and asserts the "
                "canvas node is reused. 14 tests pass.",
            ),
            ("Commit it.", "Committed `fix(chart): keep the hourly chart across polls`."),
        ],
    ),
    (
        "codex",
        "invoice-parser",
        1,
        [
            (
                "Parse the VAT lines from the PDF invoices in samples/.",
                "Extracted VAT rows with `pdfplumber`; 11 of 12 samples parse. The odd one out "
                "uses a two-column layout, handled by cropping each column first.",
            ),
            (
                "Use Decimal for the amounts, not float.",
                "Switched to `Decimal` with `ROUND_HALF_EVEN`; totals now match the PDFs to the "
                "cent.",
            ),
            ("Run the suite.", "`pytest`: 38 passed in 2.1 s."),
        ],
    ),
    (
        "gemini-cli",
        "homelab-ansible",
        2,
        [
            (
                "Why does the backup role fail on the NAS host?",
                "The role assumes `rsync` 3.2, the NAS ships 3.1 without `--mkpath`. I added a "
                "pre-task that creates the target directory instead.",
            ),
            (
                "Make the retention configurable.",
                "New variable `backup_keep_days` (default 14) in `defaults/main.yml`.",
            ),
            ("Dry-run it.", "`ansible-playbook site.yml --check`: ok=42 changed=3 failed=0."),
        ],
    ),
    (
        "claude-code",
        "invoice-parser",
        4,
        [
            (
                "Add a CLI so I can run the parser on a folder.",
                "Added `invoice-parser scan <dir>` with `--json` output and a progress bar.",
            ),
            (
                "It should skip files it already parsed.",
                "It now keeps a content hash per file in `.parsed.json` and skips matches.",
            ),
            ("Document it in the README.", "README has a new Usage section with two examples."),
        ],
    ),
    (
        "codex",
        "weather-dashboard",
        6,
        [
            (
                "Move the API key out of the frontend.",
                "Added a tiny proxy route `/api/forecast` that reads the key from the server "
                "environment; the browser never sees it.",
            ),
            ("Cache responses for ten minutes.", "Responses carry `Cache-Control: max-age=600`."),
            ("Check the bundle for the key.", "`grep` over `dist/` finds no key. Done."),
        ],
    ),
    (
        "claude-code",
        "homelab-ansible",
        9,
        [
            (
                "Set up Postgres backups with pg_dump every night.",
                "New role `pg_backup`: a systemd timer at 02:30 runs `pg_dump -Fc`, keeps 14 "
                "days, and writes a status file the monitoring reads.",
            ),
            (
                "Test a restore.",
                "Restored last night's dump into a scratch database; row counts match.",
            ),
            ("Write down how to restore.", "Added `docs/restore.md` with the three commands."),
        ],
    ),
    (
        "gemini-cli",
        "weather-dashboard",
        12,
        [
            (
                "Make the layout work on a phone.",
                "The sidebar collapses into a bottom bar under 640 px; the chart keeps its "
                "aspect ratio.",
            ),
            (
                "Dark mode too.",
                "Colours come from CSS variables; `prefers-color-scheme` swaps them.",
            ),
            ("Screenshot both.", "Saved `docs/mobile-light.png` and `docs/mobile-dark.png`."),
        ],
    ),
]

MEMORIES = [
    (
        "decision",
        "Amounts are Decimal, never float",
        "invoice-parser keeps money in Decimal with ROUND_HALF_EVEN; float drifted by a cent.",
        "invoice-parser",
    ),
    (
        "lesson",
        "NAS rsync has no --mkpath",
        "The NAS ships rsync 3.1; create target directories in a pre-task instead.",
        "homelab-ansible",
    ),
    (
        "fact",
        "Forecast API key lives server-side",
        "weather-dashboard proxies /api/forecast; the key is only in the server environment.",
        "weather-dashboard",
    ),
]


def _ts(days_ago: int, minute: int) -> str:
    return (NOW - timedelta(days=days_ago, hours=2) + timedelta(minutes=minute)).isoformat()


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")


def _claude(home: Path, sid: str, project: str, days: int, turns: list[tuple[str, str]]) -> None:
    records: list[dict[str, Any]] = []
    for i, (prompt, answer) in enumerate(turns):
        base = {"sessionId": sid, "cwd": project, "version": "2.1.0", "gitBranch": "main"}
        records.append(
            {
                "type": "user",
                "uuid": f"{sid}-u{i}",
                "timestamp": _ts(days, i * 6),
                "message": {"role": "user", "content": prompt},
                **base,
            }
        )
        records.append(
            {
                "type": "assistant",
                "uuid": f"{sid}-a{i}",
                "timestamp": _ts(days, i * 6 + 3),
                "message": {"role": "assistant", "content": [{"type": "text", "text": answer}]},
                **base,
            }
        )
    slug = project.replace("/", "-")
    _write_jsonl(home / ".claude" / "projects" / slug / f"{sid}.jsonl", records)


def _codex(home: Path, sid: str, project: str, days: int, turns: list[tuple[str, str]]) -> None:
    records: list[dict[str, Any]] = [
        {
            "type": "session_meta",
            "timestamp": _ts(days, 0),
            "payload": {"id": sid, "cli_version": "0.80.0", "cwd": project},
        }
    ]
    for i, (prompt, answer) in enumerate(turns):
        for role, text, kind, minute in (
            ("user", prompt, "input_text", i * 6),
            ("assistant", answer, "output_text", i * 6 + 3),
        ):
            payload = {"type": "message", "role": role, "content": [{"type": kind, "text": text}]}
            records.append(
                {"type": "response_item", "timestamp": _ts(days, minute), "payload": payload}
            )
    day = (NOW - timedelta(days=days)).strftime("%Y/%m/%d")
    _write_jsonl(home / ".codex" / "sessions" / day / f"rollout-{sid}.jsonl", records)


def _gemini(home: Path, sid: str, project: str, days: int, turns: list[tuple[str, str]]) -> None:
    messages: list[dict[str, Any]] = []
    for i, (prompt, answer) in enumerate(turns):
        messages.append({"type": "user", "content": prompt, "timestamp": _ts(days, i * 6)})
        messages.append({"type": "gemini", "content": answer, "timestamp": _ts(days, i * 6 + 3)})
    data = {
        "sessionId": sid,
        "projectHash": hashlib.sha256(project.encode()).hexdigest(),
        "startTime": _ts(days, 0),
        "lastUpdated": _ts(days, len(turns) * 6),
        "messages": messages,
    }
    chats = home / ".gemini" / "tmp" / data["projectHash"] / "chats"
    chats.mkdir(parents=True, exist_ok=True)
    (chats / f"session-{sid}.json").write_text(json.dumps(data), encoding="utf-8")
    (chats.parent / ".project_root").write_text(project, encoding="utf-8")


WRITERS = {"claude-code": _claude, "codex": _codex, "gemini-cli": _gemini}


def build(home: Path) -> None:
    """Write every demo session under ``home``; memories are printed as commands."""
    for n, (tool, name, days, turns) in enumerate(SESSIONS):
        # Real folders: the Claude Code extractor decodes its path slugs against the disk.
        project = home / "code" / name
        project.mkdir(parents=True, exist_ok=True)
        WRITERS[tool](home, f"demo-{n:02d}-{name}", str(project), days, turns)


def isolated_env(home: Path) -> dict[str, str]:
    """Environment whose user-level roots all point into ``home``."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANNULI_", "LORE_"))}
    env.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_DATA_HOME=str(home / ".local" / "share"),
        XDG_CACHE_HOME=str(home / ".cache"),
        XDG_STATE_HOME=str(home / ".local" / "state"),
    )
    return env


def populate(home: Path) -> None:
    """Write the sessions, export them and add the memories, all inside ``home``."""
    build(home)
    cli = [sys.executable, str(Path(__file__).resolve().parents[1] / "annuli_cli.py")]
    env = isolated_env(home)
    subprocess.run([*cli, "export", "--all"], env=env, check=True, stdout=subprocess.DEVNULL)
    for kind, title, body, project in MEMORIES:
        args = ["memory", "add", "--kind", kind, "--title", title, "--body", body]
        args += ["--project", str(home / "code" / project), "--author", "demo"]
        subprocess.run([*cli, *args], env=env, check=True, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    target = Path(sys.argv[1]).expanduser().resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        sys.exit(f"Refusing to write into {target}: not an empty directory")
    populate(target)
    env = " ".join(
        f"{k}={shlex.quote(v)}"
        for k, v in isolated_env(target).items()
        if k in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME")
    )
    print(
        f"Demo archive ready. Browse it with:\n  env -u ANNULI_HOME -u LORE_HOME {env} annuli-web --port 5077"
    )
