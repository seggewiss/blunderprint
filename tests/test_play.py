"""Lichess games: clocks from task texts, what Lichess allows, game state, import and logging. No network."""
from __future__ import annotations

import sqlite3
import time

import chess
import pytest

from blunderprint import db, lichess, plan, play

# ---------------------------------------------------------------------------------- clocks in tasks


@pytest.mark.parametrize(("text", "clock"), [
    ("One slow game (15+10)", (15, 10)),
    ("One slow game 30 + 30", (30, 30)),
    ("K+Q vs K, K+R vs K", None),
    (plan._PLAY, (15, 10)),  # the first clock, not "never 10+0"
    ("rating 1500+30", None),
])
def test_clock_in(text, clock):
    assert play.clock_in(text) == clock


def test_odd_text_does_not_crash():
    play.clock_in("Play 1.e4+ and 2+2=4")


def test_session_from_a_task(con: sqlite3.Connection):
    task = {"id": 99, "title": "One slow game (30+30)", "detail": plan._PLAY, "area": "Play", "minutes": 30}
    s = play.session_for_task(con, task)
    assert (s.minutes, s.increment, s.opponent, s.task_id, s.rated) == (30, 30, "seek", 99, True)
    assert s.speed == "classical"
    assert s.problem() == ""


def test_session_clock_from_the_detail_text(con: sqlite3.Connection):
    task = {"id": 98, "title": "One slow game, or the club evening", "detail": plan._PLAY + " " + plan._CLUB,
            "area": "Play", "minutes": 30}
    s = play.session_for_task(con, task)
    assert (s.minutes, s.increment) == (15, 10)
    assert s.why == "clock from the task"


def test_session_default_clock(con: sqlite3.Connection):
    task = {"id": 97, "title": "Training game", "detail": "Play someone", "area": "Play", "minutes": 30}
    s = play.session_for_task(con, task)
    assert (s.minutes, s.increment) == play.DEFAULT_CLOCK
    assert "plan" in s.why


def test_rated_follows_the_play_tab_setting(con: sqlite3.Connection):
    task = {"id": 99, "title": "One slow game (30+30)", "detail": "", "area": "Play", "minutes": 30}
    db.put("play_rated", "0")
    assert not play.session_for_task(con, task).rated


# ------------------------------------------------------------------------------- Lichess's rules

def test_what_lichess_allows():
    assert play.PlaySession(5, 3).problem().startswith("Lichess lets apps look")
    assert play.PlaySession(10, 0).problem() == ""
    assert play.PlaySession(8, 0).problem() == ""
    assert play.PlaySession(5, 3, opponent="ai").problem() == ""
    assert "bullet" in play.PlaySession(1, 0, opponent="friend", friend="max").problem()
    assert "increment" in play.PlaySession(30, 90, opponent="friend", friend="max").problem()
    assert "username" in play.PlaySession(30, 30, opponent="friend", friend="").problem()
    assert not play.PlaySession(30, 30, opponent="ai", rated=True).is_rated


def test_speeds():
    assert lichess.speed(30, 30) == "classical"
    assert lichess.speed(15, 10) == "rapid"
    assert lichess.speed(3, 2) == "blitz"


@pytest.mark.parametrize(("game", "ok"), [
    ({"speed": "classical", "variant": {"key": "standard"}, "compat": {"board": True}}, True),
    ({"speed": "correspondence"}, False),
    ({"speed": "blitz", "source": "lobby"}, False),
    ({"speed": "blitz", "source": "ai"}, True),
    ({"speed": "rapid", "compat": {"board": False}}, False),
    ({"speed": "rapid", "variant": {"key": "chess960"}}, False),
])
def test_playable(game, ok):
    assert lichess.playable(game) is ok


def test_scopes(con: sqlite3.Connection):
    assert lichess.scopes() == set()
    assert not lichess.can_play()
    db.put("lichess_token", "x")
    assert lichess.scopes() == set(lichess.PUZZLE_SCOPES)  # a connection made for puzzles only
    db.put("lichess_scopes", " ".join(lichess.SCOPES))
    assert lichess.can_play()
    lichess.lost_play_scope()
    assert not lichess.can_play()
    assert lichess.scopes() == set(lichess.PUZZLE_SCOPES)
    lichess.forget()
    assert not lichess.connected()
    assert db.get("lichess_scopes") == ""


# ---------------------------------------------------------------------------------------- a game

FULL = {
    "type": "gameFull", "id": "abcd1234", "rated": True, "speed": "classical",
    "clock": {"initial": 1800000, "increment": 30000},
    "white": {"id": "testplayer", "name": "TestPlayer", "rating": 1500, "provisional": True},
    "black": {"id": "opp", "name": "Opp", "rating": 1480, "title": None},
    "initialFen": "startpos",
    "state": {"type": "gameState", "moves": "", "wtime": 1800000, "btime": 1800000, "winc": 30000,
              "binc": 30000, "status": "started", "expiration": {"idleMillis": 100, "millisToMove": 30000}},
}


def state(moves: str, **kw) -> dict:
    return {"moves": moves, "wtime": 1800000, "btime": 1800000, "winc": 30000, "binc": 30000, "status": "started",
            **kw}


def test_live_game(con: sqlite3.Connection):
    g = play.LiveGame(id="abcd1234", color=None)
    g.apply_full(FULL, "TestPlayer")
    assert g.color == chess.WHITE and g.my_turn and g.clock == "30+30"
    assert g.name(chess.WHITE) == "TestPlayer" and g.rating(chess.WHITE) == "1500?" and g.opponent == "Opp"
    left = g.first_move_left()
    assert not g.clock_running and left is not None and left <= 30000

    assert g.push_local(chess.Move.from_uci("e2e4")) == "e2e4"
    assert g.pending == "e2e4" and not g.my_turn
    g.apply_state(state(""))  # a report from before the move arrived keeps the move on the board
    assert g.moves == ["e2e4"] and g.pending == "e2e4"
    g.apply_state(state("e2e4"))
    assert g.pending is None and g.moves == ["e2e4"]

    g.apply_state(state("e2e4 e7e5", btime=1795000, bdraw=True))
    assert g.clock_running and g.my_turn
    assert g.offer("draw", mine=False) and not g.offer("draw", mine=True)
    time.sleep(0.25)
    assert 1799000 < g.clock_ms(chess.WHITE) < 1800000
    assert g.clock_ms(chess.BLACK) == 1795000

    g.push_local(chess.Move.from_uci("g1f3"))
    g.rollback()
    assert g.moves == ["e2e4", "e7e5"] and g.pending is None and g.my_turn
    assert g.move_text() == "1. e4  e5"


def test_game_results():
    g = play.LiveGame(id="abcd1234", color=None)
    g.apply_full(FULL, "TestPlayer")
    g.apply_state({"moves": "e2e4 e7e5 d1h5 b8c6 f1c4 g8f6 h5f7", "wtime": 1, "btime": 1, "winc": 0, "binc": 0,
                   "status": "mate", "winner": "white"})
    assert g.over and g.user_result() == "win" and g.result_text() == "You won by checkmate."
    g.status, g.winner = "resign", "black"
    assert g.user_result() == "loss" and g.result_text() == "You lost: you resigned."
    g.status, g.winner = "outoftime", "white"
    assert g.result_text() == "You won on time."
    g.status, g.winner = "draw", None
    assert g.user_result() == "draw" and g.result_text() == "Draw."
    g.status = "aborted"
    assert g.aborted and g.user_result() is None and "aborted" in g.result_text()


def test_game_against_the_computer():
    ai = play.LiveGame(id="ai000001", color=None)
    ai.apply_full({"white": {"aiLevel": 2}, "black": {"id": "testplayer", "name": "TestPlayer"},
                   "clock": {"initial": 600000, "increment": 5000},
                   "state": {"moves": "e2e4", "status": "started", "wtime": 600000, "btime": 600000}}, "")
    assert ai.color == chess.BLACK and not ai.opponent_human
    assert ai.opponent == "Lichess computer, level 2"
    assert ai.move_text() == "1. e4"


def test_clock_format():
    assert play.fmt_clock(1800000) == "30:00"
    assert play.fmt_clock(3725000) == "1:02:05"
    assert play.fmt_clock(9400) == "0:09.4"


# ------------------------------------------------------------------------------ import and logging

PGN = f"""[Event "Rated classical game"]
[Site "https://lichess.org/abcd1234"]
[Date "{db.today().replace('-', '.')}"]
[White "TestPlayer"]
[Black "Opp"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1480"]
[TimeControl "1800+30"]
[Variant "Standard"]

1. e4 {{ [%clk 0:30:00] }} e5 {{ [%clk 0:30:00] }} 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0
"""


def finished_game() -> play.LiveGame:
    g = play.LiveGame(id="abcd1234", color=chess.WHITE)
    g.apply_full(FULL, "")
    g.apply_state({"moves": "e2e4 e7e5 d1h5 b8c6 f1c4 g8f6 h5f7", "wtime": 1, "btime": 1, "status": "mate",
                   "winner": "white"})
    return g


def test_import_and_log(con: sqlite3.Connection):
    g = finished_game()
    gid = play.import_game(con, PGN, chess.WHITE)
    row = con.execute("SELECT * FROM games WHERE id=?", (gid,)).fetchone()
    assert row["user_color"] == "white" and row["user_result"] == "win"
    assert row["source"] == "lichess" and row["url"] == "https://lichess.org/abcd1234"
    assert play.import_game(con, PGN, chess.WHITE) == gid
    assert play.todays_game(con) == gid

    con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) "
                "VALUES (0, 9, 'Play', 30, 'One slow game (30+30)', '')")
    tid = con.execute("SELECT MAX(id) FROM plan_tasks").fetchone()[0]
    sess = play.PlaySession(30, 30, task_id=tid, title="One slow game (30+30)")
    msg = play.log_game(con, sess, g, 71.6)
    log = con.execute("SELECT * FROM training_log WHERE plan_task=?", (tid,)).fetchall()
    assert len(log) == 1 and log[0]["minutes"] == 72 and "win" in log[0]["note"] and "ticked off" in msg

    msg2 = play.log_game(con, sess, g, 20)
    assert "logged" in msg2
    assert con.execute("SELECT COUNT(*) FROM training_log WHERE task='Lichess game'").fetchone()[0] == 1

    g.status = "aborted"
    assert play.log_game(con, sess, g, 1) == ""


def test_old_play_and_analysis_texts_are_migrated(con: sqlite3.Connection):
    con.execute("UPDATE plan_tasks SET detail=? WHERE area='Play' AND title LIKE 'One slow game (15%'", (plan.PLAY_V1,))
    con.execute("UPDATE plan_tasks SET detail=? WHERE title='One slow game, or the club evening'",
                (plan.PLAY_V1 + " " + plan._CLUB,))
    con.execute("UPDATE plan_tasks SET detail=? WHERE area='Analysis'", (plan.ANALYSIS_V1,))
    con.commit()
    db.init(con)
    details = [r[0] for r in con.execute("SELECT detail FROM plan_tasks WHERE area IN ('Play', 'Analysis')")]
    assert not any(d and (plan.PLAY_V1 in d or d == plan.ANALYSIS_V1) for d in details)
    assert sum(1 for d in details if d == plan._PLAY + " " + plan._CLUB) == 1
