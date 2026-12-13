"""Endgames: positions, outcome rules, records, mastery and milestones. Tablebase checks need the network."""
from __future__ import annotations

import random
import sqlite3

import chess
import pytest

from blunderprint import db, endgames, plan


def test_new_database_has_the_endgame_table_and_milestones(con: sqlite3.Connection):
    assert con.execute("SELECT COUNT(*) FROM endgame_attempts").fetchone()[0] == 0
    titles = {r[0] for r in con.execute("SELECT title FROM milestones")}
    assert {plan.KQK_MILESTONE, plan.KRK_MILESTONE} <= titles


@pytest.mark.parametrize("pos", endgames.POSITIONS, ids=lambda p: p.id)
def test_curated_positions_are_valid(pos):
    assert chess.Board(pos.fen).is_valid()


@pytest.mark.parametrize("topic", ["kqk", "krk"])
def test_random_positions(topic):
    rng = random.Random(1)
    for _ in range(200):
        b = chess.Board(endgames.random_position(topic, rng).fen)
        assert b.is_valid() and b.turn == chess.WHITE and not b.is_game_over(), b.fen()


def test_outcome_rules():
    kqk = endgames.random_position("kqk", random.Random(1))
    mate = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
    mate.push_san("Qg7#")
    assert endgames.outcome(mate, kqk, 5, False) == ("success", "Checkmate.")

    stale = chess.Board("7k/8/6K1/8/8/8/8/5Q2 w - - 0 1")
    stale.push_san("Qf7")
    result = endgames.outcome(stale, kqk, 5, False)
    assert result is not None and result[0] == "fail"

    phil = endgames.POSITION["philidor"]
    held = endgames.outcome(chess.Board(phil.fen), phil, endgames.HOLD_MOVES, False)
    assert held is not None and held[0] == "success"
    assert endgames.outcome(chess.Board(phil.fen), phil, 3, False) is None

    luc = endgames.POSITION["lucena"]
    promoted = endgames.outcome(chess.Board(luc.fen), luc, 5, True)
    assert promoted is not None and promoted[0] == "success"


def test_describe_pieces():
    p = endgames.POSITION["kpk-front"]
    assert endgames.describe_pieces(chess.Board(p.fen)) == "White Kd3, Pd2 · Black Kd6"


def test_streaks_mastery_and_milestones(con: sqlite3.Connection):
    kqk = endgames.random_position("kqk", random.Random(1))
    for _ in range(3):
        endgames.record(con, kqk, kqk.fen, True, True, 9, 8, "Checkmate.")
    assert endgames.streak(con, "kqk") == 3
    assert endgames.mastered(con, "kqk")
    assert endgames.tick_milestone(con, "kqk") == plan.KQK_MILESTONE
    assert endgames.tick_milestone(con, "kqk") is None
    assert endgames.next_topic(con) == "krk"

    endgames.record(con, endgames.random_position("krk"), kqk.fen, True, True, 20, None, "")
    endgames.record(con, endgames.random_position("krk"), kqk.fen, True, False, 20, None, "")
    assert endgames.streak(con, "krk") == 0  # a success with a hint or takeback breaks the streak

    for pid in ("kpk-front", "kpk-tempo", "kpk-opposition", "kpk-diagonal"):
        endgames.record(con, endgames.POSITION[pid], "x", True, True, 3, None, "")
    assert not endgames.mastered(con, "kpk")
    endgames.record(con, endgames.POSITION["kpk-square"], "x", True, True, 3, None, "")
    assert endgames.mastered(con, "kpk")


def test_session_logging(con: sqlite3.Connection):
    assert endgames.finish_session(con, 4, 3, 17.4)
    assert endgames.finish_session(con, 0, 0, 5) == ""


def test_old_endgame_texts_are_migrated(con: sqlite3.Connection):
    con.execute("UPDATE plan_tasks SET detail=? WHERE area='Endgame'", (plan.ENDGAME_V1,))
    con.execute("UPDATE milestones SET title=? WHERE title=?",
                ("Mate with K+R vs K against Fritz, 3 times in a row", plan.KRK_MILESTONE))
    con.commit()
    db.init(con)
    assert con.execute("SELECT COUNT(*) FROM plan_tasks WHERE detail=?", (plan.ENDGAME_V1,)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM milestones WHERE title=?", (plan.KRK_MILESTONE,)).fetchone()[0] == 1


# ------------------------------------------------------------------------------- tablebase (network)

@pytest.mark.network
@pytest.mark.parametrize("pos", endgames.POSITIONS, ids=lambda p: p.id)
def test_tablebase_agrees_with_each_positions_goal(pos):
    b = chess.Board(pos.fen)
    pr = endgames.probe(b)
    assert endgames.result_for(pos.player, b, pr) == pos.goal
    assert pr.best in b.legal_moves


@pytest.mark.network
def test_tablebase_sees_a_slip():
    p = endgames.POSITION["kpk-front"]
    b = chess.Board(p.fen)
    b.push_san("Kc2")
    res = endgames.result_for(p.player, b, endgames.probe(b))
    assert res == "draw" and endgames.worse(res, "win")
    b = chess.Board(p.fen)
    b.push_san("Kd4")
    res = endgames.result_for(p.player, b, endgames.probe(b))
    assert res == "win" and not endgames.worse(res, "win")
