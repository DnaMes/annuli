# Product text / Produkttext

Copy for listings, the erdlabs.com page, release notes and posts. English first, German
below. Facts only; every claim is backed by the README or the code. Update it with the
README when a fact changes (tool count, install path, PyPI).

## English

**Name:** Annuli

**Tagline (≤ 80 chars):**
Every AI coding session you ever had, in one local archive you can search.

**Short (one sentence):**
Annuli collects the session histories of Claude Code, Codex, Gemini CLI, Cursor and 17
more AI coding tools into one local SQLite archive with a web UI, CLI and MCP server.

**Medium (listing, ~70 words):**
You solved it before, but in which tool and which project? Annuli reads the session
histories that 21 AI coding tools already write to disk, keeps them in one SQLite archive
under `~/.annuli`, and makes every prompt, answer and code block searchable: in a local
web UI, on the command line, or from inside an agent over MCP. Sessions survive when a
tool rotates its own files. Local by default, MIT.

**Long (product page):**
AI coding tools each keep their own history, in their own format, in their own folder.
Some rotate it away after a few weeks. Annuli reads those folders (it never writes into
them), normalises every transcript and keeps it in one SQLite archive on your machine.

Full-text search runs over every message, keyword first, with optional semantic search.
A hit opens the session at that exact message. From a session you can resume it in its
own tool or hand its context to another one. A shared memory store holds facts,
decisions and lessons that any of your agents can write and recall later, each linked to
the session it came from. The same archive is available to agents through an MCP server,
so Claude Code or Codex can look up how a problem was solved last time.

Everything runs locally. Annuli sends session text to a provider only when you run one
of its optional AI commands with a cloud provider and confirm it with `--allow-cloud`. An
agent that searches the archive over MCP hands what it reads to its own model provider.

**Facts block:**
- Tools: Claude Code, Codex, Gemini CLI, Cursor, GitHub Copilot (VS Code, Visual Studio,
  CLI), OpenCode, Antigravity, Aider, Pi, Cline, Roo Code, Kilo Code, Goose, Crush, Qwen
  Code, Zed, Factory Droid, Command Code, Hermes (21)
- Platforms: Linux, macOS, Windows (CI smoke test on all three, Python 3.11-3.14)
- Install: `pipx install annuli` ([PyPI](https://pypi.org/project/annuli/))
- Interfaces: web UI (`annuli-web`), CLI (`annuli`), MCP server (`annuli-mcp`)
- Storage: SQLite under `~/.annuli`; Markdown export
- Licence: MIT

## Deutsch

**Tagline:**
Jede KI-Coding-Sitzung, die du je hattest, in einem lokalen, durchsuchbaren Archiv.

**Kurz:**
Annuli sammelt die Sitzungsverläufe von Claude Code, Codex, Gemini CLI, Cursor und 17
weiteren KI-Coding-Werkzeugen in einem lokalen SQLite-Archiv, mit Web-Oberfläche, CLI und
MCP-Server.

**Mittel:**
Das Problem war schon einmal gelöst, aber in welchem Werkzeug und in welchem Projekt?
Annuli liest die Verläufe, die 21 KI-Coding-Werkzeuge ohnehin auf die Platte schreiben,
legt sie in einem SQLite-Archiv unter `~/.annuli` ab und macht jeden Prompt, jede Antwort
und jeden Codeblock durchsuchbar: in einer lokalen Web-Oberfläche, auf der Kommandozeile
oder per MCP direkt aus einem Agenten heraus. Sitzungen bleiben erhalten, auch wenn ein
Werkzeug seine eigenen Dateien aufräumt. Lokal, MIT-lizenziert.

**Lang:**
Jedes KI-Coding-Werkzeug führt seinen eigenen Verlauf, in eigenem Format und eigenem
Ordner, und manche löschen ihn nach einigen Wochen. Annuli liest diese Ordner, ohne in sie
zu schreiben, vereinheitlicht die Transkripte und hält sie in einem SQLite-Archiv auf dem
eigenen Rechner.

Die Volltextsuche läuft über jede einzelne Nachricht, optional ergänzt um semantische
Suche, und ein Treffer öffnet die Sitzung genau an dieser Stelle. Von dort lässt sich die
Sitzung im ursprünglichen Werkzeug fortsetzen oder ihr Kontext an ein anderes übergeben.
Ein gemeinsamer Speicher hält Fakten, Entscheidungen und Lektionen fest, die alle Agenten
schreiben und später abrufen können, jeweils mit Verweis auf die Sitzung, aus der sie
stammen. Über den MCP-Server steht dasselbe Archiv auch Agenten zur Verfügung.

Alles läuft lokal. Annuli selbst schickt Sitzungstext nur dann an einen Anbieter, wenn
einer der optionalen KI-Befehle mit einem Cloud-Anbieter aufgerufen und mit
`--allow-cloud` bestätigt wird. Ein Agent, der das Archiv per MCP durchsucht, gibt das
Gelesene an seinen eigenen Modellanbieter weiter.

## Launch drafts (the maintainer posts these, not an agent)

**Show HN title:**
Show HN: Annuli – search every Claude Code, Codex and Cursor session you ever had

**Show HN text:**
I use several AI coding tools side by side, and I kept losing track of where I had solved
something. Each tool keeps its own history in its own format, and some delete it after a
while. Annuli reads those histories (21 tools so far), keeps them in one SQLite archive
on your machine, and gives you search over every message, a small web UI, and an MCP
server so the agents can search it too. There is also a shared memory store the agents
can write facts and decisions into. It is Python, MIT, runs locally, and installs with
`pipx install annuli`. Feedback on missing tools or formats is very welcome.

**Reddit (r/ClaudeAI, r/ChatGPTCoding) title:**
I built a local archive that searches all my Claude Code, Codex and Cursor sessions at once

**awesome-list entry (awesome-claude-code, awesome-mcp-servers):**
[Annuli](https://github.com/DnaMes/annuli) - Local archive and search for the session
histories of Claude Code, Codex, Gemini CLI, Cursor and 17 more tools; web UI, CLI and MCP
server.
