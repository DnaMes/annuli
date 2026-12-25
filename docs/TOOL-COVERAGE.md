# Tool coverage: how well the session page reads

One row per supported tool: what the check is based on, when it was done and what is still wrong.

"Invented fixture" means a made-up session (`scripts/audit_home.py`), not a recording of the tool. "Format
source" names what its file format was checked against: the tool's own source code at the linked version, or,
for closed tools, real files or the readers of other projects. A tool update or a
variant of the tool may store things differently, so if you use one of these tools, please
[open an issue](https://github.com/DnaMes/annuli/issues/new?template=session-looks-wrong.yml) with a small redacted sample when a page
looks wrong.

The thread view, the HTML export, the dark theme and narrow screens (390 and 768 px) were checked on
2026-12-24 with invented fixtures for codex, cursor, antigravity, claude-code and opencode; not every tool
was looked at in every one of them.

All checks ran on Linux. The macOS and Windows storage locations of the real tools are not verified. The
Markdown fixes for lists, headings and emphasis came out of the fixture check and apply to every tool; the
pages of real claude-code, codex, cursor and antigravity sessions were looked at again after the Markdown
fixes on 2026-12-24; opencode and pi were not.

| Tool | Evidence | Date checked | Verdict | Known flaws | Format source |
| --- | --- | --- | --- | --- | --- |
| `claude-code` | real sessions | 2026-12-24 | readable | None seen. | real files |
| `gemini-cli` | invented fixture | 2026-12-24 | readable | Tool cards stand below the text of the same record. Times are shown in UTC. | [chatRecordingTypes.ts](https://github.com/google-gemini/gemini-cli/blob/65067659da/packages/core/src/services/chatRecordingTypes.ts) |
| `codex` | real sessions | 2026-12-24 | readable | Needed the fixes listed for 2.6.0 in the changelog. | real files |
| `cursor` | real sessions | 2026-12-24 | readable | Needed the fixes listed for 2.6.0 in the changelog. | closed source; real files |
| `vscode-copilot` | invented fixture | 2026-12-24 | readable | A tool call whose arguments VS Code did not keep shows only the sentence of the chat. VS Code Insiders, VSCodium and remote windows are not searched. | [objectMutationLog.ts](https://github.com/microsoft/vscode/blob/50f2ece383/src/vs/workbench/contrib/chat/common/model/objectMutationLog.ts), [chatModel.ts](https://github.com/microsoft/vscode/blob/50f2ece383/src/vs/workbench/contrib/chat/common/model/chatModel.ts) |
| `visual-studio-copilot` | invented fixture | 2026-12-24 | readable | The history has only a start and a last-change time, so prompts show none. Tool cards stand below the answer. Chats without a solution are not found. | closed source; third-party readers [rajbos](https://github.com/rajbos/ai-engineering-fluency/blob/main/src/visualstudio.ts), [Modif93](https://github.com/Modif93/copilot-session-browser/blob/HEAD/src/services/visualStudioSessionService.ts) |
| `copilot-cli` | invented fixture | 2026-12-24 | readable | Sub-agent activity is not told apart from the main agent. Times are shown in UTC. | [session-events.ts](https://github.com/github/copilot-sdk/blob/1aa9726261/nodejs/src/generated/session-events.ts), [session-persistence.md](https://github.com/github/copilot-sdk/blob/1aa9726261/docs/features/session-persistence.md) |
| `opencode` | real sessions | 2026-12-24 | readable | Needed the fixes listed for 2.6.0 in the changelog. Text OpenCode adds to a prompt itself is folded as context, checked with the fixture only. | real files |
| `antigravity` | real sessions | 2026-12-24 | readable | Needed the fixes listed for 2.6.0 in the changelog. | real files |
| `aider` | invented fixture | 2026-12-24 | readable | Aider stores only the session start, so prompts show no time. The later lines of a notice with several lines read as answer text. | [io.py](https://github.com/Aider-AI/aider/blob/5dc9490bb3/aider/io.py) |
| `pi` | real sessions | 2026-12-24 | readable | Needed the fixes listed for 2.6.0 in the changelog. | real files |
| `command-code` | real sessions | 2026-12-24 | readable | Checked with one short session only. | real files |
| `hermes` | real sessions open; rendering checked with an invented fixture | 2026-12-24 | readable | A result that reports no outcome has no mark. JSON results show as one line. | [display.py](https://github.com/NousResearch/hermes-agent/blob/b59bd9698d/agent/display.py), [messages.py](https://github.com/NousResearch/hermes-agent/blob/b59bd9698d/persistence/conversation/messages.py); real store |
| `cline` | invented fixture | 2026-12-24 | readable | A result counts as successful unless Cline marks or words it as an error. | [message-state.ts](https://github.com/cline/cline/blob/v3.30.0/src/core/task/message-state.ts), [tools.ts](https://github.com/cline/cline/blob/v3.30.0/src/shared/tools.ts), [messages-contract-v1.md](https://github.com/cline/cline/blob/9989d14/sdk/packages/core/docs/messages-contract-v1.md) |
| `roo-code` | invented fixture | 2026-12-24 | readable | None seen. | [history.ts](https://github.com/RooCodeInc/Roo-Code/blob/b867ec9145/packages/types/src/history.ts), [responses.ts](https://github.com/RooCodeInc/Roo-Code/blob/b867ec9145/src/core/prompts/responses.ts) |
| `kilo-code` | invented fixture | 2026-12-24 | readable | Only the older VS Code task files are read. Current versions keep sessions in a store of their own, which is not imported. | [legacy-types.ts](https://github.com/Kilo-Org/kilocode/blob/078033f/packages/kilo-vscode/src/legacy-migration/sessions/lib/legacy-types.ts) |
| `goose` | invented fixture | 2026-12-24 | readable | None seen. | [message.rs](https://github.com/block/goose/blob/bdaead1/crates/oi-kit-provider-types/src/conversation/message.rs) |
| `crush` | invented fixture | 2026-12-24 | readable | The user's own shell lines show without their exit code. | [content.go](https://github.com/charmbracelet/crush/blob/77a3fdce14/internal/message/content.go) |
| `qwen` | invented fixture | 2026-12-24 | readable | Times are shown in UTC. | [chatRecordingService.ts](https://github.com/QwenLM/qwen-code/blob/6e275ac008/packages/core/src/services/chatRecordingService.ts) |
| `zed` | invented fixture | 2026-12-24 | readable | Zed stores no time per message, so prompts show none. Tool cards stand below the answer. Threads from before the 0.3.0 format are skipped; compressed threads need the optional `zstandard`. | [db.rs](https://github.com/zed-industries/zed/blob/61d40031a8/crates/agent/src/db.rs), [request.rs](https://github.com/zed-industries/zed/blob/61d40031a8/crates/language_model_core/src/request.rs) |
| `factory-droid` | invented fixture | 2026-12-24 | readable | Times are shown in UTC. | closed source; third-party evidence: [agentsview](https://github.com/kenn-io/agentsview/pull/3164), [codesesh](https://github.com/xingkaixin/codesesh/pull/789) |

`warp` and `kimi` are not listed: they have no extractor and only keep old stored rows loadable.
