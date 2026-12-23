"""The phone's Today on a throwaway database: the daily game and its analysis, which tick themselves (daily.py), and the
exercise picked for the day (picks.py)."""
from __future__ import annotations

import datetime as dt
import itertools
import json
import sqlite3

import chess
import pytest

from blunderprint import daily, mobile, mobile_own, mobile_plan, mobile_widget, own, picks, spot

TODAY = dt.date.today()
LOST_WON_GAME = [0, 0, 400, 400, 400, 400, 400, 400, 0, -500]


def ago(days: int) -> str:
    return (TODAY - dt.timedelta(days=days)).isoformat()


def add_game(con: sqlite3.Connection, n: int, days: int, clock: str = "900+10", analyzed: bool = True,
             evals: list[int] | None = None, result: str = "loss", hung: int = 0, origin: str = "lichess") -> int:
    """A game of yours from some days ago, with White's moves judged as hung pieces for the first `hung` of them."""
    evals = evals or [0] * 10
    sans = ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d3"]
    label = "{}+{}".format(*(int(x) // d for x, d in zip(clock.split("+"), (60, 1), strict=True)))
    cur = con.execute("""INSERT INTO games(hash, source, origin, clock, time_control, pgn, white, black, result, date, time_class,
                                           user_color, user_result, opponent, analyzed, n_blunders)
                         VALUES (?, ?, ?, ?, ?, ?, 'me', 'them', '*', ?, 'rapid', 'white', ?, 'Them', ?, 0)""",
                      (f"h{n}", origin, origin, label, clock, " ".join(sans) + " *", ago(days), result, int(analyzed)))
    game = cur.lastrowid
    assert game is not None
    if analyzed:
        board = chess.Board()
        for ply, san in enumerate(sans):
            before, bad = board.fen(), ply % 2 == 0 and ply // 2 < hung
            move = board.push_san(san)
            con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_before, eval_after, win_drop,
                                             judgement, category) VALUES (?,?,?,?,?,?,?,?,0,?,?)""",
                        (game, ply, "white" if ply % 2 == 0 else "black", san, move.uci(), before, evals[ply], evals[ply + 1],
                         "blunder" if bad else None, "Hung a piece" if bad else None))
    con.commit()
    return game


def did(con: sqlite3.Connection, kind: str, days: int, game: str = "x", right: bool = True, times: int = 1,
        score: int = 1, total: int = 1) -> None:
    for _ in range(times):
        row = own.record(con, kind, game, 0, right, score, total)
        con.execute("UPDATE own_attempts SET date=? WHERE id=?", (ago(days), row))
    con.commit()


def plan_today(con: sqlite3.Connection) -> tuple[int, int]:
    """A week without tasks but today's game and analysis; their ids."""
    con.execute("DELETE FROM plan_tasks")
    ids = [con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) VALUES (?,?,?,?,?,'')",
                       (TODAY.weekday(), i, area, minutes, title)).lastrowid
           for i, (area, minutes, title) in enumerate((("Play", 30, "One slow game"), ("Analysis", 15, "Analyse it")))]
    con.commit()
    return ids[0] or 0, ids[1] or 0


def today() -> dict:
    out = json.loads(mobile.today())
    assert "error" not in out, out
    return out


# ------------------------------------------------------------------ the daily game

@pytest.mark.parametrize(("clock", "origin", "counts"), [
    ("900+10", "lichess", True), ("1800+0", "lichess", True), ("900+0", "lichess", False), ("600+5", "lichess", False),
    ("600+30", "lichess", False), ("600+0", "otb", True)])
def test_a_slow_game_is_15_10_or_longer(con: sqlite3.Connection, clock: str, origin: str, counts: bool) -> None:
    add_game(con, 1, 0, clock=clock, origin=origin)
    assert (daily.played(con, TODAY) is not None) == counts


def test_the_game_and_its_analysis_tick_themselves(con: sqlite3.Connection) -> None:
    play, review = plan_today(con)
    first, second = today()["tasks"]
    assert first["action"] == {"kind": "play", "label": "Play", "game_id": 0} and not first["done"]
    assert second["action"] is None and second["line"] == "Comes after your game."

    game = add_game(con, 1, 0, analyzed=False)
    first, second = today()["tasks"]
    assert first["done"] and first["action"] is None and first["line"] == "15+10 · against Them · lost"
    assert not second["done"] and second["action"] == {"kind": "game", "label": "Open", "game_id": game}

    con.execute("UPDATE games SET analyzed=1 WHERE id=?", (game,))
    assert today()["tasks"][1]["action"] == {"kind": "spot", "label": "Start", "game_id": game}
    did(con, own.SPOT, 0, "h1", score=2, total=3)
    second = today()["tasks"][1]
    assert second["done"] and second["line"] == "Your game against Them · you caught 2 of 3"
    today()
    assert con.execute("SELECT COUNT(*), SUM(minutes) FROM training_log").fetchone()[:] == (2, 45)  # once each
    assert not json.loads(mobile.tick(play, False)).get("error") and today()["tasks"][0]["done"]
    back = json.loads(mobile_plan.plan_tick(review, TODAY.isoformat(), False))
    assert back["toast"] == "That one ticks itself."


def test_minutes_already_logged_become_the_tasks(con: sqlite3.Connection) -> None:
    play, _review = plan_today(con)
    add_game(con, 1, 0)
    con.execute("INSERT INTO training_log(date, area, minutes, task, note) VALUES (?, 'Play', 41, 'Lichess game', ?)",
                (ago(0), "Lichess 15+10 vs Them: loss"))
    con.commit()
    assert today()["tasks"][0]["done"]
    assert [tuple(r) for r in con.execute("SELECT minutes, plan_task FROM training_log")] == [(41, play)]


def test_the_widget_counts_what_ticked_itself(con: sqlite3.Connection) -> None:
    plan_today(con)
    add_game(con, 1, 0)
    assert json.loads(mobile_widget.widget_view())["tasks"] == "1 of 2 tasks done today"


def test_a_game_not_analysed_stays_open_for_two_days(con: sqlite3.Connection) -> None:
    plan_today(con)
    game = add_game(con, 1, 2)
    task = today()["tasks"][1]
    assert task["line"].startswith("Still open from ") and task["action"]["game_id"] == game
    con.execute("UPDATE games SET date=?", (ago(3),))
    assert today()["tasks"][1]["action"] is None


def test_an_analysis_counts_on_the_day_it_is_finished(con: sqlite3.Connection) -> None:
    plan_today(con)
    game = add_game(con, 1, 1)
    spot.keep(con, "h1", {2}, 4)
    con.execute("UPDATE own_attempts SET date=?", (ago(1),))
    g = con.execute("SELECT * FROM games WHERE id=?", (game,)).fetchone()
    spot.finish(con, g, {2}, spot.compare(con, g, {2}), 60)
    assert today()["tasks"][1]["done"]


def test_the_switch_fills_the_week_and_takes_only_its_own_tasks_back(con: sqlite3.Connection) -> None:
    def week() -> list[tuple]:
        return [tuple(r) for r in con.execute("SELECT weekday, sort, area, minutes, title FROM plan_tasks ORDER BY weekday, sort, id")]
    before = week()
    on = json.loads(mobile_plan.plan_daily(True))
    assert on["daily"]["on"] and on["toast"]
    for day in range(7):
        areas = [r[2] for r in week() if r[0] == day]
        assert areas.count("Play") >= 1 and areas.count("Analysis") >= 1
    again = week()
    daily.set_every_day(con, True)
    assert week() == again
    off = json.loads(mobile_plan.plan_daily(False))
    assert not off["daily"]["on"] and week() == before


# ------------------------------------------------------------------ picked for you

def test_nothing_is_picked_without_an_analysed_game(con: sqlite3.Connection) -> None:
    assert today()["pick"] is None
    add_game(con, 1, 0, evals=LOST_WON_GAME)  # today's game counts from tomorrow on
    assert today()["pick"] is None


def test_hung_pieces_ask_for_whats_hanging(con: sqlite3.Connection) -> None:
    for n in range(3):
        add_game(con, n, 1, hung=2)
    pick = today()["pick"]
    assert pick["kind"] == own.HANGING and pick["button"] == "Start"
    assert pick["line"] == "You hung 6 pieces in your last 3 games. 5 positions."


def test_a_won_game_that_got_away_asks_to_be_played_out(con: sqlite3.Connection) -> None:
    game = add_game(con, 1, 1, evals=LOST_WON_GAME)
    pick = today()["pick"]
    assert pick["kind"] == own.PLAYOUT and pick["game_id"] == game
    assert pick["line"].startswith("You stood +4.0 against Them on ")


def test_a_position_not_won_waits_longer_after_each_try(con: sqlite3.Connection) -> None:
    add_game(con, 1, 20, evals=LOST_WON_GAME)

    def offered() -> bool:
        return any(p.kind == own.PLAYOUT for p in picks.ranked(con, TODAY))
    did(con, own.PLAYOUT, 1, "h1", right=False)
    assert not offered()
    con.execute("UPDATE own_attempts SET date=?", (ago(2),))
    assert offered()
    did(con, own.PLAYOUT, 2, "h1", right=False)
    assert not offered()
    con.execute("UPDATE own_attempts SET date=?", (ago(4),))
    assert offered()
    did(con, own.PLAYOUT, 4, "h1", right=True)
    assert not offered()


def test_good_answers_make_whats_hanging_rarer(con: sqlite3.Connection) -> None:
    add_game(con, 1, 1, hung=1)

    def score(right: bool) -> float:
        con.execute("DELETE FROM own_attempts")
        did(con, own.HANGING, 3, right=right, times=10)
        return next(p.score for p in picks.ranked(con, TODAY) if p.kind == own.HANGING)
    assert score(True) < score(False)


def test_the_three_take_turns(con: sqlite3.Connection) -> None:
    for n in range(12):
        add_game(con, n, 5 + n, evals=LOST_WON_GAME, hung=1)
    seen = []
    for ahead in range(9):
        day = TODAY + dt.timedelta(days=ahead)
        best = picks.ranked(con, day)[0]
        game = con.execute("SELECT hash FROM games WHERE id=?", (best.game_id,)).fetchone()
        did(con, best.kind, -ahead, game[0] if game else "x")
        seen.append(best.kind)
    assert set(seen[:3]) == set(picks.TITLES) and all(a != b for a, b in itertools.pairwise(seen))


def test_the_pick_stays_all_day_and_says_how_it_went(con: sqlite3.Connection) -> None:
    for n in range(3):
        add_game(con, n, 4, hung=2)
    did(con, own.HANGING, 0, times=2)
    pick = today()["pick"]
    assert pick["line"] == "2 of 5 positions done." and pick["button"] == "Go on" and not pick["done"]
    did(con, own.HANGING, 0, right=False, times=3)
    pick = today()["pick"]
    assert pick["line"] == "2 of 5 right." and pick["button"] == "" and pick["done"] and pick["minutes_text"] == "Done"


def test_the_daily_analysis_is_not_the_pick(con: sqlite3.Connection) -> None:
    add_game(con, 1, 0)
    old = add_game(con, 2, 6)
    did(con, own.SPOT, 0, "h1")
    pick = today()["pick"]
    assert not pick["done"]
    assert any(p.kind == own.SPOT and p.game_id == old for p in picks.ranked(con, TODAY))


def test_play_it_out_opens_the_picked_position(con: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    game = add_game(con, 1, 1, evals=LOST_WON_GAME)
    out = json.loads(mobile_own.own_open(own.PLAYOUT, game))
    assert out["board"] is not None and out["heading"] == "You are White. Win this."
