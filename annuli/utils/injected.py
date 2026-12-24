"""Classify injected transcript noise (skills, slash commands, hooks) for display titles."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

_CMD_NAME_RE = re.compile(
    r"<command-name>\s*(.*?)\s*</command-name>", flags=re.DOTALL | re.IGNORECASE
)
_CMD_ARGS_RE = re.compile(
    r"<command-args>\s*(.*?)\s*</command-args>", flags=re.DOTALL | re.IGNORECASE
)
_SKILL_DIR_RE = re.compile(r"^Base directory for this skill:\s*(\S+)", flags=re.IGNORECASE)
_HOOK_FEEDBACK_RE = re.compile(r"^(?:Stop|[A-Za-z][\w-]*) hook feedback:", flags=re.IGNORECASE)
_TOOLU_ECHO_RE = re.compile(
    r"^[0-9a-f]{6,}\s+toolu_[A-Za-z0-9]+\b", flags=re.IGNORECASE | re.DOTALL
)
_AGENTS_HEADER_RE = re.compile(r"^#\s*AGENTS\.md instructions\b", flags=re.IGNORECASE)
_CODEX_WRAP_TAGS = ("environment_context", "user_instructions", "user_action")
# Per tool: the tag holding the human's words, and the blocks the harness adds around it.
_PROMPT_WRAPPERS = {
    "cursor": (
        "user_query",
        (
            "manually_attached_skills",
            "cursor_commands",
            "image_files",
            "timestamp",
            "available_subagent_types",
            "available_subagent_models",
            "dynamic_tools",
            "hooks_context",
        ),
    ),
    "antigravity": ("USER_REQUEST", ("ADDITIONAL_METADATA", "USER_SETTINGS_CHANGE")),
}
# Fixed prompts Cursor sends on its own when a background task or subagent ends.
_CURSOR_AUTO_PROMPT_RE = re.compile(
    r"Briefly inform the user about the task result and perform any follow-up actions "
    r"\(if needed\)\.(?: If there's no follow-ups needed, don't explicitly say that\.)?"
    r"|Perform any necessary follow-up actions in response to the subagent completion above\."
    r".*",
    flags=re.DOTALL,
)


@dataclass(frozen=True)
class DisplayKind:
    kind: str  # "prompt", "event", "slash_prompt"
    label: str = ""
    prompt_title: str = ""


def rule_enabled(noise_rules: Dict[str, Any], key: str, default: bool) -> bool:
    value = noise_rules.get(key)
    if isinstance(value, bool):
        return value
    return default


def _strip_single_wrapper(text: str, tag: str) -> str:
    pattern = re.compile(rf"^<{tag}>\s*(.*)\s*</{tag}>$", flags=re.DOTALL | re.IGNORECASE)
    match = pattern.match((text or "").strip())
    return match.group(1).strip() if match else ""


def _is_only_wrapped_tag(text: str, tag: str) -> bool:
    pattern = re.compile(rf"^<{tag}>\s*.*\s*</{tag}>$", flags=re.DOTALL | re.IGNORECASE)
    return bool(pattern.match((text or "").strip()))


def split_injected(tool: str, text: str) -> tuple[str, str]:
    """Split a user record into the human's words and the harness's wrapper blocks.

    Only complete, known blocks before or after the prompt are moved. Anything else,
    including tags the human typed inside the prompt, stays in the first part.
    """
    spec = _PROMPT_WRAPPERS.get(tool)
    if not spec:
        return text or "", ""
    wrapper, tags = spec
    block = re.compile(rf"\s*<({'|'.join(tags)})>.*?</\1>", flags=re.DOTALL)
    rest = text or ""
    context: list[str] = []
    while match := block.match(rest):
        context.append(match.group(0).strip())
        rest = rest[match.end() :]
    opening, closing = f"<{wrapper}>", f"</{wrapper}>"
    start, end = rest.find(opening), rest.rfind(closing)
    if 0 <= start < end:
        tail = rest[end + len(closing) :]
        context.extend(match.group(0).strip() for match in block.finditer(tail))
        parts = (rest[:start], rest[start + len(opening) : end], block.sub("", tail))
        rest = "\n\n".join(part.strip() for part in parts if part.strip())
    return rest.strip(), "\n\n".join(context)


def human_prompt(tool: str, content: str) -> str:
    """The human's words in a user record; "" when the harness wrote all of it."""
    if tool == "codex" or tool in _PROMPT_WRAPPERS:
        if classify_injected_display(tool, "user", content or "", {}).kind == "event":
            return ""
    return split_injected(tool, content)[0].strip()


def first_words_title(text: str) -> str:
    """Title from a prompt: its first ten words, at most 80 characters."""
    title = " ".join((text or "").split()[:10])
    return title[:77] + "..." if len(title) > 80 else title


def slash_prompt_title(original: str) -> Optional[str]:
    name_match = _CMD_NAME_RE.search(original or "")
    if not name_match:
        return None
    name = name_match.group(1).strip()
    if not name:
        return None
    args_match = _CMD_ARGS_RE.search(original or "")
    args = args_match.group(1).strip() if args_match else ""
    if args:
        return f"{name} {args}".strip()
    return name


def _skill_event_label(original: str) -> str:
    match = _SKILL_DIR_RE.match(original or "")
    if not match:
        return "Skill loaded"
    slug = match.group(1).rstrip("/").rsplit("/", 1)[-1]
    return f"Skill loaded: {slug}"


def _codex_injected_label(original: str) -> str:
    lowered = (original or "").strip().lower()
    for tag in _CODEX_WRAP_TAGS:
        if lowered.startswith(f"<{tag}>"):
            return "System context"
    if _AGENTS_HEADER_RE.match(original or ""):
        return "AGENTS instructions"
    return "System prompt"


def classify_injected_display(
    tool: str,
    role: str,
    original: str,
    noise_rules: Dict[str, Any],
) -> DisplayKind:
    """Table-driven display classification for injected transcript noise."""
    if not rule_enabled(noise_rules, "session_classify_injected_events", True):
        return DisplayKind("prompt")

    text = (original or "").strip()
    if not text:
        return DisplayKind("prompt")

    if role == "user" and tool in _PROMPT_WRAPPERS:
        human, context = split_injected(tool, text)
        if tool == "cursor" and _CURSOR_AUTO_PROMPT_RE.fullmatch(human):
            return DisplayKind("event", label="Task notification")
        if context and not human:
            return DisplayKind("event", label="Attached context")

    slash_title = slash_prompt_title(text)
    if slash_title and role == "user":
        without_cmd = re.sub(
            r"<command-(?:message|name|args)>.*?</command-(?:message|name|args)>",
            "",
            text,
            flags=re.DOTALL | re.IGNORECASE,
        )
        without_cmd = re.sub(r"\s+", " ", without_cmd).strip()
        if not without_cmd:
            return DisplayKind("slash_prompt", prompt_title=slash_title)

    checks: list[tuple[Callable[[], bool], Callable[[], str]]] = [
        (
            lambda: role == "user" and bool(_SKILL_DIR_RE.match(text)),
            lambda: _skill_event_label(text),
        ),
        (
            lambda: role == "user" and bool(_HOOK_FEEDBACK_RE.match(text)),
            lambda: "Hook feedback",
        ),
        (
            lambda: role == "user" and _is_only_wrapped_tag(text, "task-notification"),
            lambda: "Task notification",
        ),
        (
            lambda: role == "user" and bool(_TOOLU_ECHO_RE.match(text)),
            lambda: "Task notification",
        ),
        (
            lambda: _is_only_wrapped_tag(text, "system-reminder"),
            lambda: "System reminder",
        ),
        (
            lambda: any(
                _is_only_wrapped_tag(text, tag)
                for tag in ("local-command-caveat", "local-command-stdout")
            ),
            lambda: "Local command",
        ),
        (
            lambda: (
                tool == "codex"
                and role in {"system", "user"}
                and (
                    # Codex system rows are its system and developer instructions.
                    role == "system"
                    or any(_is_only_wrapped_tag(text, tag) for tag in _CODEX_WRAP_TAGS)
                    or (_AGENTS_HEADER_RE.match(text) and "<instructions>" in text.lower())
                    or (text.startswith("<!-- BEGIN AGENTS") and "<!-- END AGENTS" in text)
                )
            ),
            lambda: _codex_injected_label(text),
        ),
    ]
    for predicate, label_fn in checks:
        if predicate():
            return DisplayKind("event", label=label_fn())
    return DisplayKind("prompt")
