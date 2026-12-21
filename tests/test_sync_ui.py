"""Settings › Sync and devices and the rounds behind it (ui/sync_card.py, ui/sync_link.py), against a stand-in for the
backend: connecting, the first upload, new games arriving, Sync games through the backend and without it, stopping,
and every state's words."""
from __future__ import annotations

import datetime as dt
import sys

import pytest

pytest.importorskip("PySide6")

from tests.test_sync import CODE, FakeRemote, FakeServer, game_pgn

from blunderprint import db, pgnio, secret, sync

ADDRESS = "blunderprint-sync.example.workers.dev"


class Server(FakeServer):
    """The fake Worker, with what the card shows: devices, the day's writes, the last fetch and the copies."""

    def __init__(self) -> None:
        super().__init__()
        self.copies: dict[str, tuple[bytes, str]] = {}
        self.to_fetch: list[str] = []      # Lichess game ids the next fetch finds
        self.fetch_error = ""              # what the next fetch says went wrong, e.g. Lichess's 429
        self.last_fetch: dict | None = None
        self.fail = ""                     # a SyncError kind every request raises
        self.left: list[str] = []
        self.others: list[dict] = []       # the other devices the backend knows (besides this PC)
        self.removed: list[str] = []       # the device ids Remove… was asked for


class Remote(FakeRemote):
    """A Backend as sync.backend() and sync.connect() make it, talking to the one Server."""
    server: Server

    def __init__(self, address: str, token: str = "", timeout: float = 30) -> None:
        super().__init__(Remote.server, "pc")
        self.address, self.token = sync.normalize(address), token

    def _check(self) -> None:
        if self.server.fail:
            raise sync.SyncError(self.server.fail, "the stand-in refuses")

    def hello(self) -> dict:
        self._check()
        return super().hello()

    def register(self, code: str, name: str, platform: str) -> dict:
        self._check()
        return super().register(code, name, platform)

    def _devices(self) -> list[dict]:
        now = int(dt.datetime.now().timestamp() * 1000)
        return [{"id": "pc", "name": "PC", "platform": "Windows", "created": now, "you": True}, *self.server.others]

    def status(self) -> dict:
        self._check()
        copies = [{"name": n, "size": len(d), "uploaded": at} for n, (d, at) in sorted(self.server.copies.items(),
                                                                                       reverse=True)]
        return {"device": "pc", "devices": self._devices(),
                "library": any(t == "games" for t, _ in self.server.rows), "written_today": len(self.server.rows),
                "fetch": self.server.last_fetch, "copies": copies, "hlc": self.server.hlc}

    def make_code(self) -> dict:
        self._check()
        expires = int((dt.datetime.now() + dt.timedelta(hours=24)).timestamp() * 1000)
        return {"code": "K7QM4XPA", "expires": expires}

    def devices(self) -> list[dict]:
        self._check()
        return self._devices()

    def remove(self, device_id: str) -> None:
        self._check()
        self.server.removed.append(device_id)
        self.server.others = [d for d in self.server.others if d["id"] != device_id]

    def push(self, rows: list[dict]) -> dict:
        self._check()
        return super().push(rows)

    def pull(self, after: int, limit: int = sync.PAGE, count: bool = False) -> dict:
        self._check()
        return super().pull(after, limit)

    def fetch(self) -> dict:
        self._check()
        for gid in self.server.to_fetch:
            self.server.add_inbox(f"https://lichess.org/{gid}", game_pgn(gid))
        self.server.last_fetch = {"at": int(dt.datetime.now().timestamp() * 1000), "added": len(self.server.to_fetch),
                                  "error": self.server.fetch_error}
        self.server.to_fetch = []
        return self.server.last_fetch

    def put_copy(self, name: str, data: bytes) -> dict:
        self._check()
        self.server.copies[name] = (data, dt.datetime.now(dt.UTC).isoformat().replace("+00:00", "Z"))
        return {"ok": True}

    def get_copy(self, name: str) -> bytes:
        return self.server.copies[name][0]

    def leave(self) -> None:
        self.server.left.append(self.device)


@pytest.fixture(autouse=True)
def plain_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secret, "protect", lambda text: "plain:" + text)
    monkeypatch.setattr(secret, "unprotect", lambda token: token.removeprefix("plain:"))


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    s = Server()
    monkeypatch.setattr(Remote, "server", s, raising=False)
    monkeypatch.setattr(sync, "Backend", Remote)
    return s


@pytest.fixture
def window(qtbot, con, monkeypatch: pytest.MonkeyPatch, server: Server):
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--selftest"])  # no board, no coach, no round at start
    db.put("coach_auto", "0")
    db.put("auto_analyze", "0")  # no engine in these tests
    db.put("lichess_user", "me")
    from blunderprint.ui.main_window import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    win.show()
    yield win
    win.close()


def settle(qtbot, window) -> None:
    qtbot.waitUntil(lambda: not window.sync_link.busy(), timeout=10_000)
    qtbot.wait(20)  # the job's result reaches the window


def connect(qtbot, window, code: str = CODE[:4] + "-" + CODE[4:]) -> None:
    card = window.settings.sync_card
    window.go(window.settings)
    card.address.setText(ADDRESS)
    card.code.setText(code)
    assert card.connect_btn.isEnabled()
    card.connect_btn.click()
    settle(qtbot, window)


def test_connecting_sends_the_library_and_changes_the_words(window, qtbot, server: Server) -> None:
    from PySide6.QtWidgets import QLabel

    from blunderprint.ui import settings_tab, sync_card

    pgnio.import_text(db.db(), game_pgn("AbCdEf12"), ["me"], source="lichess")
    s, card = window.settings, window.settings.sync_card
    window.go(s)
    assert card.intro.text() == sync_card.NOT_SET_UP and card.note.text() == sync_card.NOTHING_SENT
    assert not card.connect_btn.isEnabled() and not card.state_row.isVisible()
    assert s.sources_intro.text() == settings_tab.SOURCES_INTRO and s.sync_on_start.isVisible()
    window.go(window.games)
    assert window.games.b_sync.toolTip() == "Fetches your new games from chess.com and Lichess."

    connect(qtbot, window)
    link = window.sync_link
    assert link.state == "ok" and sync.connected(db.db())
    assert ("games", "https://lichess.org/AbCdEf12") in server.rows and server.copies  # the library and a copy
    assert card.state_row.isVisible() and not card.form.isVisible()
    assert card.badge.text() == "Up to date" and card.state_text.text() == "Synced just now"
    assert card.rows["Backend"].text() == f"{ADDRESS}, in your Cloudflare account"
    assert card.rows["Today"].text().endswith("free rows written (your first upload)")
    assert "This PC · Windows · connected today" in [lab.text() for lab in card.devices_box.findChildren(QLabel)]
    assert card.rows["Copies"].text().startswith("One a day while this PC is on; the last 14 are kept. Last copy "
                                                 "today at ")
    assert card.download_btn.isVisible() and not card.copy_btn.isVisible() and card.stop_btn.isVisible()
    assert s.sources_intro.text() == settings_tab.SOURCES_INTRO_SYNCED
    assert not s.sync_on_start.isVisible() and s.syncs_itself.text() == settings_tab.SYNCS_ITSELF
    window.go(window.games)
    assert window.games.b_sync.toolTip() == "Asks your backend for new games now."
    assert "Sync now" in {c.title for c in window.commands("")}


def test_a_wrong_code_or_address_says_so(window, qtbot, server: Server) -> None:
    from blunderprint.ui import sync_card

    connect(qtbot, window, code="WXYZ-9999")
    card = window.settings.sync_card
    assert not sync.connected(db.db()) and card.error.text() == sync_card.CONNECT_ERRORS["code"]
    server.fail = "address"
    connect(qtbot, window)
    assert card.error.text() == ("No Blunderprint backend answers at this address. Copy it again from what the setup "
                                 "showed.")
    assert not server.rows


def test_new_games_arrive_with_a_message(window, qtbot, server: Server) -> None:
    connect(qtbot, window)
    server.add_inbox("https://lichess.org/Zz9Yy8Xx", game_pgn("Zz9Yy8Xx"))
    server.add_inbox("https://lichess.org/Qq1Ww2Ee", game_pgn("Qq1Ww2Ee"))
    window.sync_link.round()
    settle(qtbot, window)
    assert window.toast.isVisible() and window.toast.label.text() == "2 new games from Lichess."
    assert window.toast.action_btn.text() == "Show"
    window.toast.action_btn.click()
    assert window.current() is window.games and window.games.table.rowCount() == 2


def test_sync_games_asks_the_backend_and_falls_back_to_fetching_directly(window, qtbot, server: Server,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    connect(qtbot, window)
    server.to_fetch = ["Zz9Yy8Xx"]
    window.sync()
    settle(qtbot, window)
    assert window.status.text() == "Sync done: 1 new game(s), 0 already here."
    assert not window.toast.isVisible() or "new game" not in window.toast.label.text()  # Sync games says it itself

    direct = []
    monkeypatch.setattr(window, "fetch_directly", lambda *a, **_k: direct.append(a))
    server.fail = "unreachable"
    window.sync()
    settle(qtbot, window)
    assert direct == [()]  # the games come directly, as without sync
    card = window.settings.sync_card
    window.go(window.settings)
    assert card.badge.text() == "Can't reach your backend" and card.state_btn.text() == "Try now"
    assert card.state_text.text() == "Trying again in 5 minutes. Your changes wait on this PC."
    server.fail = ""
    card.state_btn.click()
    settle(qtbot, window)
    assert card.badge.text() == "Up to date"


def test_a_source_that_turns_the_backend_away_is_fetched_here(window, qtbot, server: Server,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """Lichess answers a Worker 429 when others on its shared address are downloading: Sync games then fetches from
    Lichess on this PC, and says how many games came in from both."""
    from blunderprint.ui.sync_link import failed_sources

    asked = []

    def from_lichess(con, user, amount, names, _status):
        asked.append(user)
        new, dupes, _unmatched = pgnio.import_text(con, game_pgn("Ww3Ee4Rr"), names, source="lichess")
        return new, dupes

    monkeypatch.setattr(pgnio, "import_lichess", from_lichess)
    connect(qtbot, window)
    server.to_fetch = ["Zz9Yy8Xx"]  # stands in for the games the backend got from Chess.com
    server.fetch_error = "Lichess: too many requests; trying again next hour"
    window.sync()
    settle(qtbot, window)
    qtbot.waitUntil(lambda: window.status.text().startswith("Sync done"), timeout=10_000)
    assert asked == ["me"]  # Lichess only: the backend's other sources worked
    assert window.status.text() == "Sync done: 2 new game(s), 0 already here."
    assert "couldn't fetch from Lichess just now" in window.status.toolTip()
    assert db.get("last_sync_lichess")  # set by the direct fetch, not by the backend's failed one
    assert sync.pending(db.db()) > 0  # the game from Lichess goes out to the backend with the next round

    assert failed_sources("Lichess: answered 500 Chess.com: this user wasn't found") == ["chess.com", "lichess"]
    assert failed_sources("") == []


def test_stopping_asks_first_and_shows_how_to_connect_again(window, qtbot, server: Server,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    from blunderprint.ui import sync_card

    connect(qtbot, window)
    asked = []

    def answer(box: QMessageBox) -> int:
        asked.append((box.windowTitle(), box.text()))
        return 0
    monkeypatch.setattr(QMessageBox, "exec", answer)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: next(
        b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.DestructiveRole))
    card = window.settings.sync_card
    card.stop_btn.click()
    settle(qtbot, window)
    assert asked == [(sync_card.STOP_TITLE, sync_card.STOP_TEXT)]
    assert server.left == ["pc"] and not sync.connected(db.db()) and not sync.installed(db.db())
    window.go(window.settings)
    assert card.intro.text() == sync_card.STOPPED and card.address.text().endswith(ADDRESS)
    assert card.form.isVisible() and not card.state_row.isVisible() and not card.note.isVisible()


def test_a_device_the_backend_forgot_stops_syncing(window, qtbot, server: Server) -> None:
    from blunderprint.ui import sync_card

    connect(qtbot, window)
    server.fail = "auth"
    window.sync_link.round()
    settle(qtbot, window)
    assert not sync.connected(db.db())
    window.go(window.settings)
    assert window.settings.sync_card.intro.text() == sync_card.REMOVED


def test_the_devices_list_and_removing_one(window, qtbot, server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton

    from blunderprint.ui import sync_card

    now = dt.datetime.now()
    seen = int((now - dt.timedelta(minutes=2)).timestamp() * 1000)
    server.others = [{"id": "phone", "name": "Nothing Phone (3)", "platform": "Android", "seen": seen, "you": False}]
    connect(qtbot, window)  # the connection's status lists the phone
    card = window.settings.sync_card
    lines = [lab.text() for lab in card.devices_box.findChildren(QLabel)]
    assert "This PC · Windows · connected today" in lines
    assert any(line.startswith("Nothing Phone (3) · Android · ") and line.endswith("seen 2 minutes ago") for line in lines)
    remove = [b for b in card.devices_box.findChildren(QPushButton) if b.text() == "Remove…"]
    assert len(remove) == 1  # the other device only: this PC has none

    asked = []

    def answer(box: QMessageBox) -> int:
        asked.append((box.windowTitle(), box.text()))
        return 0
    monkeypatch.setattr(QMessageBox, "exec", answer)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: next(
        b for b in box.buttons() if box.buttonRole(b) == QMessageBox.ButtonRole.DestructiveRole))
    remove[0].click()
    settle(qtbot, window)
    assert asked == [("Remove Nothing Phone (3)?", sync_card.REMOVE_TEXT)]
    assert server.removed == ["phone"] and server.others == []
    lines = [lab.text() for lab in card.devices_box.findChildren(QLabel)]
    assert not any(line.startswith("Nothing Phone") for line in lines)


def test_add_a_device_shows_a_code_and_says_when_the_phone_joins(window, qtbot, server: Server) -> None:
    from blunderprint.ui.add_device import JOINED, AddDeviceDialog

    connect(qtbot, window)
    dialog = AddDeviceDialog(window.sync_link, window)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: not dialog.typed.isHidden(), timeout=10_000)
    assert "Setup code  K7QM-4XPA" in dialog.typed.text()
    assert not dialog.qr.pixmap().isNull()
    assert sync.parse_join_link(dialog.join) == (f"https://{ADDRESS}", "K7QM4XPA")  # the QR code's words

    now = int(dt.datetime.now().timestamp() * 1000)
    server.others = [{"id": "phone", "name": "Nothing Phone (3)", "platform": "Android", "created": now, "seen": now,
                      "you": False}]
    dialog._ask()  # the poll, without waiting for its timer
    qtbot.waitUntil(lambda: dialog.status_label.text() == JOINED.format(name="Nothing Phone (3)"), timeout=10_000)
    assert dialog.qr.isHidden() and dialog.typed.isHidden()
    dialog.reject()
    from PySide6.QtWidgets import QLabel
    lines = [lab.text() for lab in window.settings.sync_card.devices_box.findChildren(QLabel)]
    assert any(line.startswith("Nothing Phone (3) · Android") for line in lines)  # listed now, not a minute later


def test_add_a_device_says_when_no_code_can_be_made(window, qtbot, server: Server) -> None:
    from blunderprint.ui.add_device import CANT, AddDeviceDialog

    connect(qtbot, window)
    server.fail = "offline"
    dialog = AddDeviceDialog(window.sync_link, window)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(lambda: dialog.status_label.text() == CANT, timeout=10_000)
    assert not dialog.again_btn.isHidden() and dialog.again_btn.text() == "Try again"
    assert dialog.typed.isHidden()

    server.fail = ""
    dialog.again_btn.click()
    qtbot.waitUntil(lambda: not dialog.typed.isHidden(), timeout=10_000)
    assert "Setup code  K7QM-4XPA" in dialog.typed.text()
    dialog.reject()


def test_a_copy_downloads_into_the_backups_folder(window, qtbot, server: Server,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QInputDialog

    from blunderprint import backup

    connect(qtbot, window)
    monkeypatch.setattr(QInputDialog, "getItem", lambda _p, _t, _l, items, *_a: (items[0], True))
    window.go(window.settings)
    window.settings.sync_card.download_btn.click()
    settle(qtbot, window)
    assert len(backup.backups()) == 1
    assert window.toast.label.text().startswith("Saved the copy from today at ")
    assert window.toast.label.text().endswith(" in your backups folder. Restore it with Restore a backup in Your data.")


# ------------------------------------------------------------------ the words of every state

def test_the_status_line_of_every_state() -> None:
    from blunderprint import sync_words

    now = dt.datetime(2026, 12, 21, 14, 7)
    assert sync_words.pill("ok", last=dt.datetime(2026, 12, 21, 14, 5), now=now) == (
        "Up to date", "badgeGood", "Synced 2 minutes ago", "Sync now")
    assert sync_words.pill("ok", last=dt.datetime(2026, 12, 21, 9, 12), now=now)[2] == "Synced today at 09:12"
    assert sync_words.pill("syncing", sending=3)[:3] == ("Syncing…", "badge", "Sending 3 changes")
    assert sync_words.pill("offline") == (
        "Offline", "badgeMuted", "Your changes wait on this PC and go out when you're back online.", "")
    assert sync_words.pill("unreachable")[0] == "Can't reach your backend"
    badge, style, text, button = sync_words.pill("limit")
    assert (badge, style, button) == ("Today's free limit is used up", "badgeWarning", "")
    assert text.startswith("Cloudflare takes no more changes until ") and text.endswith(
        " (midnight UTC). They wait on this PC and go out then.")
    assert sync_words.upload_text(19, 532, 1329) == "19 games, 1,329 rows · 40 %"


def test_the_details_and_an_old_copy() -> None:
    from blunderprint import sync_words

    today = dt.date(2026, 12, 21)
    at = int(dt.datetime(2026, 12, 21, 14, 0).timestamp() * 1000)
    status = {"written_today": 1329, "devices": [{"name": "PC", "platform": "Windows", "created": at, "you": True}],
              "fetch": {"at": at, "added": 1, "error": ""},
              "copies": [{"name": "2026-12-21.db.gz", "size": 812_000,
                          "uploaded": dt.datetime(2026, 12, 21, 14, 5).astimezone().isoformat()}]}
    rows = sync_words.details(status, "https://blunderprint-sync.someone.workers.dev", ["chess.com", "Lichess"], today)
    assert rows == {
        "Backend": "blunderprint-sync.someone.workers.dev, in your Cloudflare account",
        "Today": "1,329 of 100,000 free rows written (your first upload)",
        "New games": "Fetched every hour from chess.com and Lichess. Last fetch today at 14:00: 1 new.",
        "Devices": "This PC · Windows · connected today",
        "Copies": "One a day while this PC is on; the last 14 are kept. Last copy today at 14:05, 0.8 MB.",
    }
    old = [{"name": "2026-12-18.db.gz", "size": 800_000, "uploaded": "2026-12-18T13:05:00Z"}]
    assert sync_words.copies_text(old, today) == (
        "No copy for 3 days. A copy is made once a day while this PC is on and online; the last one is from 18 Dec.",
        True)
    assert sync_words.details(None, "https://x.workers.dev", [])["Today"] == "…"


def test_the_new_games_message(con) -> None:
    from blunderprint.ui.main_window import new_games_text

    ids = [pgnio.import_text(con, game_pgn(g), ["me"], source="lichess")[0][0] for g in ("Zz9Yy8Xx", "Qq1Ww2Ee")]
    assert new_games_text(con, ids, True) == "2 new games from Lichess. Analysing them now."
    assert new_games_text(con, ids[:1], False) == "1 new game from Lichess."
