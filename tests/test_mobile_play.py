"""Train › Play on the phone (mobile_play.py) on a throwaway database, with the Lichess Board API stood in for: the setup's
words, a seek and its wait, a game that starts, my move and the opponent's, a draw offer, a finished game going into Games,
and the notification's words. The background work is recorded, and the test runs it when it's due: no network, no threads."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable

import pytest

from blunderprint import lichess, mobile_play, secret

GAME = "abcd1234"
TOKEN = "lip_token"
OVER_TEXT = ("It's in the Games tab now and gets analysed there. Next: write down your own thoughts on the game first, "
             "then look at the engine. No rematch on tilt.")
PGN = """[Event "Rated Rapid game"]
[Site "https://lichess.org/abcd1234"]
[Date "2026.12.22"]
[White "Opponent"]
[Black "Tester"]
[Result "0-1"]
[TimeControl "600+0"]

1. f3 e5 2. g4 Qh4# 0-1
"""

Recorded = list[tuple[Callable[..., None], tuple[object, ...]]]


class FakeStore:
    """Stands in for the phone's keystore: the secrets are kept in a dict."""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def set_password(self, service: str, name: str, text: str) -> None:
        self.values[name] = text

    def get_password(self, service: str, name: str) -> str | None:
        return self.values.get(name)


class FakeApi:
    """Stands in for lichess.py's Board API: the calls that send something are kept, and the export gives the PGN."""

    def __init__(self, pgn: str = PGN) -> None:
        self.pgn = pgn
        self.moves: list[tuple[str, str, str]] = []
        self.actions: list[tuple[str, str, str]] = []

    def send_move(self, tok: str, game_id: str, uci: str) -> dict:
        self.moves.append((tok, game_id, uci))
        return {}

    def game_action(self, tok: str, game_id: str, action: str) -> dict:
        self.actions.append((tok, game_id, action))
        return {}

    def export_pgn(self, game_id: str, tok: str = "") -> str:
        return self.pgn


def call(fn: Callable[..., str], *args: object) -> dict:
    return json.loads(fn(*args))


def report(obj: dict) -> None:
    """One report from the game's stream, as Lichess sends it."""
    mobile_play._on_game_item(GAME, obj)


def full(me_white: bool, moves: str = "") -> dict:
    me = {"id": "tester", "name": "Tester"}
    opp = {"id": "opponent", "name": "Opponent"}
    return {"type": "gameFull", "id": GAME, "rated": True, "speed": "rapid", "initialFen": "startpos",
            "clock": {"initial": 600000, "increment": 0}, "white": me if me_white else opp,
            "black": opp if me_white else me,
            "state": {"type": "gameState", "moves": moves, "wtime": 600000, "btime": 600000, "status": "started"}}


def state(moves: str, **extra: object) -> dict:
    return {"type": "gameState", "moves": moves, "wtime": 600000, "btime": 600000, "status": "started", **extra}


def run_named(recorded: Recorded, name: str) -> None:
    """Runs the first recorded background call of that name: the work that was due."""
    for i, (fn, args) in enumerate(recorded):
        if fn.__name__ == name:
            del recorded[i]
            fn(*args)
            return
    raise AssertionError(f"{name} wasn't started")


def begin_game(colour: str) -> None:
    """Looking for an opponent, then Lichess's event that a game started with us as `colour`."""
    call(mobile_play.play_start, '{"opponent": "seek", "clock": "10+0"}')
    event = {"type": "gameStart",
             "game": {"gameId": GAME, "color": colour, "speed": "rapid", "variant": {"key": "standard"}}}
    session = mobile_play._session
    assert session is not None
    mobile_play._on_event(mobile_play._gen, session, event)


@pytest.fixture(autouse=True)
def fresh_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Play screen starts idle, with nothing waiting or playing, in every test."""
    for name, value in (("_state", "idle"), ("_gen", 0), ("_wait_for", -1), ("_session", None), ("_game", None),
                        ("_over", None), ("_logged", ""), ("_minutes", 0.0), ("_started", 0.0), ("_wait_started", 0.0),
                        ("_problem", ""), ("_warning", ""), ("_challenge_id", ""), ("_claim_at", None), ("_tok", ""),
                        ("_me", ""), ("_ongoing", []), ("_ongoing_checked", -1e9)):
        monkeypatch.setattr(mobile_play, name, value)
    monkeypatch.setattr(mobile_play, "_streams", {})


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> Recorded:
    """The background work that would start, in order: recorded here, and run by the test when it's due."""
    calls: Recorded = []
    monkeypatch.setattr(mobile_play, "_spawn", lambda fn, *args: calls.append((fn, args)))
    return calls


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> FakeApi:
    fake = FakeApi()
    monkeypatch.setattr(mobile_play, "_api", fake)
    return fake


@pytest.fixture
def signed_in(con: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    """A Lichess connection that can play games; its token is kept in the fake keystore."""
    monkeypatch.setattr(secret, "_store", FakeStore())
    lichess.save_token(con, TOKEN, "Tester", None)


def test_the_setup_without_a_connection_asks_to_connect(con):
    s = call(mobile_play.play_screen)
    assert s["signed_in"] is False and s["can_play"] is False
    assert s["need"] == {"text": "Playing games needs a Lichess connection.", "button": "Connect Lichess"}
    assert s["resume"] is None
    assert s["title"] == "Play on Lichess"
    assert s["text"] == ("Real games on Lichess, here in the app. No engine help while you play: Stockfish looks at the "
                         "game after it ends.")
    assert [o["id"] for o in s["opponents"]] == ["seek", "friend", "ai"]
    assert [o["label"] for o in s["opponents"]] == ["Someone on Lichess", "A friend", "Lichess computer"]
    assert s["clocks"] == ["10+5", "15+10", "30+0"] and s["default_clock"] == "15+10"
    assert s["buttons"] == {"seek": "Find an opponent", "friend": "Send the challenge", "ai": "Start the game"}
    assert s["chesscom"] == {"title": "Play on Chess.com",
                             "text": "Hands the Pegasus to the Chess.com app; take it back here with one tap.",
                             "button": "Play on Chess.com"}


def test_a_connection_that_can_play_shows_the_setup(con, signed_in, recorded):
    s = call(mobile_play.play_screen)
    assert s["signed_in"] is True and s["can_play"] is True and s["need"] is None
    assert [fn.__name__ for fn, _args in recorded] == ["_fetch_ongoing"]


def test_a_game_still_going_on_is_offered_as_a_resume(con, signed_in, recorded, monkeypatch):
    monkeypatch.setattr(mobile_play, "_ongoing", [{"gameId": "zz99", "opponent": {"username": "Friend"},
                                                   "isMyTurn": True, "secondsLeft": 610}])
    s = call(mobile_play.play_screen)
    assert s["resume"] == {"text": "A game against Friend is still going on (your move, 10 min left on your clock).",
                           "button": "Continue it"}


def test_looking_for_an_opponent_shows_the_wait(con, signed_in, recorded, api):
    v = call(mobile_play.play_start, '{"opponent": "seek", "clock": "10+0", "rated": true}')
    assert v["state"] == "waiting"
    assert v["waiting_text"].startswith("Looking for an opponent… ")
    assert v["board"] is None and v["status"] == []
    assert [fn.__name__ for fn, _args in recorded] == ["_event_loop"]
    assert call(mobile_play.play_stop)["state"] == "idle"


def test_a_seek_needs_rapid_or_classical(con, signed_in, recorded, api):
    v = call(mobile_play.play_start, '{"opponent": "seek", "clock": "3+0"}')
    assert v["state"] == "idle"
    assert v["status"][0][0] == "serious"
    assert v["status"][0][1].startswith("Lichess lets apps look for opponents in rapid and classical games only")
    assert recorded == []


def test_my_move_is_shown_at_once_and_sent_to_lichess(con, signed_in, recorded, api):
    begin_game("white")
    report(full(me_white=True))
    v = call(mobile_play.play_view)
    assert v["state"] == "playing"
    assert v["status"] == [["b", "Your move."]]
    assert "e2e4" in v["board"]["legal"]
    assert v["me"] == {"name": "Tester", "clock": "10:00", "low": False}
    assert v["opp"]["name"] == "Opponent"
    assert v["url"] == f"https://lichess.org/{GAME}"
    v = call(mobile_play.play_move, "e2e4")
    assert v["status"] == [["", "Sending your move…"]]
    assert v["board"]["legal"] == []
    run_named(recorded, "_send_move")
    assert api.moves == [(TOKEN, GAME, "e2e4")]


def test_an_illegal_move_is_refused(con, signed_in, recorded, api):
    begin_game("white")
    report(full(me_white=True))
    assert call(mobile_play.play_move, "e2e5")["error"] == "error"
    assert not any(fn.__name__ == "_send_move" for fn, _args in recorded)
    assert api.moves == []


def test_the_opponents_move_comes_onto_the_board(con, signed_in, recorded, api):
    begin_game("black")
    report(full(me_white=False))
    v = call(mobile_play.play_view)
    assert v["board"]["legal"] == []
    assert v["status"] == [["", "Waiting for Opponent…"]]
    report(state("e2e4"))
    v = call(mobile_play.play_view)
    assert "e7e5" in v["board"]["legal"]
    assert v["status"] == [["b", "Your move."]]


def test_a_draw_offer_is_shown_and_can_be_answered(con, signed_in, recorded, api):
    begin_game("white")
    report(full(me_white=True))
    report(state("e2e4 e7e5", bdraw=True))
    v = call(mobile_play.play_view)
    assert v["offer"] == {"text": "Your opponent offers a draw.", "accept": "Accept", "decline": "Decline",
                          "kind": "draw"}
    v = call(mobile_play.play_offer, "draw", True)
    assert v["offer"] is None
    run_named(recorded, "_do_action")
    assert api.actions == [(TOKEN, GAME, "draw/yes")]


def test_a_finished_game_goes_into_games(con, signed_in, recorded, api):
    begin_game("black")
    report(full(me_white=False))
    report(state("f2f3 e7e5 g2g4 d8h4", status="mate", winner="black"))
    v = call(mobile_play.play_view)
    assert v["state"] == "over" and v["over"] is None
    assert v["status"][0] == ["b", "You won by checkmate."]
    run_named(recorded, "_finish_game")
    over = call(mobile_play.play_view)["over"]
    assert over["result"] == "You won by checkmate."
    assert over["text"] == OVER_TEXT
    assert isinstance(over["game_id"], int)
    row = con.execute("SELECT white, black FROM games WHERE id=?", (over["game_id"],)).fetchone()
    assert row is not None and row["black"] == "Tester"
    assert call(mobile_play.play_new)["state"] == "idle"


def test_the_notification_names_my_move_and_its_clock(con, signed_in, recorded, api):
    begin_game("white")
    report(full(me_white=True))
    assert call(mobile_play.play_view)["notification"] == {"title": "Lichess game against Opponent",
                                                           "text": "Your move · 10:00"}


def test_the_notification_names_the_opponents_move(con, signed_in, recorded, api):
    begin_game("black")
    report(full(me_white=False))
    assert call(mobile_play.play_view)["notification"] == {"title": "Lichess game against Opponent",
                                                           "text": "Opponent to move · 10:00"}
