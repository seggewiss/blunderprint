"""The adaptive drill schedule (FSRS), the review log, undo and regrade, suspended cards and the daily limit."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

import pytest

from blunderprint import analysis, db, pgnio, puzzles, srs, stats

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.12.10"]
[White "OpponentOne"]
[Black "TestPlayer"]
[Result "0-1"]

1. Nf3 d5 2. d4 Nf6 3. b3 e6 4. c4 Bb4+ 0-1
"""


@pytest.fixture
def card(con: sqlite3.Connection) -> tuple[int, int]:
    new, _, _ = pgnio.import_text(con, PGN, ["TestPlayer"])
    con.execute("INSERT INTO drill(game_id, ply, due) VALUES (?, 3, ?)", (new[0], db.today()))
    con.commit()
    return new[0], 3


def test_recall_is_ninety_percent_after_stability_days():
    assert srs.recall(10, 10) == pytest.approx(0.9)
    assert srs.recall(0, 10) == pytest.approx(1.0)
    assert srs.interval_for(10, 0.9) == 10
    assert srs.interval_for(10, 0.95) < 10 < srs.interval_for(10, 0.8)


def test_first_answers_follow_the_grade():
    days = srs.intervals(None, 0)
    assert days[srs.AGAIN] == 1
    assert days[srs.AGAIN] <= days[srs.HARD] < days[srs.GOOD] < days[srs.EASY]
    assert srs.first_state(srs.AGAIN).difficulty > srs.first_state(srs.EASY).difficulty


def test_stability_grows_on_success_and_drops_on_a_lapse():
    s = srs.first_state(srs.GOOD)
    good = srs.next_state(s, srs.GOOD, round(s.stability))
    assert good.stability > s.stability
    again = srs.next_state(good, srs.AGAIN, round(good.stability))
    assert again.stability < good.stability and again.difficulty > good.difficulty
    hard, easy = (srs.next_state(good, g, round(good.stability)) for g in (srs.HARD, srs.EASY))
    assert hard.stability < srs.next_state(good, srs.GOOD, round(good.stability)).stability < easy.stability


def test_spread_picks_the_quietest_nearby_day():
    assert srs.spread(2, {2: 50}) == 2  # short intervals stay
    assert srs.spread(10, {}) == 10
    assert srs.spread(10, {9: 5, 10: 8, 11: 1}) == 11
    assert srs.spread(10, {9: 1, 10: 8, 11: 1}) == 9  # a tie goes to the earlier day


def test_review_logs_and_schedules_a_game_card(con, card):
    r = srs.review(con, "game", card, srs.GOOD, hints=0, seconds=12.5)
    row = con.execute("SELECT * FROM drill WHERE game_id=? AND ply=?", card).fetchone()
    assert row["due"] == r.due and row["interval"] == r.interval == 3
    assert (row["attempts"], row["successes"]) == (1, 1)
    log = con.execute("SELECT * FROM drill_reviews").fetchone()
    game_hash = con.execute("SELECT hash FROM games WHERE id=?", (card[0],)).fetchone()[0]
    assert (log["kind"], log["game_hash"], log["ply"], log["grade"], log["seconds"]) == ("game", game_hash, 3, 3, 12.5)
    assert len(log["uid"]) == 36 and log["uid"][14] == "7"  # a UUID version 7
    assert json.loads(log["prev"])["attempts"] == 0


def test_undo_puts_the_card_back(con, card):
    before = dict(con.execute("SELECT * FROM drill WHERE game_id=? AND ply=?", card).fetchone())
    r = srs.review(con, "game", card, srs.AGAIN)
    srs.undo(con, r.id)
    after = dict(con.execute("SELECT * FROM drill WHERE game_id=? AND ply=?", card).fetchone())
    assert after == before
    assert con.execute("SELECT COUNT(*) FROM drill_reviews").fetchone()[0] == 0


def test_regrade_keeps_one_review_with_the_players_grade(con, card):
    r = srs.review(con, "game", card, srs.GOOD)
    easy = srs.regrade(con, r.id, srs.EASY)
    assert easy is not None and easy.interval > r.interval
    rows = con.execute("SELECT grade, auto FROM drill_reviews").fetchall()
    assert [tuple(x) for x in rows] == [(srs.EASY, 0)]


def test_cards_from_the_fixed_steps_keep_their_interval(con, card):
    con.execute("UPDATE drill SET interval=14, attempts=3, successes=3, last_seen=? WHERE game_id=? AND ply=?",
                ((dt.date.today() - dt.timedelta(days=14)).isoformat(), *card))
    days = srs.preview(con, "game", card)
    assert days[srs.GOOD] > 14  # remembered after 14 days: it comes back later than that


def test_analysis_schedule_still_returns_the_due_date(con, card):
    due = analysis.schedule(con, card[0], card[1], False)
    assert due == (dt.date.today() + dt.timedelta(days=1)).isoformat()


def test_grade_for():
    assert srs.grade_for(first_try=True, hints=0, gave_up=False) == srs.GOOD
    assert srs.grade_for(first_try=True, hints=2, gave_up=False) == srs.HARD
    assert srs.grade_for(first_try=False, hints=0, gave_up=False) == srs.AGAIN
    assert srs.grade_for(first_try=True, hints=0, gave_up=True) == srs.AGAIN


def test_suspended_cards_and_the_daily_limit(con, card):
    assert stats.drill_due(con) == 1
    srs.suspend(con, "game", card, "not human")
    assert stats.drill_due(con) == 0 and srs.suspended_count(con) == 1
    srs.unsuspend_all(con)
    db.put("drill_daily_limit", "1")
    srs.review(con, "game", card, srs.AGAIN)  # back tomorrow, and today's limit is used up
    con.execute("UPDATE drill SET due=? WHERE game_id=? AND ply=?", (db.today(), *card))
    assert stats.drill_due(con) == 0 and stats.drill_due(con, capped=False) == 1
    assert srs.left_today(con) == 0
    db.put("drill_daily_limit", "0")
    assert srs.left_today(con) is None


def test_puzzle_repeat_and_undo(con):
    puzzles.store(con, {"id": "abc12", "fen": "8/8/8/8/8/8/8/K6k w - - 0 1", "moves": "a1a2", "setup": 0, "rating": 1500,
                        "themes": "mateIn1", "url": "https://lichess.org/training/abc12"})
    puzzles.record(con, "abc12", "mateIn1", False, False, 5.0)
    r = puzzles.repeat(con, "abc12", srs.GOOD)
    assert con.execute("SELECT COUNT(*) FROM puzzle_attempts WHERE source='repeat'").fetchone()[0] == 1
    puzzles.undo_repeat(con, r.id)
    assert con.execute("SELECT COUNT(*) FROM puzzle_attempts WHERE source='repeat'").fetchone()[0] == 0
    assert con.execute("SELECT attempts FROM puzzle_drill WHERE puzzle_id='abc12'").fetchone()[0] == 0


def test_old_databases_get_the_new_columns(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE drill (game_id INTEGER, ply INTEGER, due TEXT, interval INTEGER DEFAULT 0, "
                "attempts INTEGER DEFAULT 0, successes INTEGER DEFAULT 0, last_seen TEXT, PRIMARY KEY (game_id, ply))")
    old.commit()
    old.close()
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    db.init(con)
    cols = {r[1] for r in con.execute("PRAGMA table_info(drill)")}
    assert {"stability", "difficulty", "suspended"} <= cols
    con.close()
