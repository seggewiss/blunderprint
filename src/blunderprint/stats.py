"""Progress statistics computed from the database."""
from __future__ import annotations

import datetime as dt
import sqlite3
from collections import Counter, defaultdict

from . import db, human, scope, srs

PIECES = ("queen", "rook", "bishop", "knight", "pawn")


def user_games(con: sqlite3.Connection, time_class: str = "all", last: int | None = None,
               analyzed_only: bool = False) -> list[sqlite3.Row]:
    """Your games that count (scope.py), oldest first."""
    cond, params = scope.where(con)
    q = f"SELECT g.* FROM games g WHERE {cond}"
    if time_class and time_class != "all":
        q += " AND g.time_class=?"
        params.append(time_class)
    if analyzed_only:
        q += " AND g.analyzed=1"
    q += " ORDER BY g.date, g.end_time, g.id"
    rows = con.execute(q, params).fetchall()
    if last:
        rows = rows[-last:]
    return rows


def rolling(values: list[float], window: int = 10) -> list[float]:
    out = []
    for i in range(len(values)):
        chunk = values[max(0, i - window + 1): i + 1]
        out.append(sum(chunk) / len(chunk))
    return out


def short_date(iso: str) -> str:
    try:
        d = dt.date.fromisoformat(iso)
        return d.strftime("%d %b %y").lstrip("0")
    except ValueError:
        return iso


def rating_series(con: sqlite3.Connection, time_class: str = "all", last: int | None = None) -> dict[str, list]:
    series: dict[str, list] = defaultdict(list)
    per_day: Counter = Counter()
    for g in user_games(con, time_class, last):
        if g["user_elo"] is None:
            continue
        try:
            base = dt.date.fromisoformat(g["date"]).toordinal()
        except ValueError:
            continue
        per_day[g["date"]] += 1
        x = base + min(0.95, per_day[g["date"]] * 0.04)
        series[g["time_class"]].append((x, g["user_elo"], short_date(g["date"])))
    return dict(series)


def mistake_rows(con: sqlite3.Connection, game_ids: list[int]) -> list[sqlite3.Row]:
    if not game_ids:
        return []
    marks = ",".join("?" * len(game_ids))
    return con.execute(
        f"""SELECT m.*, COALESCE(m.user_category, m.category) AS cat, g.date, g.opponent, g.user_color
            FROM moves m JOIN games g ON g.id = m.game_id
            WHERE m.game_id IN ({marks}) AND m.color = g.user_color AND m.judgement IN ('mistake', 'blunder')
            ORDER BY g.date, m.game_id, m.ply""",
        game_ids,
    ).fetchall()


def category_counts(rows) -> Counter:
    return Counter(r["cat"] for r in rows if r["cat"])


def phase_counts(rows) -> Counter:
    return Counter(r["phase"] for r in rows if r["phase"])


def hung_pieces(rows) -> Counter:
    c: Counter = Counter()
    for r in rows:
        if r["cat"] == "Hung a piece" or (r["tags"] and "Hung a piece" in r["tags"]):
            for piece in PIECES:
                if piece in (r["tags"] or "").split(","):
                    c[piece] += 1
    return c


def opening_stats(games) -> list[dict]:
    groups: dict[tuple, list] = defaultdict(list)
    for g in games:
        groups[(g["user_color"], g["opening"] or "?")].append(g)
    out = []
    for (color, opening), gs in groups.items():
        decided = [g for g in gs if g["user_result"]]
        score = sum(1 if g["user_result"] == "win" else 0.5 if g["user_result"] == "draw" else 0 for g in decided)
        accs = [g["accuracy"] for g in gs if g["accuracy"] is not None]
        blunders = [g["n_blunders"] for g in gs if g["n_blunders"] is not None]
        out.append({
            "color": color,
            "opening": opening,
            "games": len(gs),
            "score": 100 * score / len(decided) if decided else None,
            "accuracy": sum(accs) / len(accs) if accs else None,
            "blunders": sum(blunders) / len(blunders) if blunders else None,
        })
    out.sort(key=lambda d: (-d["games"], d["opening"]))
    return out


def focus(con: sqlite3.Connection, last: int = 20) -> tuple[str, int, int] | None:
    """(top category, its weighted count, total weighted) over the last analysed games."""
    games = user_games(con, last=last, analyzed_only=True)
    rows = mistake_rows(con, [g["id"] for g in games])
    weights: Counter = Counter()
    for r in rows:
        if r["cat"]:
            weights[r["cat"]] += 2 if r["judgement"] == "blunder" else 1
    if not weights:
        return None
    cat, n = weights.most_common(1)[0]
    return cat, n, sum(weights.values())


# ---------------------------------------------------------------------- training log

def monday(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def week_totals(con: sqlite3.Connection, weeks: int = 8) -> list[tuple[str, int, str]]:
    this = monday(dt.date.today())
    start = this - dt.timedelta(weeks=weeks - 1)
    totals: Counter = Counter()
    areas: dict[dt.date, Counter] = defaultdict(Counter)
    for r in con.execute("SELECT date, area, minutes FROM training_log WHERE date >= ?", (start.isoformat(),)):
        wk = monday(dt.date.fromisoformat(r["date"]))
        totals[wk] += r["minutes"]
        areas[wk][r["area"]] += r["minutes"]
    out = []
    for i in range(weeks):
        wk = start + dt.timedelta(weeks=i)
        top = ", ".join(f"{a} {m}" for a, m in areas[wk].most_common(3))
        tip = f"{totals[wk]} min" + (f" ({top})" if top else "")
        out.append((wk.strftime("%d %b").lstrip("0"), totals[wk], tip))
    return out


def planned_week(con: sqlite3.Connection) -> int:
    return con.execute("SELECT COALESCE(SUM(minutes), 0) FROM plan_tasks").fetchone()[0]


def minutes_on(con: sqlite3.Connection, day: str) -> int:
    return con.execute("SELECT COALESCE(SUM(minutes), 0) FROM training_log WHERE date=?", (day,)).fetchone()[0]


def streak(con: sqlite3.Connection) -> int:
    days = {r[0] for r in con.execute("SELECT DISTINCT date FROM training_log WHERE minutes > 0")}
    d = dt.date.today()
    if d.isoformat() not in days:
        d -= dt.timedelta(days=1)
    n = 0
    while d.isoformat() in days:
        n += 1
        d -= dt.timedelta(days=1)
    return n


def area_minutes(con: sqlite3.Connection, days: int = 28) -> Counter:
    since = (dt.date.today() - dt.timedelta(days=days - 1)).isoformat()
    c: Counter = Counter()
    for r in con.execute("SELECT area, minutes FROM training_log WHERE date >= ?", (since,)):
        c[r["area"]] += r["minutes"]
    return c


def drill_due(con: sqlite3.Connection, capped: bool = True, set_aside: bool | None = None) -> int:
    """Due drill cards: own mistakes plus missed Lichess puzzles. capped: no more than today's limit still allows.
    set_aside: leave out the cards only an engine can fix (None: when Maia is here to say which, as on the PC; the
    phone has no Maia and passes whether the PC stored solutions for it)."""
    today = dt.date.today().isoformat()
    if set_aside is None:
        set_aside = human.level_for(con) is not None
    hide = f" AND NOT {human.SET_ASIDE}" if set_aside else ""
    cond, params = scope.where(con)
    own = con.execute(
        f"""SELECT COUNT(*) FROM drill d JOIN games g ON g.id = d.game_id
            WHERE d.due <= ? AND {cond} AND d.suspended IS NULL{hide}""",
        (today, *params),
    ).fetchone()[0]
    due = own + con.execute("SELECT COUNT(*) FROM puzzle_drill WHERE due <= ? AND suspended IS NULL",
                            (today,)).fetchone()[0]
    left = srs.left_today(con) if capped else None
    return due if left is None else min(due, left)


# ---------------------------------------------------------------------- week goal

FREEZES = 2        # missed weeks that don't break your run of weeks on goal
FREEZE_EVERY = 4   # weeks on goal that earn a used freeze back


def week_goal(con: sqlite3.Connection) -> int:
    """Minutes per week: the setting, else what the weekly plan adds up to."""
    try:
        goal = int(db.get("week_goal", con) or 0)
    except ValueError:
        goal = 0
    return goal if goal > 0 else planned_week(con)


def rest_days(con: sqlite3.Connection) -> set[int]:
    """Weekdays (0 = Monday) with nothing planned."""
    planned = {r[0] for r in con.execute("SELECT DISTINCT weekday FROM plan_tasks WHERE minutes > 0")}
    return set(range(7)) - planned


def week_days(con: sqlite3.Connection, today: dt.date | None = None) -> list[dict]:
    """This week, Monday to Sunday: minutes trained, rest day, today, still to come."""
    today = today or dt.date.today()
    start = monday(today)
    rest = rest_days(con)
    out = []
    for i in range(7):
        day = start + dt.timedelta(days=i)
        out.append({"date": day, "minutes": minutes_on(con, day.isoformat()), "rest": i in rest,
                    "today": day == today, "future": day > today})
    return out


def weekly_minutes(con: sqlite3.Connection, today: dt.date | None = None) -> tuple[list[int], int]:
    """(minutes per finished week from the first week you trained, oldest first; this week's minutes so far)."""
    this = monday(today or dt.date.today())
    totals: Counter = Counter()
    for r in con.execute("SELECT date, minutes FROM training_log WHERE minutes > 0"):
        totals[monday(dt.date.fromisoformat(r["date"]))] += r["minutes"]
    if not totals:
        return [], 0
    first = min(totals)
    weeks = [totals[first + dt.timedelta(weeks=i)] for i in range(max(0, (this - first).days // 7))]
    return weeks, totals[this]


def weeks_on_goal(finished: list[int], current: int, goal: int) -> tuple[int, int]:
    """(weeks in a row on goal, freezes left). A missed week uses a freeze instead of ending the run; every
    FREEZE_EVERY weeks on goal earn a used one back. This week counts once its goal is reached."""
    if goal <= 0:
        return 0, FREEZES
    run, freezes, earned = 0, FREEZES, 0
    for minutes in finished:
        if minutes >= goal:
            run += 1
            if freezes < FREEZES:
                earned += 1
                if earned == FREEZE_EVERY:
                    freezes, earned = freezes + 1, 0
        elif freezes:
            freezes -= 1
        else:
            run, earned = 0, 0
    return run + (1 if current >= goal else 0), freezes
