# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| 2.x     | Yes       |
| < 2.0   | No        |

## Reporting a Vulnerability

**Please do not open a public GitHub issue for security vulnerabilities.**

Reporting: open a [GitHub private security advisory](https://github.com/DnaMes/annuli/security/advisories/new) (preferred), or by emailing the maintainers directly.

Include:
- Description of the vulnerability
- Steps to reproduce
- Potential impact
- Suggested fix (if any)

You will receive a response within 72 hours. If confirmed, a patch will be released as soon as possible.

## Hardening

- **Host allowlist**: The web UI allows `localhost`, `127.0.0.1`, `[::1]`, the bind host, and hosts from `ANNULI_PUBLIC_ORIGINS`. `ANNULI_ALLOWED_HOSTS` adds hosts. Its `*` value disables validation with a warning. Other hosts receive HTTP 400.
- **Access token**: on a non-loopback address the web UI serves nothing until `ANNULI_WEB_TOKEN` (or `ANNULI_WEB_TOKEN_FILE`) is set; every route except `/api/health` then needs it as a bearer token or as the Basic Auth password. `ANNULI_WEB_INSECURE=1` turns this off for operators whose own reverse proxy authenticates every request. Debug mode never starts on a non-loopback address.
- **Origin check**: Web requests using `POST`, `PUT`, `PATCH`, or `DELETE` must be same-origin when they carry an `Origin` header. Origins from `ANNULI_PUBLIC_ORIGINS` are also accepted with `TRUSTED_PROXY` enabled. Rejected origins receive HTTP 403.
- **Cloud opt-in**: Cloud AI providers require `--allow-cloud` or `ANNULI_ALLOW_CLOUD=1`. This applies to every command that can send session text to a non-local provider. The values `true` and `yes` are also accepted. The gate is enforced in the library, not only the CLI: `get_provider()` (`annuli/llm/factory.py`), `run_improve` (`annuli/services/improve.py`) and `TitleGenerator` (`annuli/titles/generator.py`) raise `CloudOptInRequired` for a non-local provider without the opt-in; `ollama` counts as local only on a loopback host. A transcript excerpt sent to a provider as a title prompt is redacted with the same secret redactor as the other paths.
- **Prune confinement**: `annuli prune` deletes only regular `.md` export files under the archive root. It refuses paths and symlink targets outside that root, refuses symlinks outright, and refuses control and store files (index, ignored, deleted-session and title-cache files, memories, rules, opencode state, and leftover `wal`/`shm` files), reporting the refusal to stderr.
- **Memory dedupe**: `annuli memory dedupe` is a dry run by default; `--apply` writes changes. It never merges across `kind`, `scope_project`, or `scope_tool`. Undo logs record the store identity, and restore refuses a log from another store.

## Scope

This tool runs **locally** — it reads AI tool config directories on your machine and serves a local web UI. Data leaves the machine only when a provider is used on purpose (see [docs/PRIVACY.md](docs/PRIVACY.md) for the list). The default bind is `127.0.0.1` (see [docs/WEB-UI.md](docs/WEB-UI.md)).

Known limitations:
- The web UI has one shared access token, no user accounts and no TLS. If you expose it, put a reverse proxy with TLS in front.
- The default Docker stack publishes the UI on loopback only, where it asks for no token, and keeps its data in a named volume. The sources overlay mounts your AI tool directories read-only. Before any networked deployment, set `ANNULI_WEB_TOKEN` and put a TLS reverse proxy in front; see [docs/DOCKER.md](docs/DOCKER.md).
