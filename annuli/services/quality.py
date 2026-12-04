"""Post-capture session quality profiles (#153).

Capture retains every successfully decoded session (including one-message,
one-prompt human, subagent, and metadata-only sessions) in the archive.
Quality filtering is applied *after* capture as a reversible, named view
profile (``all``, ``relaxed``, ``strict``).
"""

from __future__ import annotations

import logging
import os
from typing import Any, Iterable, Optional

from annuli.core.models import AUTOMATED_ORIGINS, UnifiedSession

logger = logging.getLogger(__name__)

QUALITY_PROFILES = ("all", "relaxed", "strict")
DEFAULT_QUALITY_PROFILE = "relaxed"


def resolve_quality_profile(profile: Optional[str] = None) -> str:
    """Resolve the active quality view profile name.

    Precedence:
    1. Explicit ``profile`` argument (e.g. CLI ``--profile`` or web ``?profile=``).
    2. ``ANNULI_VIEW_PROFILE`` environment variable.
    3. ``ANNULI_IMPORT_PROFILE`` environment variable (compatibility alias).
    4. ``"relaxed"`` default.

    Unknown values fall back to ``"relaxed"`` so invalid configuration never
    hides the whole archive or breaks existing callers.
    """
    raw = (
        profile
        if profile is not None and str(profile).strip()
        else (
            os.environ.get("ANNULI_VIEW_PROFILE", "").strip()
            or os.environ.get("ANNULI_IMPORT_PROFILE", "").strip()
        )
    )
    normalized = str(raw or "").strip().lower()
    if normalized in QUALITY_PROFILES:
        return normalized
    return DEFAULT_QUALITY_PROFILE


def _default_relaxed_thresholds() -> tuple[int, int, int]:
    from annuli.extractors.base import BaseExtractor

    return (
        BaseExtractor.MIN_MESSAGES,
        BaseExtractor.MIN_CONTENT_SIZE,
        BaseExtractor.MIN_USER_PROMPTS,
    )


def thresholds_for_profile(
    profile: Optional[str] = None,
    *,
    base_min_messages: Optional[int] = None,
    base_min_content: Optional[int] = None,
    base_min_prompts: Optional[int] = None,
) -> tuple[int, int, int]:
    """Return ``(min_messages, min_content_size, min_user_prompts)`` for ``profile``."""
    resolved = resolve_quality_profile(profile)
    if resolved == "all":
        return (0, 0, 0)
    if resolved == "strict":
        min_messages, min_content, min_prompts = (3, 2048, 5)
    else:
        if base_min_messages is None or base_min_content is None or base_min_prompts is None:
            d_msg, d_content, d_prompts = _default_relaxed_thresholds()
        else:
            d_msg, d_content, d_prompts = (
                base_min_messages,
                base_min_content,
                base_min_prompts,
            )
        min_messages = d_msg if base_min_messages is None else base_min_messages
        min_content = d_content if base_min_content is None else base_min_content
        min_prompts = d_prompts if base_min_prompts is None else base_min_prompts

    override = os.environ.get("ANNULI_MIN_USER_PROMPTS", "").strip()
    if override:
        try:
            min_prompts = max(0, int(override))
        except ValueError:
            logger.warning("Ignoring invalid ANNULI_MIN_USER_PROMPTS=%r", override)
    return (min_messages, min_content, min_prompts)


def _session_metrics(session_or_entry: Any) -> tuple[str, int, int, int]:
    """Extract ``(origin, message_count, user_prompt_count, content_size)``."""
    if isinstance(session_or_entry, UnifiedSession):
        origin = str(session_or_entry.origin or "unknown")
        message_count = len(session_or_entry.messages)
        user_prompt_count = session_or_entry.user_prompt_count
        content_size = sum(len(msg.content or "") for msg in session_or_entry.messages)
        return origin, message_count, user_prompt_count, content_size

    origin = str(session_or_entry.get("origin") or "unknown")
    message_count = int(session_or_entry.get("messages") or 0)
    raw_prompts = session_or_entry.get("prompts")
    user_prompt_count = int(raw_prompts) if raw_prompts is not None else message_count
    raw_content_size = session_or_entry.get("content_size")
    if raw_content_size is not None:
        content_size = int(raw_content_size)
    else:
        content_size = len(
            (session_or_entry.get("search_text") or session_or_entry.get("prompt_outline") or "")
        )
    return origin, message_count, user_prompt_count, content_size


def evaluate_session_quality(
    session_or_entry: Any,
    *,
    profile: Optional[str] = None,
    base_min_messages: Optional[int] = None,
    base_min_content: Optional[int] = None,
    base_min_prompts: Optional[int] = None,
    automated_bypasses_prompt_floor: bool = True,
) -> Optional[str]:
    """Return ``None`` if ``session_or_entry`` passes ``profile``, else a filter reason.

    Reasons match the existing vocabulary: ``"too_few_user_prompts"`` or
    ``"too_little_content"``. Under ``profile="all"``, every session passes.
    """
    resolved = resolve_quality_profile(profile)
    if resolved == "all":
        return None

    min_messages, min_content, min_prompts = thresholds_for_profile(
        resolved,
        base_min_messages=base_min_messages,
        base_min_content=base_min_content,
        base_min_prompts=base_min_prompts,
    )
    origin, message_count, user_prompt_count, content_size = _session_metrics(session_or_entry)

    if user_prompt_count < min_prompts:
        if not (origin in AUTOMATED_ORIGINS and automated_bypasses_prompt_floor):
            return "too_few_user_prompts"

    if message_count >= min_messages or content_size >= min_content:
        return None
    return "too_little_content"


def filter_sessions_by_quality(
    sessions: Iterable[Any],
    *,
    profile: Optional[str] = None,
    base_min_messages: Optional[int] = None,
    base_min_content: Optional[int] = None,
    base_min_prompts: Optional[int] = None,
    automated_bypasses_prompt_floor: bool = True,
) -> tuple[list[Any], dict[str, int]]:
    """Filter ``sessions`` post-capture using ``profile``.

    Returns ``(kept_sessions, filtered_counts_by_reason)``.
    """
    items = list(sessions)
    resolved = resolve_quality_profile(profile)
    if resolved == "all":
        return items, {}

    kept: list[Any] = []
    counts: dict[str, int] = {}
    for session in items:
        reason = evaluate_session_quality(
            session,
            profile=resolved,
            base_min_messages=base_min_messages,
            base_min_content=base_min_content,
            base_min_prompts=base_min_prompts,
            automated_bypasses_prompt_floor=automated_bypasses_prompt_floor,
        )
        if reason is None:
            kept.append(session)
        else:
            counts[reason] = counts.get(reason, 0) + 1
    return kept, counts
