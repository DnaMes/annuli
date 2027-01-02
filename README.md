# Annuli

<p align="center"><img src="docs/images/annuli-icon.png" alt="Annuli app icon" width="128"></p>

<!-- mcp-name: io.github.DnaMes/annuli -->

[![CI](https://github.com/DnaMes/annuli/actions/workflows/ci.yml/badge.svg)](https://github.com/DnaMes/annuli/actions/workflows/ci.yml)
[![Install matrix](https://github.com/DnaMes/annuli/actions/workflows/install-matrix.yml/badge.svg)](https://github.com/DnaMes/annuli/actions/workflows/install-matrix.yml)
[![PyPI](https://img.shields.io/pypi/v/annuli)](https://pypi.org/project/annuli/)
[![Release](https://img.shields.io/github/v/release/DnaMes/annuli)](https://github.com/DnaMes/annuli/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)

**Every AI coding session you ever had, in one local archive you can search.**

You fixed that bug three weeks ago. Was it in Claude Code, Codex or Cursor, and in which
project? Annuli reads the session histories your AI coding tools already write to disk,
puts them into one SQLite archive under `~/.annuli`, and lets you find any prompt, answer
or code block again: in a web UI, on the command line, or from inside an agent over MCP.

![Annuli dashboard: recent sessions from Claude Code, Codex and Gemini CLI across three projects](docs/images/dashboard-dark.png)

- **21 tools, one archive.** Claude Code, Codex, Gemini CLI, Cursor, GitHub Copilot (VS Code,
  Visual Studio, CLI), OpenCode, Antigravity, Aider, Pi, Cline, Roo Code, Kilo Code, Goose,
  Crush, Qwen Code, Zed, Factory Droid, Command Code and Hermes. Sessions stay in the archive
  when the tool deletes or rotates its own files.
- **Search that finds the right message.** Full-text search over every message, keyword
  first, with optional semantic search. A hit opens the session at that exact message.
- **Pick up where you left off.** Resume a session in its own tool, or hand it to another
  one: `annuli-session switch` carries the context from Claude Code to Codex or Gemini CLI.
- **Memory your agents share.** Facts, decisions and lessons that any tool can write and
  recall later, with the session they came from.
- **Yours, on your machine.** Annuli only reads the tools' directories and never writes into
  them. Archive, search, web UI and memory run locally; Annuli itself sends nothing anywhere
  unless you run one of its AI commands with a cloud provider and confirm it. An agent that
  searches the archive over MCP passes what it reads to its own model provider, like any
  other file it opens (see [Privacy](#privacy)).

| Search across every tool | Read a session |
| --- | --- |
| ![Search overlay with keyword hits from Gemini CLI and Claude Code](docs/images/search-dark.png) | ![A Claude Code session with prompts, answers and a code block](docs/images/session-dark.png) |
| **Shared memory** | **Light theme** |
| ![Memory page with a fact, a lesson and a decision](docs/images/memory-light.png) | ![Dashboard in the light theme](docs/images/dashboard-light.png) |

The screenshots show invented demo data from [`scripts/demo_home.py`](scripts/demo_home.py).

## Quickstart

Prerequisites: Python 3.11 or newer, Git and [`pipx`](https://pipx.pypa.io/)
(run `pipx ensurepath` once and restart the shell if needed).

```bash
pipx install annuli
annuli check            # which AI tools were found on this machine
annuli export --all     # copy their sessions into the archive
annuli search "docker"  # search from the terminal
annuli-web              # browse at http://127.0.0.1:5000
```

Add `annuli export --all` to a timer or cron job to keep the archive current, or run the
[worker](#worker). To let Claude Code, Codex or Cursor search your history themselves,
register the [MCP server](#mcp-server): `annuli-mcp`.

Annuli is on [PyPI](https://pypi.org/project/annuli/); `pipx install git+https://github.com/DnaMes/annuli`
installs the latest `main` instead. Other options (uv tool, virtual environment, editable clone, Docker) are in [docs/INSTALL.md](docs/INSTALL.md);
if `annuli check` lists no tools, see [Troubleshooting](#troubleshooting).

*annuli* (AN-yoo-lye, like *radii*) is Latin for tree rings: a record of every year kept
inside a living tree. Annuli was called **Lore** until version 2.4; the `lore` commands,
`LORE_*` variables and `~/.lore` still work.

## Status

Releases are listed on the [releases page](https://github.com/DnaMes/annuli/releases) and
described in [CHANGELOG.md](CHANGELOG.md); `pyproject.toml` declares
`Development Status :: 4 - Beta`.

Stable, used daily by the maintainer: install, `annuli export`, `list`, `search`, `stats`,
`check`, and the local web UI.

Experimental: semantic search (the `semantic` extra), the shared memory and MCP write
tools, and the AI analysis commands (`analyze`, `knowledge`, `improve`, `summarize`,
`format`).

The Docker setup (`docker compose up -d`) was built, started, written to, restarted and read
back on one Linux host; on a network the image serves nothing until you set `ANNULI_WEB_TOKEN`. The log is in
[docs/DOCKER.md](docs/DOCKER.md).

## Supported platforms

CI (the workflow
[.github/workflows/install-matrix.yml](.github/workflows/install-matrix.yml), run on
every push to `main` and every pull request) builds the wheel and runs
`scripts/smoke_install.py` on ubuntu-latest, macos-latest and windows-latest with
Python 3.11, 3.13 and 3.14, plus one job with the `semantic` extra on ubuntu/Python
3.12 and a `pipx install` from Git on ubuntu; `ci.yml` runs the test suite on ubuntu
with Python 3.11, 3.12 and 3.13.

| Platform | What CI verifies | Notes |
| --- | --- | --- |
| Linux (glibc, musl, x86-64; arm64 emulated) | Wheel smoke test on Python 3.11, 3.13, 3.14; `semantic` extra on Python 3.12; `pipx install` from Git | The local Docker matrix `scripts/install-matrix.sh` also covers Python 3.11-3.14 slim images, 3.12 with `semantic`, Alpine/musl, Debian 12, Ubuntu 24.04 and Fedora via distro `pipx`; 10 of 10 targets passed on 2026-10-26 |
| macOS | Wheel smoke test on Python 3.11, 3.13, 3.14 | The smoke test works with synthetic sessions under a temporary HOME |
| Windows | Wheel smoke test on Python 3.11, 3.13, 3.14 | The smoke test works with synthetic sessions under a temporary HOME |

Not verified: real tool histories on macOS or Windows (the smoke test uses synthetic
Claude Code and Codex sessions, so the extractors' default locations for each tool on
macOS and Windows are not exercised), and the `semantic` extra, Python 3.12 and `pipx`
on macOS and Windows, `annuli run` with a pseudo-terminal on Windows (it falls back to
running without one), and the Docker image on anything but Linux hosts.

Details: [docs/INSTALL.md](docs/INSTALL.md) (Platforms and verification).

## Supported tools

| Tool | Reads from | Notes | Evidence |
| --- | --- | --- | --- |
| `claude-code` | `~/.claude/projects/*/*.jsonl`, `subagents/*.jsonl` | JSONL transcripts, subagent runs included | real sessions |
| `gemini-cli` | `~/.gemini/tmp/*/chats/` | JSONL and JSON session files | invented fixture |
| `codex` | `~/.codex/sessions/`, `~/.codex/archived_sessions/`, scratch copy of `state_5.sqlite` | Archived rollouts may be zstd-compressed | real sessions |
| `cursor` | Scratch copy of `~/.config/Cursor/User/globalStorage/state.vscdb`; `~/.cursor/projects/*/agent-transcripts/` | Reads its own store, plus agent transcripts | real sessions |
| `vscode-copilot` | `~/.config/Code/User/workspaceStorage/*/chatSessions/` | JSON and JSONL chat session files | invented fixture |
| `visual-studio-copilot` | `<project>/.vs/<solution>/copilot-chat/*/sessions/*` | Visual Studio 2022 MessagePack version 1 histories, including mounted Windows profiles | invented fixture |
| `copilot-cli` | `~/.copilot/session-state/` | CLI session state files | invented fixture |
| `opencode` | `~/.local/share/opencode/`, `~/.opencode/` | JSON storage and `opencode.db`, opened read-only | real sessions |
| `antigravity` | `~/.gemini/antigravity*/brain/*/.../transcript_full.jsonl`, scratch copy of `conversation_summaries.db` | Reads its own store; layout differs between releases | real sessions |
| `aider` | `~/.aider.chat.history.md` per project | Markdown chat logs | invented fixture |
| `pi` | `~/.pi/agent/sessions/`, `~/.omp/`, `~/.prime/` | Version 3 tree transcripts | real sessions |
| `command-code` | `~/.commandcode/projects/<slug>/` | JSONL transcripts, metadata and checkpoints | real sessions |
| `hermes` | Scratch copies of `~/.hermes/state.db` and `~/.hermes/profiles/*/state.db` | Reads its own store | real sessions open; rendering checked with an invented fixture |
| `cline` | VS Code `globalStorage/saoudrizwan.claude-dev/tasks/`, `~/.cline/data/sessions/` | JSON task history | invented fixture |
| `roo-code` | VS Code `globalStorage/rooveterinaryinc.roo-cline/tasks/` | JSON task history | invented fixture |
| `kilo-code` | VS Code `globalStorage/kilocode.kilo-code/tasks/` | JSON task history | invented fixture |
| `goose` | Scratch copy of `~/.local/share/goose/sessions/sessions.db` and alternate roots | Reads its own store | invented fixture |
| `crush` | `~/.local/share/crush/projects.json` pointing at `<project>/.crush/crush.db`, scratch copy | One database per project | invented fixture |
| `qwen` | `~/.qwen/projects/<slug>/chats/*.jsonl`, `~/.qwen/tmp/` | JSONL chat files | invented fixture |
| `zed` | Scratch copy of `~/.local/share/zed/threads/threads.db` | Reads its own store; zstd needs `zstandard` | invented fixture |
| `factory-droid` | `~/.factory/sessions/<project-slug>/<session-uuid>.jsonl` | JSONL session files | invented fixture |

"Evidence" says what the session page was checked with; verdicts and known flaws per tool are in
[docs/TOOL-COVERAGE.md](docs/TOOL-COVERAGE.md).

A tool is listed as `Not found` by `annuli check` when its data directory is absent.
Annuli reads what the tools already store on disk; it never writes into them.

## Commands at a glance

| Command | What it does |
| --- | --- |
| `annuli list` | List the sessions found in the tool directories, filtered by tool, project or date |
| `annuli export` | Export sessions to Markdown and rebuild the index |
| `annuli library` | Build a browsable, Obsidian-compatible Markdown library from the archive |
| `annuli search` | Full-text search across archived sessions |
| `annuli stats` | Print counts and breakdowns from the existing index |
| `annuli digest` | Print an activity digest for a recent window, 7 days by default |
| `annuli memory` | Manage shared memory: add, list, search, context, import, dedupe, rate |
| `annuli sync` | Sync the sessions of a single tool |
| `annuli watch` | Poll for new sessions and export them as they appear |
| `annuli check` | Report which tool extractors are available; `--deep` dry-runs them |
| `annuli run` | Run a tool and sync its sessions after it exits |
| `annuli reindex` | Update the index from the sources on disk (`--full` parses everything again) |
| `annuli-session` | Session manager: list, switch between tools, continue |
| `annuli-web` | Serve the web UI on 127.0.0.1:5000 |
| `annuli-mcp` | Stdio MCP server, JSON-RPC on stdin and stdout |

Full reference, flags and examples: [docs/CLI.md](docs/CLI.md).

## Web UI

Start it with `annuli-web`; it serves `http://127.0.0.1:5000` by default.

The dashboard at `/` is the library home: it shows what to continue, the projects
with their newest sessions, and the recent days. Every project on the dashboard
links into the projects overview at `/projects?project=<path>`, which lists every
session of that workspace. A session view renders the transcript as turn cards:
one card per agent turn, with its steps and tool calls inside. The Markdown
export (`annuli library`) uses the same turn layout, so an exported session
follows the same turn structure as the session view.

On the default loopback bind the UI asks for no login. On any other address it serves only
with an access token (`ANNULI_WEB_TOKEN`), and you should put a reverse proxy with TLS in
front ([docs/WEB-UI.md](docs/WEB-UI.md#access-token)). The Docker stack publishes the
same UI on `${ANNULI_BIND:-127.0.0.1}:${ANNULI_PORT:-5000}`.

The `Host` header is checked on every request: it must name `localhost`,
`127.0.0.1` or `[::1]`, the bind host, a host from `ANNULI_PUBLIC_ORIGINS`, or one
listed in `ANNULI_ALLOWED_HOSTS` (comma-separated). Other hosts get a 400. Mutating
requests that carry an `Origin` header must match the request's own origin or a
configured public origin, otherwise they get a 403.

Routes, flags and deployment: [docs/WEB-UI.md](docs/WEB-UI.md). Security policy:
[SECURITY.md](SECURITY.md).

## MCP server

`annuli-mcp` speaks MCP over stdio and exposes 13 tools: the read tools plus
`memory_write`, `memory_recall`, `memory_feedback`, and `summarize_session`, which
stays disabled until `ANNULI_MCP_ALLOW_SUMMARIZE=1` is set.

Registration examples for Claude Code, Codex and Cursor, plus the full tool table,
are in [docs/MCP.md](docs/MCP.md).

Annuli is listed in the [official MCP registry](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.DnaMes/annuli)
as `io.github.DnaMes/annuli` (`uvx annuli mcp`), on
[Glama](https://glama.ai/mcp/servers/DnaMes/annuli), where you can browse its tools, check its
quality score and try it in the [MCP Inspector](https://glama.ai/mcp/inspector), and on
[mcpservers.org](https://mcpservers.org/servers/dnames/annuli).

[![annuli MCP server on Glama](https://glama.ai/mcp/servers/DnaMes/annuli/badge)](https://glama.ai/mcp/servers/DnaMes/annuli)

## Shared memory

`annuli memory add`, `search`, `context`, `import-claude` and `dedupe` drive the
store from the shell; `list`, `show` and `rate` complete the command set.

Agents read a budgeted block with
`annuli memory context --project /path/to/repo --budget 2000`.

Kinds, statuses, ranking and the import rules: [docs/MEMORY.md](docs/MEMORY.md).

Agents that should follow the rules on their own load
[`skills/annuli-memory/SKILL.md`](skills/annuli-memory/SKILL.md), which is the same
material as a skill package; [docs/MEMORY.md](docs/MEMORY.md#install-it-into-a-tool)
shows the copy step for Claude Code, Codex and Cursor.

## Privacy

Everything stays on this machine by default: archive, search, web UI, memory and
export.

A provider receives text only when you run an AI command with one. Every command that
can send session text to a non-local provider requires the opt-in, `--allow-cloud` or
`ANNULI_ALLOW_CLOUD=1`: `analyze`, `knowledge`, `format`, `summarize`, `improve`, and
`generate-titles` with `--provider gemini-cli`, plus the session handoff
(`annuli-session switch` / `annuli-session continue` and the MCP `switch_to_tool`) when
the target tool is `gemini` or `codex`. Without it they exit with code 2 and send
nothing. The handoff redacts the context before it is written or passed and keeps it
in a mode-0600 file under `~/.annuli/handoff/`, removed again once the launched tool
exits; `claude --continue` and the manual tools (`cursor`, `vscode`: a file for you
to paste) send nothing. The opt-in is enforced in the library as well as the
CLI (`get_provider()` in `annuli/llm/factory.py` and friends raise
`CloudOptInRequired`), and `ollama` counts as local only on a loopback host. `annuli knowledge` has no default provider: it exits with
code 2 until you pass `--provider`. `analyze` and `format` default to `gemini`, a cloud
provider; to stay local, pass `--no-llm` (`analyze` only) or `--provider ollama`.
`improve` sends text only when `--provider` or `ANNULI_LLM_PROVIDER` is set, and
`--dry-run` sends nothing. `generate-titles` uses the local provider by default and needs
no opt-in; the transcript excerpt a title is built from is redacted before it is sent to
any provider. The full per-command provider table is in
[docs/PRIVACY.md](docs/PRIVACY.md).

## Configuration

All settings are `ANNULI_*` environment variables, listed in
[docs/CONFIGURATION.md](docs/CONFIGURATION.md). The data directory is `~/.annuli`
and can be changed with `--output-dir`; the tool source directories are read-only.
The cloud opt-in can also be set with `ANNULI_ALLOW_CLOUD=1` (see docs/CONFIGURATION.md).

## Worker

The background worker runs after each v2 store sync stamp (`store_meta.generated_at`
changes). It writes state under `<output-dir>/worker/` (`state.json` and a
`heartbeat` file).

On each pass it runs three jobs in order:

1. **library** — export the Markdown library (`annuli library`, run as a child
   process; skipped when the command is not available).
2. **embed_messages** — backfill message embeddings when the semantic extra is
   installed, in a budgeted child process (`annuli embed-messages --budget N`).
3. **summaries** — generate session summaries for idle candidates (local provider
   only (ollama by default for the worker); non-local providers are skipped
   without cloud opt-in).

Environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `ANNULI_WORKER_INTERVAL` | `300` | Seconds between loop iterations. |
| `ANNULI_WORKER_SUMMARY_DAILY_CAP` | `20` | Max summaries written per UTC day. |
| `ANNULI_WORKER_EMBED_BUDGET` | `120` | Seconds of message embedding per pass (child process); a pass that embedded something runs again on the next pass until the backlog is drained. |
| `ANNULI_SUMMARY_PROVIDER` | ollama (worker; unset means ollama) | Default ollama for the worker (unset means ollama); the web UI needs it set to `ollama`. |

```bash
annuli worker                    # loop until Ctrl+C or SIGTERM
annuli worker run-once           # one pass, then exit
annuli worker status             # human-readable job state
annuli worker status --json      # machine-readable state
annuli worker status --check     # exit 1 when heartbeat is older than 3× the interval
```

Running `annuli worker` without a subcommand starts the loop; `run-once` runs a
single pass and exits. All of them accept `--output-dir` to work on a data
directory other than the default `~/.annuli`.

`annuli worker` installs SIGINT/SIGTERM handlers that set an internal stop event. The
loop waits on that event between passes (`event.wait(interval)`), so stop is picked up
promptly after the current job or wait finishes; handlers are restored on exit.
Failed jobs do not advance `last_stamp`; they are retried later with per-job backoff
(`max(ANNULI_WORKER_INTERVAL, 15 minutes)`), tracked in `state.json`.

With Docker, `docker-compose.yml` also starts `annuli-worker` (`annuli worker`) sharing
the same data volume as `annuli-app`.

## Docker

`docker-compose.yml` is self-contained: `docker compose up -d` builds the local
`Dockerfile` and starts `annuli-app` (web UI) and `annuli-worker` (background jobs).

- **Build:** the image build downloads the semantic embedding model from Hugging Face
  unless you pass `--build-arg PREFETCH_EMBEDDING_MODEL=off`.
- **Port:** published on `${ANNULI_BIND:-127.0.0.1}:${ANNULI_PORT:-5000}`. Loopback only by
  default. Set `ANNULI_PORT=5001` if port 5000 is taken (macOS AirPlay often uses it).
- **Data:** the named volume `annuli-data` is mounted at `/home/ai/.annuli`. It is owned by
  the image user (uid 10001), so no `chown` is needed. `ANNULI_DATA_DIR=/host/path` switches
  to a bind mount; that path must be writable by uid 10001.
- **Tool history** is not mounted by default. For the sources overlay, run
  `export ANNULI_UID=$(id -u) ANNULI_GID=$(id -g)` and add `-f docker-compose.sources.yml`. That
  overlay bind-mounts `${ANNULI_DATA_DIR:-./annuli-data}` writable by your uid and mounts your
  AI tool directories read-only.
- **Reverse proxy:** the only Traefik config is `docker-compose.traefik.example.yml`. It
  needs `docker network create traefik_local`, your hostname in the router rule and
  `ANNULI_PUBLIC_ORIGINS` (both set in that file), and `ANNULI_WEB_TOKEN`, or
  `ANNULI_WEB_INSECURE=1` when a middleware of yours already authenticates. The base file still publishes the port on loopback, which skips the proxy.
- **Secret key:** set `FLASK_SECRET_KEY` in `.env`, so sessions survive a restart.

Details, upgrade and backup: [docs/DOCKER.md](docs/DOCKER.md).

## Uninstall

```bash
pipx uninstall annuli
```

Deleting `~/.annuli` removes the archive, memory and embeddings permanently. The
data in your tool directories is not touched.

## Troubleshooting

- `annuli: command not found`: add the binary directory of pipx or your virtual
  environment to `PATH`, or run `pipx ensurepath`.
- A tool shows `Not found` in `annuli check`: its data directory does not exist, or
  the tool has not created local sessions yet.
- Claude sessions are missing: older transcripts may have been pruned by the
  tool's retention setting before Annuli synced them.
- A session is missing from `annuli list` but still found by `annuli search`:
  `annuli list` shows what the live tool directories hold, so a
  session whose source file was deleted disappears from `annuli list` while it
  stays in `annuli search`, `annuli stats` and the web UI.
- Search returns nothing: build the index first with `annuli export --all` or
  `annuli sync <tool>`.
- Port 5000 is busy: start the UI with `annuli-web --port 5001` or set
  `ANNULI_WEB_PORT`. For Docker, use `ANNULI_PORT=5001 docker compose up -d`.
- Semantic search behaves like keyword search: run `pipx inject annuli fastembed sqlite-vec`,
  or reinstall with the extra: `pipx install --force "annuli[semantic]"`.

These match the troubleshooting section of [docs/INSTALL.md](docs/INSTALL.md),
which gives the longer explanations.

## Documentation

- [docs/INSTALL.md](docs/INSTALL.md): install options, extras, upgrade, uninstall
- [docs/CLI.md](docs/CLI.md): every command with its `--help` output
- [docs/CONFIGURATION.md](docs/CONFIGURATION.md): all environment variables
- [docs/MEMORY.md](docs/MEMORY.md): the shared cross-tool memory store
- [docs/MCP.md](docs/MCP.md): MCP tools and client registration
- [docs/WEB-UI.md](docs/WEB-UI.md): routes, API and security model
- [docs/DOCKER.md](docs/DOCKER.md): container setup and host-specific settings
- [docs/TOOL-COVERAGE.md](docs/TOOL-COVERAGE.md): how readable the session page is for each tool, and on what evidence
- [docs/PRIVACY.md](docs/PRIVACY.md): read locations, data directory, providers
- [docs/HOWTO.md](docs/HOWTO.md): short recipes for common tasks
- [docs/API_REFERENCE.md](docs/API_REFERENCE.md): HTTP and MCP integration surfaces
- [docs/LLM_INTEGRATION.md](docs/LLM_INTEGRATION.md): providers for analysis, summaries and titles
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): operating the Docker stack
- [CHANGELOG.md](CHANGELOG.md): release notes
- [CONTRIBUTING.md](CONTRIBUTING.md): development setup and checks
- [SECURITY.md](SECURITY.md): supported versions and vulnerability reporting
- [LICENSE](LICENSE): MIT

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Tests run
with `pytest tests/`; lint and formatting go through `ruff`.

## License

MIT. See [LICENSE](LICENSE).
Copyright (c) 2026 André Semek (erdlabs) and contributors.

The app icon (`docs/images/annuli-icon.png`, `annuli/interfaces/static/annuli.svg`) is own-made for this project (erdlabs, 2026-12-28), drawn as vector shapes by the erdlabs `brand/app-icons/build.py`; it is under the MIT licence like the rest of the repository.

The erdlabs logo (shown in `docs/images/social-preview.png`) is not covered by the MIT
licence; it identifies the publisher and may not be reused for other projects. The tool
icons in the web UI come from [lobe-icons](https://github.com/lobehub/lobe-icons) (MIT);
the names and marks belong to their owners, and Annuli is not affiliated with them.

Product page: [erdlabs.com/annuli](https://erdlabs.com/annuli/)
