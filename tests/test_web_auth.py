"""The web UI serves a network only with a token or an explicit opt-out."""

from __future__ import annotations

import pytest

from annuli.cli import web as web_cli
from annuli.interfaces import web
from annuli.interfaces.live_probe import build_basic_auth_header

TOKEN = "t0ken-for-tests"


@pytest.fixture
def client(monkeypatch):
    for name in ("TOKEN", "TOKEN_FILE", "INSECURE", "HOST"):
        monkeypatch.delenv(f"ANNULI_WEB_{name}", raising=False)
    monkeypatch.setattr(web, "_BIND_HOST", "")
    return web.app.test_client()


def test_loopback_needs_no_token(client):
    assert client.get("/help").status_code == 200


@pytest.mark.parametrize("path", ["/", "/help", "/api/health", "/api/v1/sessions", "/api/metrics"])
def test_exposed_app_without_token_serves_nothing(client, monkeypatch, path):
    monkeypatch.setenv("ANNULI_WEB_HOST", "0.0.0.0")
    response = client.get(path)
    assert response.status_code == 503
    assert b"ANNULI_WEB_TOKEN" in response.data


def test_socket_address_counts_under_a_plain_wsgi_server(client):
    exposed = {"SERVER_NAME": "0.0.0.0", "HTTP_HOST": "localhost"}
    assert client.get("/help", environ_overrides=exposed).status_code == 503
    behind_proxy = {
        "SERVER_NAME": "localhost",
        "werkzeug.proxy_fix.orig": {"SERVER_NAME": "0.0.0.0"},
    }
    assert client.get("/help", environ_overrides=behind_proxy).status_code == 503


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0"])
def test_token_is_required_everywhere_but_health(client, monkeypatch, host):
    monkeypatch.setenv("ANNULI_WEB_HOST", host)
    monkeypatch.setenv("ANNULI_WEB_TOKEN", TOKEN)
    assert client.get("/api/health").status_code == 200
    for path in ("/", "/api/v1/sessions", "/static/none", "/api/metrics", "/api/ready"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.headers["WWW-Authenticate"].startswith("Basic ")
    assert client.post("/api/clear-cache").status_code == 401


@pytest.mark.parametrize(
    ("header", "status"),
    [
        (f"Bearer {TOKEN}", 200),
        (build_basic_auth_header("anyone", TOKEN), 200),
        ("Bearer wrong", 401),
        ("Bearer ", 401),
        (build_basic_auth_header(TOKEN, ""), 401),
        ("Basic not-base64!", 401),
        ("Basic /w==", 401),
        ("Bearer t\u00f6ken", 401),
    ],
)
def test_token_forms(client, monkeypatch, header, status):
    monkeypatch.setenv("ANNULI_WEB_TOKEN", TOKEN)
    assert client.get("/help", headers={"Authorization": header}).status_code == status


def test_token_file_fails_closed(client, monkeypatch, tmp_path):
    token_file = tmp_path / "token"
    monkeypatch.setenv("ANNULI_WEB_TOKEN_FILE", str(token_file))
    assert client.get("/help").status_code == 503
    token_file.write_text(f"{TOKEN}\n")
    assert client.get("/help").status_code == 401
    headers = {"Authorization": f"Bearer {TOKEN}"}
    assert client.get("/help", headers=headers).status_code == 200


def test_insecure_opt_out(client, monkeypatch):
    monkeypatch.setenv("ANNULI_WEB_HOST", "0.0.0.0")
    monkeypatch.setenv("ANNULI_WEB_INSECURE", "0")
    assert client.get("/help").status_code == 503
    monkeypatch.setenv("ANNULI_WEB_INSECURE", "1")
    assert client.get("/help").status_code == 200


def test_cli_refuses_an_exposed_bind(client, monkeypatch, capsys):
    started: list[dict] = []
    monkeypatch.setattr(web.app, "run", lambda **kwargs: started.append(kwargs))
    assert web_cli.main(["--host", "0.0.0.0", "--port", "5160"]) == 2
    assert "ANNULI_WEB_TOKEN" in capsys.readouterr().err
    with pytest.raises(ValueError, match="ANNULI_WEB_TOKEN"):
        web.start_web_ui(port=5160, host="192.0.2.1")
    assert started == []

    monkeypatch.setenv("ANNULI_WEB_TOKEN", TOKEN)
    assert web_cli.main(["--host", "0.0.0.0", "--port", "5160"]) == 0
    assert len(started) == 1
    # The interactive debugger runs code, so a token is not enough for it.
    assert web_cli.main(["--host", "0.0.0.0", "--port", "5160", "--debug"]) == 2
    assert len(started) == 1
