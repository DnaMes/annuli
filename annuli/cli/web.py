"""``annuli-web`` entry point — serve the Annuli web UI.

This is a thin CLI wrapper around :func:`annuli.interfaces.web.start_web_ui`. It is
intended for local/dev use; in production the app is served by gunicorn
(``annuli.interfaces.web:app``) — see the Dockerfile.
"""

from __future__ import annotations

import argparse
import os
import sys


def _is_loopback_bind(host: str) -> bool:
    """Whether a bind host only accepts connections from this machine."""
    from annuli.interfaces.web_utils import is_loopback_host

    return is_loopback_host(host)


def warn_if_exposed_without_origin_config(host: str) -> None:
    """Warn when ``ANNULI_WEB_INSECURE=1`` serves a network with nothing in front.

    The operator vouched for an authenticating proxy; without
    ``ANNULI_PUBLIC_ORIGINS`` or ``ANNULI_ALLOWED_HOSTS`` (#193) there is no sign
    of one. Goes to stderr so it is visible even when logging is unconfigured.
    """
    if _is_loopback_bind(host):
        return
    if any(
        os.environ.get(name, "").strip()
        for name in (
            "ANNULI_WEB_TOKEN",
            "ANNULI_WEB_TOKEN_FILE",
            "ANNULI_PUBLIC_ORIGINS",
            "ANNULI_ALLOWED_HOSTS",
        )
    ):
        return
    print(
        f"WARNING: annuli-web serves non-loopback host {host!r} without authentication "
        "(ANNULI_WEB_INSECURE=1) and no origin hardening is configured: the UI (including "
        "state-changing endpoints) is open to every machine that reaches it unless your "
        "proxy authenticates. Set ANNULI_WEB_TOKEN, or ANNULI_PUBLIC_ORIGINS (behind a "
        "reverse proxy with TRUSTED_PROXY=1) or ANNULI_ALLOWED_HOSTS.",
        file=sys.stderr,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="annuli-web",
        description="Serve the Annuli web UI (Flask dev server). For production use gunicorn.",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("ANNULI_WEB_HOST", "127.0.0.1"),
        help="Bind host (default 127.0.0.1, or $ANNULI_WEB_HOST). Any other address needs "
        "$ANNULI_WEB_TOKEN.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("ANNULI_WEB_PORT", "5000")),
        help="Bind port (default 5000, or $ANNULI_WEB_PORT).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        default=os.environ.get("ANNULI_WEB_DEBUG", "").lower() == "true",
        help="Run Flask in debug mode (or set $ANNULI_WEB_DEBUG=true).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    from annuli.utils.console import make_console_safe

    make_console_safe()
    args = build_parser().parse_args(argv)
    # Imported lazily so `--help` doesn't pay the heavy web.py import cost.
    from annuli.interfaces.web_auth import exposure_error

    if (error := exposure_error(args.host, args.debug)) is not None:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    warn_if_exposed_without_origin_config(args.host)
    from annuli.interfaces.web import start_web_ui

    start_web_ui(port=args.port, host=args.host, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
