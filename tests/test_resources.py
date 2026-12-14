"""Books and courses on the resource list, and plan changes the coach proposes in the chat."""
from __future__ import annotations

import json
import sqlite3

import pytest

from blunderprint import coach, resources


def test_resources_round_trip_and_reach_the_coach(con: sqlite3.Connection):
    rid = resources.add(con, "  Play Winning   Chess ", "Yasser Seirawan", "Book", "Working on it", "chapter 3")
    resources.add(con, "Schach lernen Stufe 1", kind="Workbook", status="Finished")
    resources.update(con, rid, "progress", "chapter 4")
    rows = resources.all_rows(con)
    assert [r["title"] for r in rows] == ["Play Winning Chess", "Schach lernen Stufe 1"]
    snap = coach.snapshot(con)
    assert "Play Winning Chess by Yasser Seirawan (book): working on it; where they are / notes: chapter 4" in snap
    assert "Schach lernen Stufe 1 (workbook): finished" in snap
    resources.delete(con, [rid])
    assert len(resources.all_rows(con)) == 1


def test_resources_reject_bad_values(con: sqlite3.Connection):
    with pytest.raises(ValueError):
        resources.add(con, "   ")
    rid = resources.add(con, "A book", kind="Magazine")
    assert resources.all_rows(con)[0]["kind"] == "Other"
    for column, value in (("title", ""), ("status", "Lost"), ("id", "3")):
        with pytest.raises(ValueError):
            resources.update(con, rid, column, value)


def test_not_for_now_tells_the_coach_to_leave_it_out(con: sqlite3.Connection):
    rid = resources.add(con, "Play Winning Chess", "Yasser Seirawan")
    resources.update(con, rid, "status", resources.NOT_FOR_NOW)
    assert "Play Winning Chess by Yasser Seirawan (book): NOT FOR NOW" in coach.snapshot(con)


def test_empty_resource_list_is_said(con: sqlite3.Connection):
    assert "(none listed)" in coach.snapshot(con)


def _answer(changes) -> str:
    return f"Here's the idea.\n\n{coach.CHANGES_FENCE}\n{json.dumps(changes)}\n```\n"


def test_plan_changes_are_read_from_a_chat_answer(con: sqlite3.Connection):
    task = con.execute("SELECT * FROM plan_tasks ORDER BY id LIMIT 1").fetchone()
    text = _answer([{"action": "change", "task_id": task["id"], "detail": "Stufe 2, lesson 4", "reason": "r"},
                    {"action": "add", "weekday": "2", "area": "Strategy", "minutes": 20, "title": "Seirawan"},
                    {"action": "explode"}])
    assert coach.shown_text(text) == "Here's the idea."
    changes = coach.plan_changes_in(text)
    assert [c["action"] for c in changes] == ["change", "add"]
    assert changes[0]["weekday"] == -1 and changes[0]["minutes"] == 0
    assert changes[1]["weekday"] == 2
    coach.apply_change(con, changes[0])
    assert con.execute("SELECT detail FROM plan_tasks WHERE id=?", (task["id"],)).fetchone()[0] == "Stufe 2, lesson 4"
    coach.apply_change(con, changes[1])
    assert con.execute("SELECT COUNT(*) FROM plan_tasks WHERE title='Seirawan'").fetchone()[0] == 1


def test_broken_or_missing_blocks_give_no_changes():
    assert coach.plan_changes_in("No changes needed.") == []
    assert coach.plan_changes_in(f"x {coach.CHANGES_FENCE}\n[{{not json\n```") == []


def test_follow_up_questions_carry_the_current_plan(con: sqlite3.Connection):
    first = [{"role": "user", "content": "Hi"}]
    assert coach.with_current_plan(con, first) == first
    messages = first + [
        {"role": "assistant", "content": "ok", "plan_changes": [{"summary": "Remove X"}], "applied": [0]},
        {"role": "user", "content": "And now?"}]
    sent = coach.with_current_plan(con, messages)
    assert all(set(m) == {"role", "content"} for m in sent)
    assert "Plan changes I applied in this conversation: Remove X" in sent[-1]["content"]
    assert "Current weekly plan" in sent[-1]["content"]
    assert messages[-1]["content"] == "And now?"  # the stored conversation is unchanged


def test_chat_instructions_format():
    text = coach.system_text("snap", chat=True)
    assert "Workbook, Puzzles" in text and '[{"action": "change"' in text
