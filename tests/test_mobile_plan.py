"""The phone's Plan (mobile_plan.py) on a throwaway database: the week's days and their tasks, ticks for today and the
past days of this week (none ahead, none in another week), the toasts, and the focus's button."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

import chess
import pytest

from blunderprint import db, mobile_plan, pgnio, plan

WEDNESDAY = dt.date(2026, 12, 23)  # the week is Monday 21 to Sunday 27 December
PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""


@pytest.fixture
def wednesday(monkeypatch: pytest.MonkeyPatch) -> dt.date:
    monkeypatch.setattr(mobile_plan, "_today", lambda: WEDNESDAY)
    return WEDNESDAY


def _screen() -> dict:
    return json.loads(mobile_plan.plan_screen())


def _ticked(con: sqlite3.Connection, day: str) -> list[tuple]:
    return [tuple(r) for r in con.execute("SELECT date, plan_task FROM training_log WHERE date=?", (day,))]


def test_the_week_runs_monday_to_sunday(con: sqlite3.Connection, wednesday: dt.date) -> None:
    screen = _screen()
    assert screen["title"] == "Plan" and screen["footer"] == "Change your week on your PC: Plan › Week."
    assert screen["toast"] == "" and screen["sub"].startswith("Your week · ") and screen["sub"].endswith(" min")
    days = screen["days"]
    assert [d["name"] for d in days] == ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    assert days[0]["date"] == "2026-12-21" and days[6]["date"] == "2026-12-27"
    assert [d["today"] for d in days] == [False, False, True, False, False, False, False]
    assert days[0]["minutes_text"] == "60 min" and len(days[0]["tasks"]) == 4


def test_rest_days_and_tickable_days(con: sqlite3.Connection, wednesday: dt.date) -> None:
    for d in _screen()["days"]:
        assert (d["minutes_text"] == "Rest day") == (not d["tasks"])
        for t in d["tasks"]:
            assert t["tickable"] == (d["date"] <= "2026-12-23")  # today and the past days, not the days ahead
            assert t["minutes_text"].endswith(" min") and t["line2"].count(" · ") >= 1


def test_ticking_today_writes_the_log_and_says_so(con: sqlite3.Connection, wednesday: dt.date) -> None:
    day = _screen()["days"][2]
    task = day["tasks"][0]
    screen = json.loads(mobile_plan.plan_tick(task["id"], day["date"], True))
    assert screen["toast"] == f"Ticked off: {task['title']}"
    assert next(t for t in screen["days"][2]["tasks"] if t["id"] == task["id"])["done"] is True
    assert _ticked(con, "2026-12-23") == [("2026-12-23", task["id"])]
    back = json.loads(mobile_plan.plan_tick(task["id"], day["date"], False))
    assert back["toast"] == f"Not done: {task['title']}"
    assert next(t for t in back["days"][2]["tasks"] if t["id"] == task["id"])["done"] is False
    assert _ticked(con, "2026-12-23") == []


def test_a_past_day_of_this_week_can_be_ticked(con: sqlite3.Connection, wednesday: dt.date) -> None:
    monday = _screen()["days"][0]
    task = monday["tasks"][0]
    screen = json.loads(mobile_plan.plan_tick(task["id"], monday["date"], True))
    assert screen["toast"] == f"Ticked off: {task['title']}"
    assert _ticked(con, "2026-12-21") == [("2026-12-21", task["id"])]
    assert next(t for t in screen["days"][0]["tasks"] if t["id"] == task["id"])["done"] is True


def test_days_ahead_other_weeks_and_other_days_are_refused(con: sqlite3.Connection, wednesday: dt.date) -> None:
    days = _screen()["days"]
    friday_task = days[4]["tasks"][0]
    assert json.loads(mobile_plan.plan_tick(friday_task["id"], days[4]["date"], True))["error"] == "error"
    monday_task = days[0]["tasks"][0]
    assert json.loads(mobile_plan.plan_tick(monday_task["id"], "2026-12-22", True))["error"] == "error"  # a Tuesday
    assert json.loads(mobile_plan.plan_tick(monday_task["id"], "2026-12-14", True))["error"] == "error"  # last week
    assert con.execute("SELECT COUNT(*) FROM training_log").fetchone()[0] == 0


def test_the_focus_without_cards_offers_puzzles(con: sqlite3.Connection, wednesday: dt.date) -> None:
    focus = _screen()["focus"]
    assert focus["action"]["kind"] == "puzzles" and focus["action"]["label"] == "10 puzzles on this theme"
    assert focus["action"]["arg"] != ""


def test_the_focus_with_cards_offers_practice(con: sqlite3.Connection, wednesday: dt.date) -> None:
    gid = pgnio.import_text(con, PGN, ["TestPlayer"])[0][0]
    con.execute("UPDATE games SET analyzed=1 WHERE id=?", (gid,))
    con.execute("""INSERT INTO moves(game_id, ply, color, san, uci, fen_before, eval_before, eval_after, best_uci,
                                     best_san, best_line, reply_line, judgement, category)
                   VALUES (?, 3, 'black', 'Nf6', 'g8f6', ?, 20, 150, 'c8f5', 'Bf5', '2... Bf5 3. c4', '3. c4 e6',
                           'mistake', 'Hung a piece')""", (gid, chess.STARTING_FEN))
    con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?, 3, ?)", (gid, db.today()))
    con.commit()
    focus = _screen()["focus"]
    assert focus["title"] == plan.FOCUS["Hung a piece"][0]
    assert focus["action"] == {"kind": "drill", "label": "Practise · 1 card", "arg": "Hung a piece"}


def test_milestones_count_themselves_and_the_others_tick_by_hand(con):
    from blunderprint import plan as plan_words
    rows = {r["title"]: r for r in json.loads(mobile_plan.plan_screen())["milestones"]["rows"]}
    slow = rows[plan_words.SLOW_GAMES_MILESTONE]
    assert slow["line"] == "0 of 30 analysed" and slow["share"] == 0 and not slow["tickable"]
    book = rows["Read one beginner's strategy book cover to cover"]
    assert book["tickable"] and book["line"] == "" and book["share"] is None
    screen = json.loads(mobile_plan.plan_milestone(book["id"], True))
    assert screen["toast"].startswith("Milestone reached: Read one")
    assert screen["milestones"]["text"].startswith("1 of 12 done.")
    json.loads(mobile_plan.plan_milestone(book["id"], False))
    assert con.execute("SELECT done, done_date FROM milestones WHERE id=?", (book["id"],)).fetchone()[:] == (0, None)
    assert json.loads(mobile_plan.plan_milestone(slow["id"], True))["error"] == "error"

    for n in range(30):
        con.execute("""INSERT INTO games(hash, source, pgn, white, black, result, date, time_class, user_color, user_result,
                                         analyzed, n_blunders)
                       VALUES (?, 'lichess', '*', 'me', 'x', '1-0', '2026-12-01', 'rapid', 'white', 'win', 1, ?)""",
                    (f"m{n}", n % 2))
    con.commit()
    reached = json.loads(mobile_plan.plan_screen())
    assert reached["toast"].startswith("Milestone reached: ")
    rows = {r["title"]: r for r in reached["milestones"]["rows"]}
    assert rows[plan_words.SLOW_GAMES_MILESTONE]["done"] and rows[plan_words.BLUNDERS_MILESTONE]["done"]
    assert json.loads(mobile_plan.plan_screen())["toast"] == ""
