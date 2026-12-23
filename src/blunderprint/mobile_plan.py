"""The phone's Plan screen: this week's tasks day by day, ticked off here or on the PC, and this week's focus. The
switch for a daily game (daily.py) is the one change to the week made here; the rest stays on the PC (the footer
says so). A day that's still to come has no tick box. Ticks write training_log the way mobile.tick does for today.
Every public function returns a JSON string (phone.answer). No Qt here."""
from __future__ import annotations

import datetime as dt
import sqlite3

from . import books, coach, daily, db, milestones, phone, plan, praise, puzzles, scope, stats

FOOTER = "Change your week on your PC: Plan › Week."
THEME_BUTTON = "10 puzzles on this theme"


def _first_sentence(text: str) -> str:
    """The desktop's rule for the focus card: one sentence."""
    text = (text or "").strip()
    return text.split(". ")[0].rstrip(".") + "." if text else ""


def _today() -> dt.date:
    return dt.date.today()  # a seam: the tests put another day in


def _week(today: dt.date) -> list[dt.date]:
    start = stats.monday(today)
    return [start + dt.timedelta(days=i) for i in range(7)]


def _focus(con: sqlite3.Connection) -> dict:
    """This week's focus, as Today shows it: the coach's review when there is one, else the most common mistake.
    Its button: 'Practise · N cards' on that category's cards, else 10 puzzles on the theme (ui/today.py)."""
    row, review = coach.latest_review(con)
    category = ""
    if review and row is not None:
        title, text = review.get("headline", ""), _first_sentence(review.get("focus_this_week", ""))
    else:
        f = stats.focus(con)
        category = f[0] if f else "Hung a piece"
        title, advice, _theme = plan.FOCUS[category]
        text = _first_sentence(advice)
        category = category if f else ""
    action = {"kind": "", "label": "", "arg": ""}
    if category:
        cond, params = scope.where(con)
        n = con.execute(f"""SELECT COUNT(*) FROM drill d JOIN moves m ON m.game_id=d.game_id AND m.ply=d.ply
                            JOIN games g ON g.id=d.game_id
                            WHERE d.suspended IS NULL AND COALESCE(m.user_category, m.category)=? AND {cond}""",
                        (category, *params)).fetchone()[0]
        if n:
            action = {"kind": "drill", "label": f"Practise · {n} card{'s' if n != 1 else ''}", "arg": category}
    if not action["kind"]:
        themes, _why = puzzles.focus_themes(con)
        action = {"kind": "puzzles", "label": THEME_BUTTON, "arg": ",".join(themes)}
    return {"title": title, "text": text, "action": action}


def _milestones(con: sqlite3.Connection, phase: int) -> dict:
    """Your phase's milestones: the ones the app counts with how far they are, the others to tick by hand."""
    rows = []
    for r in con.execute("SELECT * FROM milestones WHERE phase=? ORDER BY sort", (phase,)):
        c = milestones.count(con, r["title"])
        done = bool(r["done"])
        line = f"Done {praise.day_text(r['done_date'])}" if done and r["done_date"] else "Done" if done else c.line if c else ""
        rows.append({"id": r["id"], "title": r["title"], "line": line, "done": done, "tickable": c is None,
                     "share": c.share if c is not None and not done else None})
    n = sum(r["done"] for r in rows)
    return {"title": f"Milestones · {plan.PHASES[phase][0]}", "text": f"{n} of {len(rows)} done. Those with a bar count themselves.",
            "rows": rows}


def _screen(con: sqlite3.Connection, toast: str = "") -> dict:
    today = _today()
    phase = int(db.get("phase", con) or 1)
    daily.settle(con, today)
    reached = milestones.tick_reached(con, phase)
    if reached and not toast:
        toast = f"Milestone reached: {reached[0]}"
    by_weekday: dict[int, list[sqlite3.Row]] = {i: [] for i in range(7)}
    for t in con.execute("SELECT * FROM plan_tasks ORDER BY weekday, sort, id"):
        by_weekday[t["weekday"]].append(t)
    days = []
    for i, day in enumerate(_week(today)):
        tasks = by_weekday[i]
        done = {r[0] for r in con.execute("SELECT plan_task FROM training_log WHERE date=? AND plan_task IS NOT NULL",
                                          (day.isoformat(),))}
        minutes = sum(t["minutes"] for t in tasks)
        days.append({
            "name": plan.WEEKDAYS[i],
            "date": day.isoformat(),
            "today": day == today,
            "minutes_text": f"{minutes} min" if minutes else "Rest day",
            "tasks": [{
                "id": t["id"],
                "title": t["title"],
                "line2": " · ".join(x for x in (t["area"], _first_sentence(t["detail"] or "")) if x),
                "minutes_text": f"{t['minutes']} min",
                "tickable": day <= today,
                "done": t["id"] in done,
            } for t in tasks],
        })
    return {
        "title": "Plan",
        "sub": f"Your week · {stats.planned_week(con)} min",
        "focus": _focus(con),
        "days": days,
        "daily": daily.switch(con),
        "books_line": books.next_line(con),
        "milestones": _milestones(con, phase),
        "footer": FOOTER,
        "toast": toast,
    }


@phone.answer
def plan_screen() -> dict:
    """The Plan screen: the week's days and tasks, and this week's focus."""
    return _screen(db.db())


@phone.answer
def plan_tick(task_id: int, date: str, done: bool) -> dict:
    """Ticks a task off on one day of this week (up to today), or takes the tick back: mobile.tick's rule, for that
    day. The toast says what happened."""
    con = db.db()
    today = _today()
    day = dt.date.fromisoformat(date)
    if day not in _week(today) or day > today:
        raise ValueError("That day can't be ticked off yet.")
    task = con.execute("SELECT * FROM plan_tasks WHERE id=?", (task_id,)).fetchone()
    if task is None or task["weekday"] != day.weekday():
        raise ValueError("That task isn't planned for that day.")
    if not done and day == today and daily.counted(con, task_id, day):
        return _screen(con, "That one ticks itself.")
    con.execute("DELETE FROM training_log WHERE date=? AND plan_task=?", (day.isoformat(), task_id))
    if done:
        con.execute("INSERT INTO training_log(date, area, minutes, task, plan_task) VALUES (?,?,?,?,?)",
                    (day.isoformat(), task["area"], task["minutes"], task["title"], task["id"]))
    con.commit()
    return _screen(con, f"Ticked off: {task['title']}" if done else f"Not done: {task['title']}")


@phone.answer
def plan_daily(on: bool) -> dict:
    """A slow game and its analysis on every day of the week, or only on the days that had them."""
    con = db.db()
    daily.set_every_day(con, on)
    return _screen(con, "Every day has a 15+10 game now." if on else "Back to the week as it was.")


@phone.answer
def plan_milestone(milestone_id: int, done: bool) -> dict:
    """Ticks a milestone off by hand, or takes the tick back. Not the ones the app counts."""
    con = db.db()
    row = con.execute("SELECT title FROM milestones WHERE id=?", (milestone_id,)).fetchone()
    if row is None or row["title"] in milestones.COUNTED:
        raise ValueError("That milestone can't be ticked here.")
    milestones.set_done(con, milestone_id, done)
    return _screen(con, f"Milestone reached: {row['title']}" if done else f"Not done: {row['title']}")
