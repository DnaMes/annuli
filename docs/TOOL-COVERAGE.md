# Tool coverage: how well the session page reads

One row per supported tool: what the check is based on, when it was done and what is still wrong.

"Invented fixture" means a made-up session written in the file format as the maintainers read the tool's
storage (`scripts/audit_home.py`, after the extractor tests), not a recording of the tool. A tool update or a
variant of the tool may store things differently, so if you use one of these tools, please
[open an issue](https://github.com/DnaMes/annuli/issues/new?template=session-looks-wrong.yml) with a small redacted sample when a page
looks wrong.

All checks ran on Linux. The macOS and Windows storage locations of the real tools are not verified. The
Markdown fixes for lists, headings and emphasis came out of the fixture check and apply to every tool; the
pages from real sessions were looked at before those fixes, not again after them.

| Tool | Evidence | Date checked | Verdict | Known flaws |
| --- | --- | --- | --- | --- |
| `claude-code` | real sessions | 2026-12-24 | readable | None seen. |
| `gemini-cli` | invented fixture | 2026-12-24 | readable | The folded thinking block shows the `**` around its subject. |
| `codex` | real sessions | 2026-12-24 | readable | Needed the fixes under "Unreleased" in the changelog. |
| `cursor` | real sessions | 2026-12-24 | readable | Needed the fixes under "Unreleased" in the changelog. |
| `vscode-copilot` | invented fixture | 2026-12-24 | readable with flaws | Only the text of an answer is imported: tool calls and thinking are missing. |
| `visual-studio-copilot` | invented fixture | 2026-12-24 | readable with flaws | The history has no per-message times: every message shows the session start, and the duration runs to the file's last change. |
| `copilot-cli` | invented fixture | 2026-12-24 | readable with flaws | Tool calls show without their output; thinking is not imported. |
| `opencode` | real sessions | 2026-12-24 | readable | Needed the fixes under "Unreleased" in the changelog. |
| `antigravity` | real sessions | 2026-12-24 | readable | Needed the fixes under "Unreleased" in the changelog. |
| `aider` | invented fixture | 2026-12-24 | readable | Aider's `>` lines show as "Tool result" cards without a tool name; all messages carry the session start time. |
| `pi` | real sessions | 2026-12-24 | readable | Needed the fixes under "Unreleased" in the changelog. |
| `command-code` | real sessions | 2026-12-24 | readable | Checked with one short session only. |
| `hermes` | real sessions open; rendering checked with an invented fixture | 2026-12-24 | readable | A tool output that contains "error" or "failed" is marked as failed. |
| `cline` | invented fixture | 2026-12-24 | readable with flaws | Tasks have no project; tool calls carry no success mark; if you typed text in the same turn as a tool result, the result is not imported. |
| `roo-code` | invented fixture | 2026-12-24 | readable | Tool calls carry no success mark; if you typed text in the same turn as a tool result, the result is not imported. |
| `kilo-code` | invented fixture | 2026-12-24 | readable | Tool calls carry no success mark; if you typed text in the same turn as a tool result, the result is not imported. |
| `goose` | invented fixture | 2026-12-24 | readable | Tool calls carry no success mark. |
| `crush` | invented fixture | 2026-12-24 | readable | Tool calls carry no success mark. |
| `qwen` | invented fixture | 2026-12-24 | readable | Tool calls carry no success mark. |
| `zed` | invented fixture | 2026-12-24 | readable | Tool calls carry no success mark; all messages carry the same time. |
| `factory-droid` | invented fixture | 2026-12-24 | readable | Tool calls carry no success mark. |

One more flaw is not tied to a single tool. For sources that write tool calls into the message text
(Cline, Roo Code, Kilo Code, Goose, Crush, Qwen, Zed, Factory Droid, Hermes and others), answer text that
follows a tool call inside the same stored message ends up inside the folded call card instead of on the page.

`warp` and `kimi` are not listed: they have no extractor and only keep old stored rows loadable.
