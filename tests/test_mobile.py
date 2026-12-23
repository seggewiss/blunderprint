"""The phone's side (mobile.py) and the join links: joining a library, rounds the backend refuses, Today ticked off, the
secrets' store, the words of the phone's screens. Against the stand-in backend of test_sync.py."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest
from tests.test_sync import CODE, FakeRemote, FakeServer, device, game_pgn

from blunderprint import db, human, mobile, pgnio, secret, sync, sync_words

ADDRESS = "sync.example.workers.dev"


class Server(FakeServer):
    def __init__(self) -> None:
        super().__init__()
        self.fail = ""  # a SyncError kind every request raises


class Remote(FakeRemote):
    """A device's Backend on the one server: the token names the device, and a pull can count its rows."""
    server: Server

    def _check(self) -> None:
        if self.server.fail:
            raise sync.SyncError(self.server.fail, "the stand-in refuses")

    def status(self) -> dict:
        self._check()
        return super().status()

    def push(self, rows: list[dict]) -> dict:
        self._check()
        return super().push(rows)

    def pull(self, after: int, limit: int = sync.PAGE, count: bool = False) -> dict:
        self._check()
        page = super().pull(after, limit)
        if count:
            page["total"] = sum(1 for r in self.server.rows.values() if r["q"] > after)
        return page


class Progress:
    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []

    def update(self, done: int, total: int) -> None:
        self.calls.append((done, total))


class DictStore:
    """Stands in for the phone's keystore: keyring's set_password and get_password."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, name: str, text: str) -> None:
        self.items[(service, name)] = text

    def get_password(self, service: str, name: str) -> str | None:
        return self.items.get((service, name))


@pytest.fixture
def plain_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secret, "protect", lambda text: "plain:" + text)
    monkeypatch.setattr(secret, "unprotect", lambda token: token.removeprefix("plain:"))


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    s = Server()

    def make(address: str, token: str = "") -> Remote:
        remote = Remote(s, token.removeprefix("token-") or "phone")  # connecting: the phone's own id
        remote.address, remote.token = sync.normalize(address), token
        return remote
    monkeypatch.setattr(sync, "Backend", make)
    return s


def _join_phone(data_dir: Path) -> None:
    mobile.start(str(data_dir))
    assert json.loads(mobile.join(ADDRESS, CODE, "Nothing Phone (3)"))["ok"]


# ------------------------------------------------------------------ join links and codes

def test_join_links_round_trip() -> None:
    link = sync.join_link("blunderprint-sync.x.workers.dev", "abcd-2345")
    assert sync.parse_join_link(link) == ("https://blunderprint-sync.x.workers.dev", "ABCD2345")
    assert sync.shown_code("abcd2345") == "ABCD-2345"
    for text in ("https://example.com", "blunderprint://join?address=x&code=SHORT", "", "garbage"):
        assert sync.parse_join_link(text) is None


def test_a_foreign_code_gets_the_not_ours_words() -> None:
    assert json.loads(mobile.parse("https://example.com")) == {
        "error": "not_ours", "text": mobile.JOIN_ERRORS["not_ours"]}
    assert json.loads(mobile.parse(sync.join_link(ADDRESS, CODE))) == {"address": f"https://{ADDRESS}", "code": CODE}


# ------------------------------------------------------------------ joining and rounds

def test_joining_brings_the_library_here(tmp_path: Path, data_dir: Path, server: Server,
                                         plain_secrets: None) -> None:
    pc = device(tmp_path, "pc")
    pc_remote = Remote(server, "pc")
    sync.connect(pc, ADDRESS, CODE, make=lambda _address: pc_remote)
    pgnio.import_text(pc, game_pgn("AbCdEf12"), ["me"], source="lichess")
    pc.commit()
    sync.run(pc, pc_remote)
    assert ("games", "https://lichess.org/AbCdEf12") in server.rows

    assert json.loads(mobile.start(str(data_dir))) == {"connected": False, "removed": False, "stopped": False}
    progress = Progress()
    assert json.loads(mobile.join(ADDRESS, CODE, "Nothing Phone (3)", progress)) == {
        "ok": True, "complete": True, "games": 1}
    assert progress.calls and progress.calls[-1][0] == progress.calls[-1][1]
    assert json.loads(mobile.state())["connected"] is True


def test_a_wrong_code_says_so(data_dir: Path, server: Server, plain_secrets: None) -> None:
    mobile.start(str(data_dir))
    answer = json.loads(mobile.join(ADDRESS, "WRONG123", "Nothing Phone (3)"))
    assert answer["error"] == "code" and answer["text"] == mobile.JOIN_ERRORS["code"]
    assert json.loads(mobile.state())["connected"] is False


def test_a_round_the_backend_refuses_removes_the_phone(data_dir: Path, server: Server, plain_secrets: None) -> None:
    _join_phone(data_dir)
    server.fail = "auth"
    assert json.loads(mobile.sync_round()) == {"state": "removed"}
    state = json.loads(mobile.state())
    assert state["removed"] is True and state["connected"] is False


def test_an_offline_round_says_so_on_the_screen(data_dir: Path, server: Server, plain_secrets: None) -> None:
    _join_phone(data_dir)
    server.fail = "offline"
    assert json.loads(mobile.sync_round())["state"] == "offline"
    screen = json.loads(mobile.sync_screen())
    assert screen["badge"] == "Offline"
    assert screen["text"].endswith("on this phone and go out when you're back online.")


# ------------------------------------------------------------------ Today

def test_today_ticks_a_task_off_and_takes_it_back(con) -> None:
    weekday = dt.date.today().weekday()
    con.execute("DELETE FROM plan_tasks WHERE weekday=?", (weekday,))
    con.commit()
    today = json.loads(mobile.today())
    assert today["tasks"] == [] and today["rest_day"] == "Rest day. Nothing planned for today."

    con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) VALUES (?,?,?,?,?,?)",
                (weekday, 0, "Tactics", 20, "Puzzles", ""))
    con.commit()
    task_id = con.execute("SELECT id FROM plan_tasks WHERE weekday=?", (weekday,)).fetchone()[0]
    before = json.loads(mobile.today())["week_minutes"]
    ticked = json.loads(mobile.tick(task_id, True))
    assert ticked["tasks"] == [{"id": task_id, "title": "Puzzles", "minutes": 20, "done": True, "line": "", "action": None}]
    assert ticked["week_minutes"] == before + 20 and ticked["rest_day"] == ""
    undone = json.loads(mobile.tick(task_id, False))
    assert undone["tasks"][0]["done"] is False and undone["week_minutes"] == before


def test_todays_cards_leave_out_a_card_set_aside_for_the_pcs_level(con, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(human, "level_for", lambda *_args, **_kw: None)  # the phone has no Maia
    gid = pgnio.import_text(con, game_pgn("aside1"), ["me"])[0][0]
    for ply, uci in ((3, "e2e4"), (5, None)):  # at ply 5 only an engine finds the fix: set aside on the PC
        con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?,?,?)", (gid, ply, db.today()))
        con.execute("INSERT INTO drill_human(game_id, ply, level, uci) VALUES (?,?,?,?)", (gid, ply, 1500, uci))
    con.commit()
    assert json.loads(mobile.today())["hero_line"].startswith("1 drill card and ")


# ------------------------------------------------------------------ secrets and words

def test_secrets_go_to_the_phones_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secret, "_store", None)
    store = DictStore()
    secret.use_store(store)
    token = secret.protect("sk-secret-123")
    assert token.startswith("keyring:") and "sk-secret-123" not in token
    assert "sk-secret-123" in store.items.values()
    assert secret.unprotect(token) == "sk-secret-123"


def test_the_phones_words_for_devices_and_retries() -> None:
    assert sync_words.pill("unreachable", here="phone", every=15)[2] == (
        "Trying again in 15 minutes. Your changes wait on this phone.")
    now = dt.datetime(2026, 12, 21, 14, 7)
    other = {"name": "Nothing Phone (3)", "platform": "Android", "seen": (now - dt.timedelta(minutes=2)).isoformat()}
    assert sync_words.device_line(other, "phone", now=now) == "Nothing Phone (3) · Android · seen 2 minutes ago"
    mine = {"you": True, "name": "PC", "platform": "Windows", "created": dt.datetime.now().isoformat()}
    assert sync_words.device_line(mine) == "This PC · Windows · connected today"


def test_nothing_outside_ui_imports_qt() -> None:
    folder = Path(__file__).resolve().parents[1] / "src" / "blunderprint"
    for path in folder.glob("*.py"):
        lines = path.read_text(encoding="utf-8").splitlines()
        assert not [line for line in lines if line.startswith(("from PySide6", "import PySide6"))], path.name
