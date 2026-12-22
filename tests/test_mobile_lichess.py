"""Lichess on the phone (mobile_lichess.py) on a throwaway database: the card's words for each state (not connected, waiting,
connected, puzzles only), connecting in the browser (a fake sign-in), the answer that comes back, stopping and disconnecting.
No browser and no network: the sign-in, the revoke and the phone's keystore are stood in for."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable

import pytest

from blunderprint import db, lichess, mobile_lichess, secret, sync

NOT_CONNECTED = ("Not connected. Puzzles still work, but results stay in this app. Playing games needs a connection.")


class FakeStore:
    """Stands in for the phone's keystore: the secrets are kept in a dict."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def set_password(self, service: str, name: str, text: str) -> None:
        self.values[name] = text

    def get_password(self, service: str, name: str) -> str | None:
        return self.values.get(name)


class FakeLogin:
    """A sign-in that doesn't open a browser: the answer is what the test says."""

    def __init__(self, answered: bool = True, error: str = "") -> None:
        self.url = "https://lichess.example/oauth?state=test"
        self.answered = answered
        self.error = error

    def wait(self, timeout: float = 600, cancelled: Callable[[], bool] = lambda: False) -> bool:
        return self.answered

    def finish(self) -> tuple[str, str, int | None]:
        if self.error:
            raise lichess.LichessError(self.error)
        return "lip_token", "Tester", None


class FakeApi:
    """Stands in for the network side of lichess.py: the browser sign-in and the revoke."""

    def __init__(self, login: FakeLogin) -> None:
        self.login = login
        self.revoked: list[sqlite3.Connection] = []

    def Login(self) -> FakeLogin:
        return self.login

    def disconnect(self, con: sqlite3.Connection) -> None:
        self.revoked.append(con)
        lichess.forget(con)


def call(fn: Callable[..., str], *args: object) -> dict:
    return json.loads(fn(*args))


@pytest.fixture(autouse=True)
def keystore(monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    store = FakeStore()
    monkeypatch.setattr(secret, "_store", store)
    return store


@pytest.fixture(autouse=True)
def no_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mobile_lichess, "_attempt", None)


def use_api(monkeypatch: pytest.MonkeyPatch, login: FakeLogin | None = None) -> FakeApi:
    api = FakeApi(login or FakeLogin())
    monkeypatch.setattr(mobile_lichess, "_api", api)
    return api


def run_in_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """The browser's answer is handled at once (the thread is run directly)."""
    monkeypatch.setattr(mobile_lichess, "_spawn", lambda fn, *args: fn(*args))


def run_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The browser's answer is never handled: the sign-in stays waiting."""
    monkeypatch.setattr(mobile_lichess, "_spawn", lambda fn, *args: None)


def test_not_connected_offers_connect(con):
    assert call(mobile_lichess.lichess_settings) == {
        "title": "Lichess", "text": NOT_CONNECTED, "connected": False, "can_play": False, "waiting": False,
        "buttons": [{"id": "connect", "label": "Connect Lichess"}]}


def test_connect_gives_the_page_and_waits_until_stopped(con, monkeypatch):
    use_api(monkeypatch)
    run_nothing(monkeypatch)
    assert call(mobile_lichess.lichess_connect) == {"url": "https://lichess.example/oauth?state=test"}
    s = call(mobile_lichess.lichess_settings)
    assert s["waiting"] is True
    assert s["text"] == "Waiting for you to approve the connection on lichess.org in your browser…"
    assert s["buttons"] == [{"id": "stop", "label": "Stop waiting"}]
    assert call(mobile_lichess.lichess_poll)["done"] is False
    assert call(mobile_lichess.lichess_stop)["waiting"] is False
    poll = call(mobile_lichess.lichess_poll)
    assert poll["done"] is True and poll["error"] == ""
    assert poll["text"] == NOT_CONNECTED


def test_a_finished_sign_in_saves_the_token_on_the_phone(con, monkeypatch, keystore):
    use_api(monkeypatch)
    run_in_place(monkeypatch)
    call(mobile_lichess.lichess_connect)
    poll = call(mobile_lichess.lichess_poll)
    assert poll["done"] is True and poll["error"] == ""
    assert poll["connected"] is True and poll["can_play"] is True
    assert poll["text"] == "Connected as Tester."
    assert poll["buttons"] == [{"id": "disconnect", "label": "Disconnect"}]
    assert db.get("lichess_token", con).startswith("keyring:")
    assert "lip_token" in keystore.values.values()
    assert "lichess_token" not in sync.SYNCED_SETTINGS and "lichess_scopes" not in sync.SYNCED_SETTINGS


def test_a_refused_sign_in_says_why(con, monkeypatch):
    use_api(monkeypatch, FakeLogin(error="You didn't allow the connection on Lichess."))
    run_in_place(monkeypatch)
    call(mobile_lichess.lichess_connect)
    poll = call(mobile_lichess.lichess_poll)
    assert poll["done"] is True
    assert poll["error"] == "You didn't allow the connection on Lichess."
    assert poll["connected"] is False
    assert poll["text"] == "You didn't allow the connection on Lichess.\n" + NOT_CONNECTED


def test_no_answer_from_lichess_says_to_try_again(con, monkeypatch):
    use_api(monkeypatch, FakeLogin(answered=False))
    run_in_place(monkeypatch)
    call(mobile_lichess.lichess_connect)
    assert call(mobile_lichess.lichess_poll)["error"] == "No answer from Lichess. Press Connect to try again."


def test_a_connection_that_can_play(con):
    lichess.save_token(con, "lip_token", "Tester", None)
    s = call(mobile_lichess.lichess_settings)
    assert s["connected"] is True and s["can_play"] is True
    assert s["text"] == "Connected as Tester."
    assert s["buttons"] == [{"id": "disconnect", "label": "Disconnect"}]


def test_a_puzzles_only_connection_asks_to_connect_again(con):
    lichess.save_token(con, "lip_token", "Tester", None)
    db.put("lichess_scopes", "puzzle:read puzzle:write", con)
    s = call(mobile_lichess.lichess_settings)
    assert s["connected"] is True and s["can_play"] is False
    assert s["text"] == ("Connected as Tester. This connection is for puzzles only: press Connect again and approve it "
                         "on Lichess to play games in the app too.")
    assert [b["id"] for b in s["buttons"]] == ["again", "disconnect"]


def test_disconnect_revokes_and_forgets(con, monkeypatch):
    lichess.save_token(con, "lip_token", "Tester", None)
    api = use_api(monkeypatch)
    s = call(mobile_lichess.lichess_disconnect)
    assert len(api.revoked) == 1
    assert s["connected"] is False and s["text"] == NOT_CONNECTED
