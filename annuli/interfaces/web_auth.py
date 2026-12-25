"""Access token for the web UI, and the refusal to serve a network without one.

The archive is private. On a loopback bind the UI needs no token; on any other
address it serves only with ``ANNULI_WEB_TOKEN`` (or ``ANNULI_WEB_TOKEN_FILE``)
set, or with ``ANNULI_WEB_INSECURE=1`` from an operator whose own reverse proxy
authenticates every request. A configured token is demanded on loopback as well.

The token travels as ``Authorization: Bearer <token>`` or as the password of
HTTP Basic (any user name), which browsers ask for by themselves.
"""

from __future__ import annotations

import base64
import binascii
import hmac
import logging
import os
from typing import Optional

from flask import Response, request

from .mcp_http import MCPHTTPConfigError, resolve_http_token
from .web_utils import is_loopback_host

logger = logging.getLogger(__name__)

WEB_TOKEN_ENV = "ANNULI_WEB_TOKEN"  # nosec B105 - a variable name
WEB_TOKEN_FILE_ENV = "ANNULI_WEB_TOKEN_FILE"  # nosec B105 - a variable name
WEB_INSECURE_ENV = "ANNULI_WEB_INSECURE"

# Liveness only, no archive data; the container healthcheck calls it.
_TOKEN_FREE_PATHS = frozenset({"/api/health"})


def web_token() -> Optional[str]:
    """The configured token; raises ``ValueError`` for an unusable token file."""
    token_file = (os.environ.get(WEB_TOKEN_FILE_ENV) or "").strip()
    return resolve_http_token(token_file or None, env=WEB_TOKEN_ENV)


def insecure_opt_in() -> bool:
    """Whether the operator vouches for an authenticating proxy in front."""
    raw = (os.environ.get(WEB_INSECURE_ENV) or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def exposure_error(host: str, debug: bool = False) -> Optional[str]:
    """Why the UI must not be served on ``host``; ``None`` when it may be."""
    try:
        token = web_token()
    except MCPHTTPConfigError as exc:
        return str(exc)
    if is_loopback_host(host):
        return None
    if debug:
        return f"refusing debug mode on non-loopback host {host!r}: the debugger can run code"
    if token or insecure_opt_in():
        return None
    return (
        f"refusing to serve the web UI on non-loopback host {host!r} without an access "
        f"token: set {WEB_TOKEN_ENV} or {WEB_TOKEN_FILE_ENV}, or set {WEB_INSECURE_ENV}=1 "
        "if your own reverse proxy authenticates every request"
    )


def _served_host(bind_host: str) -> str:
    """Address this process answers on, also under gunicorn.

    ``ANNULI_WEB_HOST`` comes before the socket address because a container
    always listens on ``0.0.0.0``; there it names the published address.
    """
    environ = request.environ
    # ProxyFix replaces SERVER_NAME with the forwarded host and keeps the original.
    original = environ.get("werkzeug.proxy_fix.orig") or environ
    return (
        bind_host
        or (os.environ.get("ANNULI_WEB_HOST") or "").strip()
        or str(original.get("SERVER_NAME") or "")
    )


def _presented_token() -> str:
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    value = value.strip()
    if scheme.lower() == "bearer":
        return value
    if scheme.lower() == "basic":
        try:
            decoded = base64.b64decode(value, validate=True).decode("utf-8")
        except (binascii.Error, ValueError):
            return ""
        return decoded.partition(":")[2]
    return ""


def reject_unauthenticated(bind_host: str) -> Optional[Response]:
    """Response for a request that must not reach a route, else ``None``."""
    error = exposure_error(_served_host(bind_host))
    if error is not None:
        logger.error("%s", error)
        return Response(f"{error}\n", status=503, mimetype="text/plain")
    token = web_token()
    if token is None or request.path in _TOKEN_FREE_PATHS:
        return None
    if hmac.compare_digest(_presented_token().encode("utf-8"), token.encode("utf-8")):
        return None
    response = Response("Access token required.\n", status=401, mimetype="text/plain")
    response.headers["WWW-Authenticate"] = 'Basic realm="annuli", charset="UTF-8"'
    return response
