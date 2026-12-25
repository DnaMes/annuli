# SPDX-License-Identifier: MIT
"""The thread view opens for real thread ids and reads like the session page (#224)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from annuli.core.models import Role, Tool, UnifiedMessage, UnifiedSession
from annuli.interfaces import web
from annuli.utils.paths import make_thread_id
from annuli.utils.security import validate_thread_id

_THREAD = make_thread_id(project_path="/repo/demo")
_PROMPT = (
    "<manually_attached_skills>\nSkill: demo.\n</manually_attached_skills>\n"
    "<timestamp>Thursday, Oct 1, 2026, 9:15 AM (UTC+2)</timestamp>\n"
    "<user_query>\nplease fix the login form\n</user_query>"
)
_AUTO = (
    "<user_query>Briefly inform the user about the task result and perform any follow-up "
    "actions (if needed).</user_query>"
)


def _session() -> UnifiedSession:
    naive = datetime(2026, 10, 1, 9, 15)
    aware = datetime(2026, 10, 1, 9, 16, tzinfo=timezone.utc)  # sources mix both
    return UnifiedSession(
        tool=Tool.CURSOR,
        session_id="cursor-0001",
        created_at=naive,
        last_updated=naive,
        thread_id=_THREAD,
        messages=[
            UnifiedMessage(role=Role.USER, content=_PROMPT, timestamp=naive),
            UnifiedMessage(role=Role.ASSISTANT, content="Fixed.", timestamp=aware),
            UnifiedMessage(role=Role.USER, content=_AUTO, timestamp=aware),
        ],
    )


@pytest.fixture
def client(monkeypatch):
    entry = {"id": "cursor-0001", "tool": "cursor", "thread_id": _THREAD, "created": "2026-10-01"}
    monkeypatch.setattr(web, "load_index", lambda: {"sessions": [entry]})
    monkeypatch.setattr(web, "load_sessions_for_tool", lambda _tool=None: [_session()])
    with web.app.test_client() as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("thread_id", "valid"),
    [
        (_THREAD, True),
        ("session:audit-cursor", True),
        ("session:visual-studi", True),
        ("thread-main", True),
        ("bad;id", False),
        ("project:abc 123/unsafe", False),
        ("other:abc", False),
        ("", False),
    ],
)
def test_thread_ids_as_they_are_written_are_valid(thread_id, valid):
    assert validate_thread_id(thread_id) is valid


def test_thread_page_opens_and_folds_the_wrappers(client):
    response = client.get(f"/thread/{_THREAD}")
    assert response.status_code == 200
    page = response.get_data(as_text=True)

    outline = page.split('class="toc-item-text">')[1].split("<")[0]
    assert outline == "please fix the login form"
    assert page.count("p-4 user-card") == 1  # the automatic follow-up is not a prompt
    prompt_card = page.split("p-4 user-card")[1].split("tmsg-1")[0]
    assert prompt_card.index("please fix the login form") < prompt_card.index("Attached context")
    assert "&lt;user_query&gt;" not in prompt_card.split("<details")[0]
    assert "Task notification" in page


def test_thread_api_returns_the_prompt_without_wrappers(client):
    payload = client.get(f"/api/v1/threads/{_THREAD}").get_json()

    assert payload["toc_items"] == [
        {"index": 0, "text": "please fix the login form", "time": "09:15", "role": "user"}
    ]
    assert payload["messages"][0]["raw_content"] == "please fix the login form"
    assert [m["role"] for m in payload["messages"]] == ["user", "assistant", "user"]
