"""The HTML allowlist shared by the web UI and the standalone HTML export (#169).

One allowlist, one sanitiser: the export renders full Markdown now, so it needs
the same protection the web view has, and two copies of a security list drift.
"""

from __future__ import annotations

import re
from typing import Optional

import nh3

SANITIZE_TAGS = {
    "p",
    "br",
    "strong",
    "em",
    "u",
    "code",
    "pre",
    "a",
    "ul",
    "ol",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "blockquote",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
    "hr",
    "div",
    "span",
    # Used by tool-call / thinking collapsible blocks generated internally
    "details",
    "summary",
}

SANITIZE_ATTRS = {
    "a": {"href", "title"},
    "code": {"class"},
    "pre": {"class"},
    "span": {"class"},
    "div": {"class"},
    "details": {"class"},
    "summary": {"class"},
}

SANITIZE_URL_SCHEMES = {"http", "https", "mailto"}


# Classes the renderers emit into message HTML. Anything else, above all layout utilities such as
# ``fixed inset-0``, would let message text cover or imitate the interface around it.
_CLASS_RE = re.compile(
    r"(?:language|action|importance|status|cmd|diff|think|thinking|tool)-[\w+#.-]{1,40}"
    r"|group|truncate|opacity-75"
)


def _filter_attribute(_tag: str, name: str, value: str) -> Optional[str]:
    if name != "class":
        return value
    return " ".join(c for c in value.split() if _CLASS_RE.fullmatch(c)) or None


def sanitize_html(rendered_html: str) -> str:
    """Strip everything outside the allowlist (scripts, handlers, odd schemes)."""
    return nh3.clean(
        rendered_html or "",
        tags=SANITIZE_TAGS,
        attributes=SANITIZE_ATTRS,
        attribute_filter=_filter_attribute,
        url_schemes=SANITIZE_URL_SCHEMES,
        strip_comments=True,
        link_rel=None,
    )
