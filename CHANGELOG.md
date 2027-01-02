# Changelog

All notable changes to this project are documented here.
The version is the single source of truth in `annuli/__init__.py`.

## [Unreleased]

### Changed

- New app icon: a set of annual rings, the outermost one still growing. The web UI favicon (`/static/annuli.svg`) and the README header use it; the old inline letter favicon is gone.
- `annuli mv` relinks the index in seconds instead of parsing every source again.
- `annuli reindex` parses only changed sources; `--full` parses all of them.
- `annuli list`, `watch`, `prune` and `sync` no longer parse unchanged sources.
- Index updates are faster: sessions below the prompt limit are parsed once instead of on every
  run, unchanged rows of `index.sqlite` stay, and the home directory is scanned once for
  all tools.
- Search results with common words appear several times faster: the message excerpts of a result
  page take two full-text queries instead of two per result.

### Fixed

- `reindex`, `mv`, `watch` and `sync` dropped sessions whose source file was gone from `index.json`
  (and with them from `stats`, `digest`, `threads` and the analysis commands). They keep them now, and the
  next export brings back entries that are still in the SQLite store.
- `annuli sync` overwrote the stored messages of sessions whose source file was gone with an empty list.
- `reindex` skipped tools it did not know by name, such as Hermes, Zed and Command Code.
- A web sync lost the link from a changed session to its Markdown export.
- A session that grew after `annuli mv` was exported to the old folder again.

## [2.8.0] - 2026-12-28

### Added

- `/board` Focus Board and per-session triage (`active`, `waiting`, `snoozed`, `done`) stored in
  `session_triage` (migration 31), with `/api/board`, `/api/sessions/<id>/triage` and keyboard
  shortcuts (`j`/`k`, `1`/`2`/`3`/`0`, `/`).
- `/search` page with tool, project and date filters, highlighted snippets, semantic match badges and pagination; Ctrl+K opens it.
- Calm slate/graphite dark theme palette (#228).

### Fixed

- Availability-check failures no longer abort extraction, indexing or initial index creation (#227).
- `get_current_project` sets a 5 s timeout on `git rev-parse`, and VS Code `workspace.json` parsing validates structure and encoding (#227).
- Cleared all 83 `mypy` errors across `annuli/` and enforced `mypy` in the CI `lint` job (#227, #229, #230, #231).
- Copilot CLI: the thinking of a turn that was stopped before its answer is imported instead of
  dropped. Copilot CLI sessions are read again once.
- The `jev` provider is gone. It started the maintainer's own `delegate` command, which no longer exists,
  so it could never answer. Use `--provider openai-compatible` for your own gateway.

## [2.7.0] - 2026-12-25

### Security

- With the `semantic` extra, and in the Docker image, a dependency (ONNX Runtime) uploaded usage
  events to Microsoft, although docs/PRIVACY.md said nothing phones home. Annuli now switches this
  off (`ORT_DISABLE_TELEMETRY=1`) before the library can load; a value you set yourself is kept.
  [docs/PRIVACY.md](docs/PRIVACY.md) says what was sent and which files are left over.
- The embedding model is stored in `~/.cache/annuli/fastembed` instead of the shared temp directory,
  so it is downloaded once more. `FASTEMBED_CACHE_PATH` still overrides the place.
- Export and Delete in the web UI only ever touch a session's Markdown export. A path stored with a
  session can no longer make them serve or remove another file of the data directory, and
  `annuli bundle import` drops export paths that do not name the session's own export.
- Commands the web UI offers for copying (Resume, Copy Continue, the summary hint) quote every stored
  value, which also makes them work for project paths with spaces. Session ids that start with `-`
  are rejected.
- Message HTML is no longer edited after it was sanitised, and message text can no longer use the
  interface's own layout classes, so it cannot cover the page with a fake dialog. The `nh3`
  sanitiser must now be 0.3.7 or newer.
- MCP tool results are redacted like `annuli export --redact`: API keys, tokens and passwords from
  old sessions no longer reach the calling agent. `ANNULI_MCP_REDACT=0` returns the original text.
- `annuli-mcp --http` answers at its `--timeout` also when a tool call is blocked in a long query;
  malformed or absurdly nested requests get a JSON-RPC or HTTP 400 error instead of a 500, and the
  web UI refuses request bodies above 4 MiB.
- **Behaviour change:** the web UI no longer serves a non-loopback address without protection. Set
  `ANNULI_WEB_TOKEN` (browsers ask for it as the password), or `ANNULI_WEB_INSECURE=1` when your own
  reverse proxy authenticates every request; otherwise `annuli-web` refuses to start and the Docker
  image answers 503 with the reason. This affects `annuli-web --host 0.0.0.0`, gunicorn on such an
  address, `docker run` of the image, `ANNULI_BIND` other than loopback and the Traefik example. The
  default start and `docker compose up -d` work as before.
  See [docs/WEB-UI.md](docs/WEB-UI.md#access-token).
- Memories that arrive with `annuli bundle import` wait as candidates until you accept them with
  `annuli memory review`; before, agents recalled them at once. Memories your store already holds
  keep their status, and `annuli memory add` and MCP `memory_write` work as before.
  `--replace` also no longer keeps database triggers and views that came with the archive.

Stored sessions of the tools below are read again on the next sync when their files still exist.

### Added

- Sessions that were not found before: GitHub Copilot CLI's current folder per session (also
  under `COPILOT_HOME`), VS Code chats of windows without a folder, and Cline's session folders
  in `~/.cline/data/sessions/`.
- Tool calls of Cline, Roo Code, Kilo Code, Goose, Crush, Qwen Code, Zed, Factory Droid and
  Hermes show their input, output and the result the tool reported.
- [docs/TOOL-COVERAGE.md](docs/TOOL-COVERAGE.md) names the source each file format was checked
  against.

### Fixed

- Opening the web UI before the first `annuli export` no longer leaves an empty page until the
  embedding model is downloaded, and neither does the first search. The model loads in the
  background; until it is there, search uses the full-text index.
- The first start is safe when the web UI, the CLI, the worker and the MCP server open a new or
  outdated archive at the same moment. The store is created or upgraded once, in one step; before,
  some requests failed with `UNIQUE constraint failed: schema_version.version`,
  `duplicate column name` or `database is locked` (#223).
- Parallel first page loads build the index once instead of once per request, and the dashboard no
  longer answers with an error when that build fails.
- The dashboard and the session list no longer look empty while the first index is being built, or
  when a memory was saved before any session was indexed.
- An index build no longer locks `index.sqlite` while it reads the sessions, so a second build at the
  same time does not fail.
- Two exports or library builds running at once no longer fail over a shared temporary file, and
  `index.json` and `deleted_sessions.json` can always be read while they are being rewritten.
- Thread pages open again: every real thread id (`project:…`, `session:…`) was rejected as
  invalid by the web UI, the JSON API and the MCP tools `get_thread` and `search_history`.
- The thread view prepares messages like the session page: Cursor, Antigravity and Codex
  wrappers and instructions are folded, the outline lists what you asked, and all tools show
  one clock.
- OpenCode (file and older SQLite storage): text OpenCode adds to a prompt itself (attached
  file content, reminders) no longer reads as your prompt; it is stored as context and folded.
  These sessions are re-read by the next `annuli export --all`.
- Context records an extractor marks as written by the harness show folded on the session
  page instead of as Markdown, and a Codex thinking summary shows once instead of twice.
- The HTML export folds system prompts, instructions and prompt wrappers as the session page
  does, and its header line wraps instead of running out of the box.
- MCP `get_session` and `get_session_messages` return the prompt without harness wrappers and
  leave system prompts out; `context_omitted` names what was left out. The JSON API is unchanged.
- Sessions list on wide screens: the filter row sits above the list again instead of sticking
  to the bottom of the window over the sidebar and the status bar.
- Dark theme: readable "You" badge, Resume button, context badge, outline times and
  pending/cancelled/unmatched tool chips. The View button's label is centred.
- With tools hidden, a step that only held tool cards no longer leaves an empty row.
- A Cursor agent session opens live by reading only its own transcript file.
- `annuli knowledge`, `format`, `summarize` and `analyze` name the fix for the provider that
  is unavailable instead of always asking for a Gemini key.
- VS Code Copilot: tool calls, their results and thinking are imported, and chats that VS Code
  had written in one piece are no longer empty.
- GitHub Copilot CLI: tool results, exit codes and thinking are imported, and a project path
  with spaces is no longer cut.
- Hermes: a tool call is marked as failed only when its result says so, not because the output
  contains "error". Messages kept from before a compaction are no longer shown as summaries or
  twice.
- Gemini CLI: thinking shows without `**` and only once, and a tool's error is kept when it
  also has output.
- Cursor: the project is found when its path contains spaces.
- Cline: tasks have their project, and calls the model wrote as text show as calls.
- Aider: notices show as notices instead of tool results, and a heading or quote inside an
  answer no longer starts a new prompt.
- Visual Studio Copilot, Aider and Zed: the page and the Markdown export no longer print the
  same time on every prompt, nor a duration, when the tool stored no message times.
- A tool call without a recorded result is no longer shown as completed, a result whose call is
  missing stays visible, and the Markdown export shows each output once.

## [2.6.0] - 2026-12-24

### Added

- [docs/TOOL-COVERAGE.md](docs/TOOL-COVERAGE.md) lists for every tool how the session page was
  checked and what is still wrong, with an issue form for pages that look wrong.

### Changed

- `google-auth` is no longer a core dependency; it comes with the `gemini` extra
  (`pip install "annuli[gemini]"`), and the Gemini provider names that command when it is missing.
- The session page words the missing summary model as an optional hint.

### Fixed

- Sessions skipped for having fewer than 3 prompts are now also explained by an empty
  `annuli list` and by the web UI's empty dashboard and session list.
- `annuli check` says what to do next when it finds no tool.
- The session page keeps the blank line before a list, shows headings and lists as such, and
  no longer turns a line starting with `**bold**` or `---` into a broken bullet or edits
  lines inside code blocks. A file that contains a list is no longer labelled as a diff.
- Cline, Roo Code and Kilo Code tool results are no longer dropped when the tool adds its
  environment details to them. Gemini CLI tool output shows as text instead of JSON, and its
  thinking is no longer repeated under the answer. Qwen Code sessions end at their last
  record instead of at the file's modification time.
- Answer text that follows a tool call in the same message shows on the session page and in the
  Markdown export instead of disappearing into the folded call card, and Cline, Roo Code and Kilo Code keep
  a tool result when you typed text in the same turn. Tools without structured calls now store each call
  on one line (line breaks in arguments show as `⏎`), so the next `annuli export --all` re-reads these
  sessions. In rows from older imports, text after a call line may be call input or an answer: it shows
  as written under "Call input or following text (older import)", never as Markdown, and is left out of
  summaries.
- A message with ten or more tool calls no longer shows the first call's card in place of later ones.
- Tool output stored as a list of content parts (Codex) shows as text instead of JSON, also when
  it was cut off at import; an image part shows as `[image]`.
- Find in session: the bar stays hidden until opened, a hit late in a long message or inside a
  folded card stays in view, and a tool result folded into its call card no longer adds a
  match that is not on the page.
- Messages added by "Load more" on a long session stack below the earlier ones instead of
  appearing as side-by-side columns.
- Codex, Cursor and Antigravity sessions show what you asked in the title, "At a glance", the
  outline and the prompt. System and developer instructions and the blocks these tools wrap
  around a prompt are folded ("System prompt", "Attached context", "Task notification") instead
  of reading as conversation. Cursor sessions also get their tool call count, clean file paths,
  prompt times and project. Stored sessions are re-read by the next `annuli export --all`
  (150 source files per tool and run; `ANNULI_PARSER_REEXTRACT_BUDGET=-1` does all at once),
  which rewrites their Markdown export. An export whose title or project changes gets a new
  file name; the old file stays.
  Codex and Antigravity sessions now open live by reading only their own source file.
- Tool results from OpenCode, Antigravity, Pi and other sources with separate result records
  show folded and as preformatted text in the session view and the HTML export, no longer as
  Markdown running through the conversation. A result that only mentions "error" stays folded.
- The index no longer stores a full copy of a growing transcript on every sync. A
  superseded revision that the next one starts with is kept as a reference; every
  revision stays readable byte for byte. Run `annuli compact-revisions` once to convert
  an existing store (schema 30; older versions refuse its bundles and backups).

## [2.5.1] - 2026-12-14

### Added

- `annuli mcp` starts the MCP server (same as `annuli-mcp`), so `uvx annuli mcp` works from the PyPI package.
- `server.json` and a `mcp-registry` job in `publish.yml` list each release in the official MCP registry as `io.github.DnaMes/annuli`.

### Changed

- Install docs point at PyPI (`pipx install annuli`); 2.5.0 is published there through Trusted Publishing.

## [2.5.0] - 2026-12-14

First release under the name **Annuli** (formerly Lore). The `lore*` commands, `LORE_*` variables and `~/.lore` keep working.

### Added

- README: product introduction with screenshots, badges and a quickstart; `docs/images/social-preview.png` for the GitHub card; `docs/PRODUCT-TEXT.md` with listing copy in English and German.
- `.github/workflows/publish.yml` publishes a release to PyPI through Trusted Publishing once the repository variable `PYPI_PUBLISH` is `true`.
- `scripts/demo_home.py` builds a throwaway HOME with invented sessions and memories; the README screenshots come from it, so they show no real history.

- `annuli mv <old> <new>` moves a project's export folder (including its
  `<old>--claude-worktrees-*` variants) to the new key and reindexes; `annuli reindex`
  now warns about export folders whose recorded source path no longer exists (#66).
- `openai-compatible` LLM provider (`LORE_LLM_BASE_URL`, `LORE_LLM_MODEL`, `LORE_LLM_API_KEY`, `LORE_LLM_API_KEY_ENV`) for Ollama `/v1`, llama.cpp, LM Studio, and hosted OpenAI-compatible endpoints.
- `claude-cli`, `codex-cli`, and `gemini-cli` added to `lore summarize` provider choices (cloud opt-in required).

- `/help` page (glossary, search tips, keyboard shortcuts, sync, privacy, credits) and `/settings` read-only overview (version/revision, theme picker, search mode/index status, data directory, AI summary provider/key presence, links to Threads, Rules and Noise rules).
- `GET /api/status` endpoint in `lore-web` returning lightweight operational status (`sessions`, `index`, `search`, `worker`, `llm`, `version`, `revision`, `generated_at`, `errors`) without exposing credentials or raising on partial failures.
- Original tool icons from lobe-icons 1.106.0 (MIT; trademarks belong to their owners) in the web UI, with letter badge fallback for six tools (`aider`, `crush`, `zed`, `factory-droid`, `warp`, `pi`).
- `lore library` builds a browsable, Obsidian-compatible Markdown library from the v2 store (`Index.md`, `Projects/`, `Days/`, `Sessions/` with wikilinks; incremental via `.lore-library.json` in the output directory). Automated and subagent sessions, tombstones and pruned ids are excluded; shelves use display titles, short project labels and a **Scratch & unknown** group for `/tmp` and unscoped paths; index counts cover published pages only.
- Background worker (`lore worker`, `lore worker run-once`, `lore worker status [--json] [--check]`): after each v2 store sync stamp, runs library export, message embedding backfill, and local-only session summaries (caps via `LORE_WORKER_SUMMARY_DAILY_CAP`, loop interval via `LORE_WORKER_INTERVAL`). Persists `<output>/worker/state.json` and `heartbeat`; Docker Compose adds a `worker` service (`lore-worker`) with health check `lore worker status --check`.
- The dashboard is the library home: "Continue where you left off" (the 6 newest interactive sessions with project, tool, relative time and stored summary), a project shelf of the 12 most recently active projects and the last 7 active days. `/projects?project=<path>` shows one project with all its sessions.
- Markdown export uses the web page's turn layout: `## Conversation` with one `### Prompt n · date time` per turn, the answer marked **Assistant**, one line per tool call with long output folded in `<details>`, thinking and injected events folded, and a day line when the date changes. The library's session pages use the same renderer.
- `lore memory context` gains a "Recently in this project" block: the last three sessions of the project (date, tool, title, the stored one-line summary or else the first prompt line, and the Lore web link from `LORE_WEB_URL`). It takes at most a quarter of `--budget`, leaves out automated, deleted and the running session, and `--format json` carries it as `recent_sessions`. `--no-recent` turns it off. MCP `list_recent_sessions` includes the `summary` field when a summary is stored. See `docs/MEMORY.md`.
- `skills/lore-memory/SKILL.md` is the agent-facing form of the shared memory store: recall before re-deriving a decision, one fact per memory (with `--supersedes` instead of edits), the `candidate` review queue, `lore memory context` for a budgeted block, and the three MCP tools. It ships in the sdist (`graft skills` in `MANIFEST.in`), `docs/MEMORY.md` points at it instead of restating the rules and shows the copy step for the Claude Code, Codex and Cursor skill directories, the README links it, and `tests/test_skill_lore_memory.py` checks the frontmatter and pins every documented subcommand and flag against `build_parser()`, so a rename cannot leave the skill lying.
- Tombstones and pruned ids live in the v2 store (#48): deleting a session records it in `deleted_sessions` and `lore prune` records its ids in the new `ignored_sessions` table (migration 27). Both are append-only and idempotent, so a reindex keeps the state and a store built on another machine knows what was deleted or hidden. `deleted_sessions.json` and `ignored.json` stay as a compatibility mirror; readers union them with the store, and recording an id never creates a store that did not exist.
- The v2 store stamps `store_meta.content_hash` — a sha256 over the session fields the served payload is built from — beside `generated_at`, and the index writer asserts it right after committing, so a store that did not persist what was written fails the build instead of being served. A stale, unreadable or hash-mismatched store is never skipped silently: the gate and the service layer log the reason, and `assert_store_fresh` raises `StaleStoreError` with every reason it found.
- `tests/test_v2_json_equivalence.py` builds a realistic archive (several tools, multi-message sessions, a subagent thread, tags, a memory, a tombstone, a pruned id) and asserts the v2 and legacy JSON payloads agree on session ids, per-session content fields and counts, before and after a reindex.

- MCP over streamable HTTP (#29): `lore-mcp --http [--host] [--port] [--path] [--token-file] [--timeout]` serves the same `create_server()` tool set as stdio (which stays the default and is unchanged) from `lore/interfaces/mcp_http.py`. The endpoint takes one JSON-RPC message per `POST` and answers `application/json`; the server is stateless, acknowledges notifications with `202` and refuses `GET` with `405`. Loopback is the default bind; a non-loopback host refuses to start without a bearer token from `LORE_MCP_HTTP_TOKEN` or `--token-file`, the `Host`/`Origin` checks are the `lore-web` allowlist (`400`/`403`), bodies are capped at 1 MiB (`413`), concurrent requests at 4 (`503`), and every request has a deadline (`--timeout`) after which the tool call is cancelled with JSON-RPC error `-32000`. The token is compared in constant time and never logged.
- Portable archive bundles with source provenance (#163): `lore bundle export <path>` writes a zip holding a SQLite-consistent v2 store snapshot (raw `source_revisions`/`source_artifacts` evidence included) plus a manifest with the format version, the originating namespace and machine scope, one sha256 per member, the row count of every archived table and an evidence fingerprint over every captured `(source_identity, content_sha256)` pair. `lore bundle import <path> [--merge|--replace] [--dry-run]` verifies all of it before the live store is opened, then merges: revisions dedupe by `(source_identity, content_sha256)` and divergent bytes become an extra revision, an identical session changes nothing while a divergent copy of the same provider id lands under a qualified id with `copy_of_session_id`, imported rows keep their original `source_namespace` and the report prints how many rows came from which origin, and tags, knowledge, summaries, memory (with tags, ratings and evidence links), tombstones and per-source health are merged without overwriting local annotation. `--dry-run` merges into a temporary copy and reports the real counts; every completed import is logged append-only in the new `bundle_imports` table (migration 26).
- Native-CLI analysis adapters behind one explicit provider boundary (#180-#184): `lore/llm/adapters/` defines a persisted request descriptor (provider identity, model, auth mode, timeout, cancellation token, execution policy), detects the installed `claude`/`codex`/`gemini` executables (`--version` plus a `--help` capability probe), invokes the unmodified CLI with the prompt on standard input, parses its documented structured output and enforces the timeout, the prompt bound and cancellation. A missing CLI reports a reason and raises `AdapterUnavailable`; it never falls back to an API provider. `antigravity-cli` ships as an availability-gated stub with its open contract questions documented.

- `accessibility`: accessible names for the project filter controls (tool, tag, start and end date), the noise-rules preview textarea and the resume copy button; the labels are checked by `tests/test_a11y_form_labels.py` (cluster of PRs #200, #201, #205, #208, #210).

- Generated memories can carry a claim (observation, hypothesis, rule) with a confidence, the source span (`session_id`, `message_id`, `revision`) and the model request that produced it, stored as a candidate by default. `claim_state` distinguishes observation, hypothesis, confirmed, rejected and superseded; review changes only the status, so the evidence survives, and `lore memory list --json` is the audit export (claim, evidence, sources).

- Memory candidate review: `lore memory review` lists the queue and `lore memory review accept|reject <id> [...]` decides it (rejection keeps the row and is reversible), and the web UI gained a Candidates tab at `/memory?status=candidate` with per-card Accept/Reject posting to `/memory/<id>/review`. Candidates stay out of recall and out of the default list until they are accepted.

- `docs/READING-CONTRACT.md`: the rules a reader can rely on (roles and execution states, theme-driven typography, keyboard and focus, live status, document structure), each tied to its implementation, plus `tests/test_a11y_reading_contract.py`, which checks the machine-decidable half over every page — language, one `h1` and no heading jumps, skip link with target, unique ids, an accessible name on every link, button and form control, live regions for async feedback, theme variables instead of hardcoded text colours, no fixed heights on transcript content, and a focus ring for every interactive component.

- `lore memory repair-index` (dry run by default, `--apply` writes, `--json` for machines) compares the memory table with the shared FTS index, reports memories whose search row is missing and index rows whose memory is gone, and repairs both in one transaction.

- The standalone HTML export renders full Markdown (headings, lists, tables, blockquotes, inline markup, links) with the web UI's pipeline and sanitises it with one shared allowlist, instead of understanding only paragraphs and code fences; the page stays self-contained and offline. The Markdown renderer and the HTML allowlist now live in `lore/utils/markdown_render.py` and `lore/utils/html_sanitize.py` so the UI and the export cannot drift apart.

- Markdown and HTML exports render every tool call from one canonical envelope: name, call id, pretty-printed JSON arguments (raw text plus a note when the payload is not JSON), result or error, status, duration, and truncation or dropped-event labels. Compact `tool_events` are merged in, so a failed call without recorded arguments and an unmatched tool result stay visible; exports no longer print "Unknown Tool" blocks and no longer drop results.
- Exports label derived metadata: `title_source` in the front matter and a "not transcript content" note for the title and summary, and an explicit line when a session has no messages.

- Search hits carry `evidence`: the matching message (`message_seq`, `role`), a marked excerpt with `excerpt_truncated` and its permalink; `/api/v1/search` reports a real `total` with `page`/`per_page`/`next_page` (`limit` still accepted) and `total_is_partial` for scoped searches, and `lore search` gained `--page` plus the total and an evidence line per hit.
- Message permalinks: `/session/<id>/m/<seq>` and `/api/v1/sessions/<id>/messages/<seq>` resolve one message with a bounded neighbour window (21 messages) read straight from the v2 rows, with 410 for a message the store does not know.

- `lore list --tag` and `lore search --tag`, plus a `tag` parameter on the MCP tools `search_history` and `list_sessions`: the tag filter now matches the user's saved tags/bookmarks (`session_tags`) as well as the LLM-generated index keywords, and the sessions dropdown lists both.

- `lore backup <path>`, `lore backup verify <path>` and `lore restore <path> [--force]` (#161): a bundle is a zip with a format-version marker, a SQLite-consistent snapshot taken with the online-backup API (never a copy of a live WAL database) and a `manifest.json` carrying the schema and applied migration versions, the Lore version, the creation time, one sha256 per member and the row count of every archived table — sessions, messages, the shared FTS index, memory, tags and the other annotations. Verification checks the structure, every checksum, `PRAGMA integrity_check`, the row counts and schema compatibility without restoring; a restore verifies first, refuses an existing store without `--force`, and swaps the snapshot in from a sibling temp file so a failed restore leaves the live store untouched. Bundles carry no credentials: nothing outside the store is read, and provider credentials live in the environment.

### Changed

- Docker: containers `annuli-app` / `annuli-worker`, compose volume key unchanged (`lore-data`, so existing data stays attached; see docs/DOCKER.md if you renamed the checkout directory), session links in the memory context default to the local web UI `http://127.0.0.1:5000` (`ANNULI_WEB_URL`; it pointed at the maintainer's host before); README no longer claims the PyPI name `annuli` is taken (404 on 2026-11-30).
- **Renamed from Lore to Annuli** to stop name collisions with other "Lore" products in the same niche.
  The package, the commands (`annuli`, `annuli-web`, `annuli-mcp`, `annuli-session`, `annuli-web-probe`),
  the env prefix (`ANNULI_*`), the data dir (`~/.annuli`) and the bundled skill (`annuli-memory`) carry the
  new name. Compatibility: the `lore*` commands stay as aliases, `LORE_*` variables are read as
  `ANNULI_*` (one stderr notice per process), `~/.lore` is used while `~/.annuli` holds no store, stored
  `/.lore/` export paths still resolve, docker compose reads `LORE_*` as a fallback and keeps the
  `lore-data` volume.

- `google-generativeai` is now the optional `gemini` extra (`pip install google-generativeai`, not PyPI `lore`, which is an unrelated project) instead of a core dependency.
- `ollama` is now an optional extra (`pip install ollama`).

- Sidebar navigation reduced to the main list (Dashboard, Sessions, Projects, Memory, Stats) and footer (Settings, Help) with Threads, Rules and Noise rules moved out of it, the duplicate section on the dashboard removed, and thread headlines now using the latest session title.
- New palette: warm paper in Light, true black in Dark, one pastel accent (peach `#fab387`, a darker `#c2410c` on Light). Every accent surface reads `--primary`, `--primary-soft` and `--on-primary`; the hardcoded blues, the navy slate darks and the dead `html[data-theme]` duplicates of the base tokens are gone, search hits (`<mark>`) use the accent, the sidebar mark is an accent tile, and the favicon says L. Dark mode now has its own syntax colours (highlight.js shipped a light GitHub theme only, so strings were unreadable on black).

- Search is an order of magnitude faster on large archives. Ranking now orders FTS rowids and maps them to sessions through the FTS5 shadow table instead of reading the megabyte `entity_*` columns through the virtual table (441 ms to 28-46 ms on a 16 000-session store, identical top ten), and result evidence comes from a maintained message-level index (migration 29, `message_fts`, kept current by triggers) instead of re-tokenising every message of every hit per request. A hit's snippet is its evidence excerpt; only a title-only hit still uses the session body. `lore message-fts` (and the worker, 90 s per pass) backfills the older messages in small committed batches; until it reports `Backfill complete.` search uses the previous path and returns the same results.

- The compose `worker` service has a 4 GiB memory limit (up from 3 GiB): the budgeted embedding child peaked near 2.9 GiB.
- Provider selection goes through that boundary: `get_provider()` builds every provider from a `ProviderRequest` and one selection table (`lore/llm/adapters/selection.py`), refusing an unknown name, a mismatched auth mode, an API key (or `base_url`) for a native-CLI provider with typed errors instead of conventions.
- The `gemini` API provider no longer reads `~/.gemini/oauth_creds.json`: the CLI's login belongs to the `gemini-cli` adapter, so API credentials and CLI credentials stay separate.

- Antigravity availability means readable data now: a `brain/` directory alone is not "available", and `lore check --deep` still inspects such a tree and reports its coverage — sources matched, sessions parsed, skip reasons and a `Coverage:` line with Antigravity's `unsupported_artifacts`, `task_artifacts_parsed`/`transcript(s)_parsed` split instead of a bare "not found".

- A chunked session summary reports its coverage instead of a bare `truncated` flag: a `coverage` object carries `chunks_total`/`chunks_used`, `complete`, the omitted chunk ranges, the session's `seq_range`, how many user turns fell into the gaps, and the revision of the transcript that was read.

- Model-provider cache keys cover the whole request identity — provider, effective model, task, prompt version, source revision/coverage scope, sampling parameters and prompt fingerprints — instead of `system|prompt` plus a model name. Entries record that identity under `request`, writes are atomic and owner-only, and the four providers no longer collide on the same text.

- `/api/v1/sessions/<id>/messages` is a bounded window now (`page`, `per_page`, `at=<seq>`) and reports the session's real `total`, instead of serialising the whole live session and truncating it.

- Search filters constrain the candidates before the limit: `/api/search`, `/api/v1/search`, the MCP tools `search_history` and `list_sessions` and the v2 FTS and semantic paths apply tool, project, saved-tag and inclusive date filters inside the query, so a query whose best unfiltered hits live in another project, tool or date range still fills its limit. An unparsable date filter is rejected with an explicit error instead of widening the result set.

- Markdown rendering reuses one parser per thread (`thread_local_markdown_parser`) instead of building a parser for every conversion: measured 1.37x faster on 1 KB and 1.27x on 10 KB messages, with identical output (cluster of PRs #202-#215).

- Web search builds snippets and evidence only for the returned page and annotates only the hits that survive the result filters, instead of computing them for a 200-hit window that is thrown away; web search went from 7-15 s to 0.6-2 s with the same top hits.
- The store check is memoised on the store files' size and mtime, so a search no longer re-hashes every session row on each request (154 ms on the real store), and query embeddings are cached (18 ms -> 0.004 ms for a repeated query).
- The session page is built from the v2 store (the export second, the live source last) with readability phase 1: one card per agent turn, one row per tool call, tool output folded to ten lines, dates and day separators and a narrower prose column. The research note behind it is `docs/research/2026-11-10-session-view-readability.md`.
- Session view review follow-ups: injected events (skill bodies, hook feedback, task notifications, system reminders and their echoes) are folded into the current turn instead of being listed as user prompts, an empty tool output is no longer overwritten by a later result, and the cached session build is keyed on the noise rules so a rules change re-renders.

### Fixed

- CI: the install smoke test's prune step read `~/.lore`, and the Gemini credential test needed the optional SDK.

- The Statistics bar chart was flat (its columns had no height, so the percentage bars collapsed).
- "At a glance" listed every tool as `tool (394)`: Claude stores the tool name under `name`, not `tool`.
- Memory entries render as Markdown (escaped first, then sanitised by the nh3 allowlist) instead of raw text, `<placeholders>` stay visible, and the list says "Showing 100 of 500+" instead of "100 entries" next to a count of 500.
- The search box says "Search all sessions…" and the dashboard button "Search" (they said "Start a new chat" and "New Session"); inline code no longer breaks in the middle of a word.

- The freshness check reads the content-hash stamp and the rows it covers in one read transaction: as two independent statements they could straddle a commit (a sync writing while the reader checked) and report a `StaleStoreError` for a store that was never damaged, which dropped the reader to the legacy JSON path. `store_freshness` and `v2_is_available` now share `store_state()`, and `tests/test_storage_concurrency.py` injects the straddling commit to keep it that way.
- A provider cache no longer accumulates temp files forever: an entry is written to a hidden `.<key>.<random>.tmp` file and renamed into place, so a `SIGKILL` between the two strands it, and nothing ever removed a cache file the providers did not write. `lore/llm/cache_io.py` sweeps temp files older than an hour, and the four providers call it when they open their cache directory.
- A bundle import or a restore leaves a store the reader still trusts: `lore bundle import --merge` re-stamps `store_meta.content_hash` and `generated_at` inside the merge transaction (without it the freshness gate rejected the whole store once a bundle was merged, hiding the imported sessions), `--replace` and `lore restore` stamp the installed snapshot instead of keeping the stamp of the moment it was taken (otherwise a newer local `index.json` made the reader serve the archive the import or restore had just replaced). `lore restore` stamps the extracted snapshot before the atomic swap, so a failure still leaves the existing store untouched.
- Date filters agree across the web UI, the CLI and MCP: a date-only end value covers the whole selected day (sessions on the chosen final day were dropped), timestamps carrying an offset are converted to the local wall clock instead of raising a naive/aware comparison error, and date-only values are anchored in the host's timezone (or an explicit one) through one shared helper.

- The transcript keeps roles and execution states apart: every turn carries its original role in `data-role` and gets a role-specific badge (assistant, Tool result, System, Info) instead of rendering every non-user message as the assistant, and tool state uses one vocabulary (`pending`, `running`, `ok`, `failed`, `cancelled`, `unmatched`, `unknown`) with a distinct chip per state that also survives folding a burst.

- Display normalisation is view-only: the canonical message text is preserved on `original_content` and every render re-derives from it, so repeated normalisation is idempotent and a page load can no longer fold an already folded message. The file-operation and unset-environment-variable summaries keep the lines they fold in a collapsed `details` block, so no line is lost from the view or the export.

- Host export paths resolve inside the container mount: the part of the path after the output directory is re-anchored under the mount, so export path resolution now succeeds for all 12694 of 12694 sessions in the owner's container (previously 0 of 12694) and the session pages render from the export instead of falling back to live extraction.
- A stale search answer no longer replaces newer hits in the web UI: every request carries a sequence number and is aborted when a newer query starts, so only the newest query paints, an error shows a message instead of an empty list and an empty result says "No matches".
- `?live=1` no longer re-extracts a tool when the source file is missing: it serves the stored copy with a notice that the source file is no longer on disk (112 s -> 0.10 s).
- Memory context shows one summary per recent session (the newest summary wins instead of a session appearing several times) and guards against old stores that do not have the expected schema.
- The MCP `list_recent_sessions` tool lists recent sessions when the store cannot be read instead of failing on it.
- Library build review findings: pruned and ignored sessions are excluded; a `--project`/`--since` build removes only its own pages and keeps the rest of the manifest; a changed title or project drops the old page; page names end with the id tail, so OpenCode sessions no longer overwrite each other.
- Export turn rendering is robust for odd sessions: a prompt without a timestamp no longer crashes the export, fenced blocks use a fence longer than any backtick run in the content, and turn building no longer annotates the caller's message objects.
- The worker stops on SIGINT/SIGTERM (exit 0) and keeps running after an unexpected error in a pass. Failed jobs retry with a per-job backoff of at least 15 minutes, and a job inside its backoff window is skipped instead of rerunning every pass. The heartbeat is refreshed during long jobs, and reaching the daily summary cap defers the job to the next day.
- The worker runs embeddings as a budgeted child process (`LORE_WORKER_EMBED_BUDGET`, default 120 s), so its memory is returned after every pass.
- The worker passes `--output-dir` before the `library` subcommand; the library job had failed in the container with "unrecognized arguments".

### Removed

- Removed: Kimi Code session extractor; the subscription was cancelled 2026-11-29; sessions already in the database stay readable.

## [2.4.0] - 2026-10-26

### Added

- Semantic search over sessions via sqlite-vec (`semantic` extra), fused with keyword hits by reciprocal rank fusion behind a calibrated distance cutoff.
- Exact-phrase queries, result snippets, and source tags on session and memory hits.
- `lore summarize` writes AI session summaries for archived sessions, with `--dry-run` estimates and citation-checked output.
- `lore improve` backfills embeddings, extracts knowledge, and proposes memory candidates.
- `lore digest`, `lore threads`, and `lore rules` print an activity digest, open threads, and derived rules.
- `lore run --no-pty` disables PTY capture; `lore check --deep` runs every extractor without writing and reports discovery counters.
- OpenRouter provider, opt-in cloud; non-free models are refused unless `LORE_OPENROUTER_ALLOW_PAID=1`.
- jev provider over text-only delegate lanes, opt-in cloud.
- MCP `get_session_summary` (read-only) and `summarize_session` (local only, enabled by `LORE_MCP_ALLOW_SUMMARIZE=1`).
- Session summaries are stored (migration 18) and removed with their session.
- Origin, relations, message kinds, and tool events are stored (migration 17); user-editable session tags and bookmarks.
- Session readers for Cline, Roo Code, Kilo Code, Goose, Crush, Kimi CLI, Qwen Code, Zed, and Factory Droid.
- Session readers for Cursor agent transcripts, Hermes, Pi (version 3 tree), Command Code (including checkpoint-only runs), OpenCode v2, Antigravity plaintext transcripts, and Codex archived rollouts.
- `lore memory dedupe [--apply]` lists exact confirmed duplicates (same title, body, kind, and scope); dry run by default; `--apply` runs in one transaction and writes a JSON undo log.
- `lore memory dedupe --restore FILE` reverses the rejections recorded in a dedupe undo log.
- `lore memory context` renders a token-budgeted memory block for a project path.
- `lore memory show` prints one memory in full: status, kind, scope, supersession links, and body.
- `lore memory import-claude` seeds shared memory from Claude Code auto-memory files; dry run by default, `--apply` writes, idempotent by file path and content hash.
- Cross-platform install smoke test (`scripts/smoke_install.py`): installs a wheel into a clean venv with an isolated `HOME` and checks the CLI commands, `lore-web`, `lore-mcp` and archive behaviour.
- Docker install matrix (`scripts/install-matrix.sh`): the smoke test across Python 3.11-3.14 slim images, 3.12 with `semantic`, Alpine (musl), Debian 12, Ubuntu 24.04, Fedora via distro `pipx` and emulated linux/arm64 (10 of 10 targets passed).
- A GitHub workflow (`.github/workflows/install-matrix.yml`) that builds the wheel and runs the smoke test on Linux, macOS and Windows on every push to `main` and pull request.
- Memory candidate status and atomic supersession, with similar-memory hints; recall is hybrid by default with a 0.6 relevance floor and source tags.
- Web UI: peek preview pane, keyboard shortcuts with a help dialog, and in-session find across all pages with highlight and next/prev.

### Changed

- **BREAKING:** `TRUSTED_PROXY` is boolean-valued: only `1`, `true`, `yes` or `on` (case-insensitive) enable proxy trust. The value `0` used to enable trust (any non-empty value did); it now disables it, as does `false`, `no`, `off` or any other value.
- **BREAKING:** `lore analyze` and `lore format` need `--allow-cloud` or `LORE_ALLOW_CLOUD=1` by default, because their default provider, gemini, is a cloud provider. Without it they exit with code 2 and send nothing.
- **BREAKING:** `lore knowledge` has no default provider; `--provider` is required, and a bare `lore knowledge` exits with code 2.
- **BREAKING:** the `watch` extra is removed; `lore watch` polls for new sessions and needs no extra package.
- **BREAKING:** the Python package `ai_history` is renamed to `lore`; CLI modules are `lore_cli` and `lore_session_cli`, and environment variables use the `LORE_*` prefix.
- `lore memory dedupe` respects scope: memories are never merged across kinds or scopes, and the kept copy is the one with the highest feedback weight, then the newest update.
- Sessions need at least 3 user prompts to be imported by default (`LORE_MIN_USER_PROMPTS`; `LORE_IMPORT_PROFILE` selects the profile); Claude Code subagent transcripts are included.
- `lore export` and `lore sync` print skipped-session counts and their reasons to stderr after the run.
- `lore search` says "Found 1 result" for a single hit and prints scores to three decimals.
- Extractors keep more detail: Claude thinking, model, native titles and compaction; Codex tool results, tokens and context; Cursor bubble times, model, thinking and tools.
- Sync skips unchanged sources before opening them and re-extracts sessions when the parser version rises.
- Automated sessions (exec, cron, subagent) are hidden by default; `include_automated` shows them.
- Web UI uses light and dark themes only, and a precompiled stylesheet replaces the Tailwind JIT runtime.
- Bounded reload memory: `IndexBuilder` streams sessions, and OpenCode extraction is two-pass.
- Session list and conversation UI: day-grouped list, folded tool-call groups, AI summary card, bulk select with delete and tag, bottom sheets for outline and filters.
- `lore list` reads the live tool directories, not the archive index. After a source file is deleted the session disappears from `lore list` while it stays in `lore search`, `lore stats` and the web UI. `--format json` prints only the JSON array to stdout; totals and paging hints go to stderr.
- Packaging: the license is declared as SPDX `MIT` (needs setuptools>=77, PEP 639); the sdist excludes maintainer files (handover notes, session management logs, maintenance-night documents, triage and research docs, and scratch directories); the `[dev]` extra includes pre-commit and bandit.

### Fixed

- `lore` starts on Windows: the `pty` module is only loaded for `lore run`.
- `lore` no longer crashes on consoles that cannot encode the status symbols: stdout and stderr replace unencodable characters (for example on a cp1252 console).
- `lore-web` starts in under a second on macOS instead of about 35 s (no reverse DNS lookup while binding; the first answer now takes 0.4-0.8 s).
- `lore export` keeps index entries whose source file was deleted, and now also keeps entries whose export is gone: nothing is dropped automatically, only `lore prune` removes entries.
- `lore prune` honours `ignored.json` in the v2 store views, so pruned sessions stay hidden.
- MCP `switch_to_tool` and the web "continue" command call `lore-session` instead of the removed `ai-session` command.
- `lore search` and `lore prune` tell you to run `lore export --all` when no index exists.
- `lore memory context` ignores overly broad ancestor scopes (`/`, the home directory, and similar); descendant scopes are unchanged.
- Search accepts apostrophes in queries and handles whitespace at the edges correctly.
- Knowledge extraction reports why it failed and commits its writes; a stale knowledge base is cleared when every session is deleted.
- Sync no longer scans the FTS table once per written session.
- Session titles are generated through the selected provider.
- Gemini CLI JSONL sessions use the current format; Antigravity and Copilot drops are reported instead of silently counted as zero.
- OpenCode no longer truncates tool output at 50k; Codex and OpenCode keep string tool inputs.
- The cost dashboard persists per-session token totals and counts sessions without token data.
- Accessibility: visible focus outlines, labelled controls, keyboard and screen-reader affordances, and muted-text contrast in both themes.
- Archive preservation never drops an entry on a filesystem error (permission denied, unmounted archive), and it also runs for filtered exports.
- Memory dedupe compares `scope_project` with the same normalisation recall uses, so `/work/repo/` and `/work/repo` form one scope.
- `lore search` excludes pruned sessions before it applies the result limit.
- Changes to `ignored.json` invalidate the v2 index cache, so prune and un-prune take effect at once.
- Install hints name `pipx install git+https://github.com/DnaMes/lore` and `pipx inject`, not the unrelated PyPI package `lore`.
- `docker-compose.yml` reads `LORE_PORT` for the published host port (default 5000), so it can move when 5000 is taken.

### Security

- `lore run` creates `runs/` as 0700 and its raw transcript logs and metadata as 0600 from the first byte.
- The Gemini session handoff and `gemini-cli` titles no longer put session text into the process arguments: the handoff passes a path to the private context file, titles use standard input.

### Removed

- Internal planning notes, research dumps, homelab leftovers and one-off maintainer scripts left the tree (`docs/archive`, `docs/research`, `docs/superpowers`, `SESSION-MANAGEMENT.md`, `tools/sync.py` and others); they stay reachable in Git history under the tag `archive/pre-cleanup-2026-10-26`. The recall and cutoff calibration scripts and their data moved to `tools/calibration/`.
- **Warp extractor:** Lore no longer imports Warp chat history; sessions already ingested keep loading as a legacy tool.
- Legacy `ai-history` compatibility: the `AI_HISTORY_*` env prefix, the `~/.ai-history` auto-migration, and the `X-AI-History-Revision` header are gone. Use `LORE_*` env names, `~/.lore`, and `X-Lore-Revision`.
- Z.AI provider.

### Security

- Requests whose `Host` header is not loopback, the bind host, a public origin, or listed in `LORE_ALLOWED_HOSTS` get a 400.
- `Host` and `Origin` parsing accepts only ASCII digit ports in 1 to 65535; non-ASCII digits and out-of-range values (for example `0`, `65536` or a fullwidth `１２`) are rejected as not allowed (400 for Host, 403 for Origin) instead of returning a 500.
- The cloud opt-in is enforced in the library, not only the CLI: `get_provider()` (`lore/llm/factory.py`), `run_improve` (`lore/services/improve.py`) and `TitleGenerator` (`lore/titles/generator.py`) raise `CloudOptInRequired` without `--allow-cloud` or `LORE_ALLOW_CLOUD=1`; `ollama` counts as local only on a loopback host. The title prompt's transcript excerpt is redacted with the same redactor as the other send paths.
- Mutating requests (POST, PUT, PATCH, DELETE) with an `Origin` header must match their own scheme and host or a configured public origin; anything else gets a 403.
- `lore prune` deletes only regular `.md` export files under the archive root; symlinks and control or store files (index, ignored, deleted-session and title-cache names, memories, rules, opencode state, `-wal`/`-shm`) are refused with a stderr warning. A damaged `ignored.json` (bad UTF-8, invalid JSON or the wrong shape) warns once per process, and pruned sessions may be visible again until the file is fixed.
- Dedupe undo logs record the store they came from, and `--restore` refuses a log written for a different store.
- `analyze`, `knowledge`, `format`, `summarize`, `improve` and `generate-titles` require `--allow-cloud` or `LORE_ALLOW_CLOUD=1` for every non-local provider; a refused run exits with code 2 and sends nothing.
- `lore-session switch` / `continue` and the MCP `switch_to_tool` require the cloud opt-in for `gemini` and `codex`, redact the context before it is written or passed, and keep it in a private mode-0600 file under `~/.lore/handoff/` instead of the shared `/tmp/ai-session-context.md`.
- `lore-web` prints a warning at startup when it binds beyond loopback without `LORE_PUBLIC_ORIGINS` or `LORE_ALLOWED_HOSTS`.
- The web UI binds to `127.0.0.1` by default.
- Per-window rate limits for the web UI (`LORE_RATE_LIMIT_*`), and honoured public origins behind a proxy (`LORE_PUBLIC_ORIGINS`).
- Secret redaction for prompts and exports; `lore export --redact` produces shareable exports, and structured tool data is redacted by field name.
- Inline event handlers are replaced with CSP-safe delegation.
- Secret-named tool inputs from Cursor agent transcripts are never rendered.
- An off-host `OLLAMA_HOST` is treated as cloud, and transcripts stay out of the disk LLM cache.

## [2.3.0] - 2026-05-18

### Changed

- **Renamed the product from `ai-history` to `Lore`.** Lore is positioned as
  both a local-first archive of AI coding sessions and a shared cross-tool
  agent memory (accumulated knowledge + history).
- CLI binaries renamed: `ai-history` → `lore`, `ai-session` → `lore-session`,
  `ai-history-web` → `lore-web`, `ai-history-mcp` → `lore-mcp`.
- Repository moved to `github.com/DnaMes/lore`.
- Default data directory is now `~/.lore` (was `~/.ai-history`) — an existing
  `~/.ai-history` is auto-migrated in place on first run.
- The Python import package remains `lore` — the import name was
  deliberately not renamed.

### Added

- `memory_sources` provenance linking: a memory can be tied to the session
  it was derived from (`memory add --from-session`, MCP `source_session`,
  shown on the `/memory` page).

## [2.2.0] - 2026-05-18

### Added

- Scoped MCP search: `search_history` gains a `scope` parameter
  (user_only / assistant_only / tool_results / all).
- `ai-history export-html <session>` — standalone single-file HTML
  session export (inlined CSS, no CDN, no JS, all content escaped).
- Headless render smoke-test guarding against CSP/asset regressions.
- Release checklist documented in CONTRIBUTING.

### Changed

- New `lore/services/` layer holds shared index/extractor logic;
  the `mcp → web_data` layering inversion is removed.
- `mcp.create_server()` decomposed from ~550 lines into focused
  `mcp_tools/` modules.

### Fixed

- `supersede_memory` is now crash-safe (was non-atomic).
- `unpack_vector` no longer crashes semantic recall on a malformed BLOB.
- `export-html --output` no longer creates directories implicitly; the
  export is written owner-only (0600).
- Memory page search controls have accessible names (WCAG AA).

### Security

- HTML export hardening; memory render-safety guardrail (no stored XSS).

## [2.1.0] - 2026-05-18

### Added

- **v2 SQLite store** as the single source of truth (issue #44): sessions,
  messages and a unified FTS5 search index, with a staged migration runner.
  `load_index()` reads v2 with transparent JSON fallback.
- **Shared cross-tool agent memory** (#33): `memory_write` / `memory_recall`
  MCP tools and an `ai-history memory` CLI — facts, decisions and lessons any
  AI tool can record and recall.
- **Semantic memory search**: optional embedding backend (`ai-history[semantic]`)
  ranks recall by meaning; falls back to keyword search when absent.
- **`/memory` web page**: browse, search (keyword or semantic) and delete memory.
- **Aider extractor** (#51) and an `ai-history digest` activity-summary command.
- Vendored Tailwind + highlight.js — the web UI works fully offline (#19).
- Server-side pagination for `/sessions` (#17); mobile sidebar drawer.
- Package versioning: `--version` CLI flag, version shown in the web UI.

### Changed

- Search routes and MCP search now read the v2 store (#34), keeping search
  and the session list consistent.
- CSP: `script-src` is nonce-only; `style-src` uses `'unsafe-inline'` so the
  Tailwind runtime works.

### Fixed

- Concurrency: `busy_timeout` + idempotent migrations for the SQLite store.
- WCAG AA: contrast, keyboard-operable theme picker, modal focus traps.
- Security: owner-only data-file permissions, memory input caps, CSRF guards.

### Security

- 80%+ test coverage gate; `pip-audit` and a security workflow in CI.

## [0.1.0] - 2026-05-13

### Added

- Initial public release
- Support for Claude Code, Cursor, VSCode Copilot, Gemini CLI, Warp, Codex, OpenCode extractors
- Web UI for browsing and searching sessions
- MCP server for Claude Code integration
- Export to Markdown
- Incremental sync (skip unchanged sessions)
