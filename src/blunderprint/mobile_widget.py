"""The home-screen card (an Android widget): the drill cards due today and today's plan tasks, in the words the card
shows. Tapping the card opens the app on Today. Every public function returns a JSON string (phone.answer). No Qt
here."""
from __future__ import annotations

import datetime as dt
import sqlite3

from . import daily, db, phone, training

TITLE = "Blunderprint"


def _today() -> dt.date:
    return dt.date.today()  # a seam: the tests put another day in


def cards_words(due: int) -> str:
    """'6 cards due', '1 card due' or 'No cards due'."""
    if due == 0:
        return "No cards due"
    return f"{due} card{'s' if due != 1 else ''} due"


def tasks_words(done: int, planned: int) -> str:
    """'1 of 3 tasks done today', 'Nothing planned today' on a rest day."""
    if planned == 0:
        return "Nothing planned today"
    return f"{done} of {planned} task{'s' if planned != 1 else ''} done today"


def _task_counts(con: sqlite3.Connection, day: dt.date) -> tuple[int, int]:
    """(tasks done today, tasks planned for this weekday), as Today counts them."""
    planned = {r[0] for r in con.execute("SELECT id FROM plan_tasks WHERE weekday=?", (day.weekday(),))}
    done = {r[0] for r in con.execute("SELECT plan_task FROM training_log WHERE date=? AND plan_task IS NOT NULL",
                                      (day.isoformat(),))}
    return len(planned & done), len(planned)


@phone.answer
def widget_view() -> dict:
    """The card's three lines: its title, the cards due and the tasks of the day."""
    con = db.db()
    day = _today()
    daily.settle(con, day)
    done, planned = _task_counts(con, day)
    own, missed = training.due_counts(con, training.stored_level(con))  # as the phone's Drill counts them
    return {"title": TITLE, "cards": cards_words(own + missed), "tasks": tasks_words(done, planned)}
