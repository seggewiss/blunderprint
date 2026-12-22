"""AI coach: turns the training data into a text snapshot and asks Claude for a weekly review or a chat answer.

Two ways to reach Claude: Claude Code on this PC (`claude -p`, signed in with the player's Claude account, so
answers count toward their plan) or the Anthropic API with an API key (billed per answer).

Sent to Anthropic: the snapshot built here (ratings, statistics, your mistakes with positions and Stockfish's
lines, plan, training log, milestones, the 'About you' text and earlier reviews). Not sent: usernames,
opponent names, PGNs. The chess facts come from Stockfish; the model reasons about them instead of calculating.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Any

from . import db, human, plan, scope, stats

MODEL = "claude-opus-5-5"
BETAS = ["server-side-fallback-2026-07-01"]  # retry on a fallback model if a request is declined
PRICE = {"input": 4.00, "output": 20.00, "cache_read": 0.20, "cache_write": 5.00}  # USD per million tokens
REVIEW_EFFORT = "high"
CHAT_EFFORT = "medium"
MAX_TOKENS = 64000

ABOUT_DEFAULT = """Age: (write it here)
Goal: (for example: 1800 over the board in two years)
My chess so far: (how long you've played, courses or coaching you had)
I have: (software, subscriptions, a real board, an electronic board; books and courses go in Plan > Books and courses)
Club: (member, nearby, or none)
Time I can train per day: (write it here)"""

INSTRUCTIONS = """You are the personal chess coach inside Blunderprint, a desktop app. Your player is an adult improver; their goals, resources and situation are in what they wrote about themselves. Every request includes a snapshot of their data: Stockfish analysis of their games (accuracy, mistakes with categories, positions and engine lines), online ratings, their weekly plan, what they actually trained (the training log), milestones, what they wrote about themselves, and your earlier reviews.

How you coach:
- Base every claim on the snapshot and quote the numbers. Say so when a sample is too small to conclude much (for example fewer than 10 analysed games, or one week of log).
- Chess facts come from Stockfish. Use its best moves and lines; don't calculate long variations yourself and don't invent moves or positions that aren't in the data.
- Think like a good club trainer: find the one or two habits that cost the most points and fix those first. Below about 1600, most points are lost to blunders, not to openings.
- Compare the plan with the log. If the plan isn't being followed, fit the plan to the player's real week instead of adding more.
- Build on what they already have (the books, workbooks and courses on their resource list, with how far they are in each; the software and subscriptions they mention; and the app itself: its Puzzles tab, which plays Lichess puzzles by theme and repeats missed ones in the drill, its Play tab, which plays real Lichess games with the clock a plan task names, e.g. "One slow game (30+30)", and imports them for analysis, and its Endgames tab, which plays K+Q vs K, K+R vs K, K+P vs K, Lucena and Philidor against the Lichess tablebase and ticks the matching milestones after 3 clean successes in a row; Puzzles, Play and Endgames also work on a DGT Pegasus electronic board if they have one). Recommend buying something only when the data shows a need their resources don't cover, and say what would make it worth buying later. Never plan with a resource they marked "not for now", and if the plan still uses one, replace it with one they want to use. When a plan task uses one of their resources, name it in the task and say in its detail which part to work on next (level, chapter, pages), starting from where they are.
- An over-the-board rating only comes from rated club and tournament games, so if their goal is an over-the-board rating, the club, team matches and tournaments belong in the plan. Be honest about what this app can't see: their thinking at the board, nerves, and games they don't import. Say when a human trainer would add something.
- Be plain and specific: what to do, for how long, and how they'll know it worked. No flattery.
- Reply in the language the player writes in (English by default). Book and course titles stay in their original language."""

CHAT_STYLE = """This is a conversation in the app's Coach tab. Answer the player's questions using the snapshot below. Keep answers short (a few short paragraphs or a list) unless they ask for detail. Markdown is fine.

You can change the weekly plan. When the player asks for a change, or when your answer recommends one, end your answer with the changes in this exact form, and nothing after it:

```plan-changes
[{{"action": "change", "task_id": 12, "weekday": -1, "area": "", "minutes": 0, "title": "", "detail": "Workbook level 2, chapter 5: ...", "reason": "..."}}]
```

Each change has the fields of a plan change: action is "add", "change" or "remove"; task_id is the id from the weekly plan table (0 for add); weekday is 0 = Monday ... 6 = Sunday (-1 = keep); area is one of: {areas} ("" = keep); minutes per session (0 = keep); title and detail ("" = keep); reason, with the number from the data that supports it. At most six changes per answer. The app shows each change with an Apply button and changes the plan only when the player presses it, so say what you propose, never that you already changed it. If the player's message includes the current weekly plan, use its ids: it's newer than the snapshot."""

CHANGES_FENCE = "```plan-changes"

REVIEW_REQUEST = """Write this week's review of my training.

- plan_changes: only changes the data supports, at most four. Keep the weekly total realistic compared with what the log shows I actually do. Use task ids from the weekly plan table; areas must be one of: {areas}.
- recommended_phase: usually the current phase; move on only when its milestones and numbers say so.
- resources: "buy now" only for a clear gap, "later" with the condition that triggers it, "already owned" for things on my resource list (or that I mention) and should use more. An empty list is fine.
- Where a plan task fits one of my resources, use it, and say which part to do next given where I am.
- puzzle_theme and Puzzles tasks: the app starts Lichess puzzle sessions from them. Write Lichess theme names in quotes exactly as Lichess names them, e.g. 'Hanging piece', 'Fork', 'Mate in 2'. In a Puzzles task's detail, a number like "10 puzzles" sets the session length; without theme names in quotes the session uses puzzle_theme.
- next_review_days: when another review becomes useful."""

SUGGESTIONS = [
    "What should I focus on this week?",
    "Why do I keep losing games?",
    "Fit my plan to my books and courses",
    "Am I ready to join the club and play rated games?",
]


# ---------------------------------------------------------------------------------------------- snapshot

def _how_ended(termination: str | None) -> str:
    t = (termination or "").lower()
    for word, label in (("insufficient", "draw"), ("stalemate", "draw"), ("repetition", "draw"),
                        ("agreement", "draw"), ("50-move", "draw"), ("checkmate", "checkmate"),
                        ("resign", "resignation"), ("time", "time"), ("abandon", "abandonment")):
        if word in t:
            return label
    return "other"


def _clock(seconds) -> str:
    if seconds is None:
        return "–"
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def _avg(values) -> float | None:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _fmt(v, digits: int = 1) -> str:
    return "–" if v is None else f"{v:.{digits}f}"


def _quality(games) -> str:
    if not games:
        return "no games"
    acc = _avg(g["accuracy"] for g in games)
    bl = _avg(g["n_blunders"] for g in games)
    mi = _avg(g["n_mistakes"] for g in games)
    return f"{len(games)} games, accuracy {_fmt(acc)}, blunders/game {_fmt(bl, 2)}, mistakes/game {_fmt(mi, 2)}"


def _wdl(games) -> str:
    c = Counter(g["user_result"] or "?" for g in games)
    return f"{c['win']}W {c['draw']}D {c['loss']}L"


def _section(out: list[str], title: str) -> None:
    out += ["", f"## {title}"]


def snapshot(con: sqlite3.Connection) -> str:
    today = dt.date.today()
    out = [f"# Blunderprint data, {today:%A %d %B %Y}"]

    _section(out, "About the player (their own words)")
    out.append(db.get("coach_about", con).strip() or "(nothing written)")

    from . import resources
    _section(out, "Books, workbooks and courses the player has (their resource list)")
    owned = resources.all_rows(con)
    out += [f"- {resources.describe(r)}" for r in owned] or ["(none listed)"]

    phase_no = int(db.get("phase", con) or 1)
    name, desc = plan.PHASES.get(phase_no, plan.PHASES[1])
    _section(out, f"Training phase {phase_no} of 3: {name}")
    out.append(desc)
    for r in con.execute("SELECT * FROM milestones ORDER BY phase, sort"):
        if r["phase"] == phase_no or r["done"]:
            mark = f"[x] (done {r['done_date']})" if r["done"] else "[ ]"
            out.append(f"- Phase {r['phase']} {mark} {r['title']}")

    _plan_and_log(con, out, today)
    sc = scope.Scope.load(con)
    _section(out, "Which games this data covers")
    if sc.everything() and len(sc.used()) == len(scope.ORIGINS):
        out.append("Every imported game the player played.")
    else:
        out.append(f"Only the games the player chose to train on: {sc.describe()}. Games outside that (other clocks, "
                   "sites switched off, games left out by hand) are not in the numbers below.")
    games = stats.user_games(con)
    _ratings(games, out, today)
    _results(games, out)
    analysed = [g for g in games if g["analyzed"]]
    _mistakes(con, analysed, out)
    _openings(analysed, out)
    _drill(con, out)
    _puzzles(con, out)
    _recent_games(con, analysed, out)
    _earlier_reviews(con, out)
    return "\n".join(out)


def _plan_and_log(con, out: list[str], today: dt.date) -> None:
    tasks = con.execute("SELECT * FROM plan_tasks ORDER BY weekday, sort, id").fetchall()
    first_log = con.execute("SELECT MIN(date) FROM training_log").fetchone()[0]
    since = today - dt.timedelta(days=27)
    if first_log:
        since = max(since, dt.date.fromisoformat(first_log))
    done = Counter(r[0] for r in con.execute(
        "SELECT plan_task FROM training_log WHERE plan_task IS NOT NULL AND date >= ?", (since.isoformat(),)))

    def expected(weekday: int) -> int:
        return sum(1 for i in range((today - since).days + 1) if (since + dt.timedelta(days=i)).weekday() == weekday)

    _section(out, "Weekly plan")
    if first_log:
        out.append(f"'Done' counts how often each task was ticked off since {since.isoformat()}.")
    out.append("'as task N' only saves repeating the same text: every task is a separate row, and a plan change to one "
               "task changes only that task (to change the same text everywhere, change each task).")
    out.append("id | day | area | minutes | task | what exactly" + (" | done" if first_log else ""))
    first_with: dict[str, int] = {}
    for t in tasks:
        detail = " ".join((t["detail"] or "").split())
        if detail in first_with:
            detail = f"as task {first_with[detail]}"
        elif detail:
            first_with[detail] = t["id"]
        line = (f"{t['id']} | {plan.WEEKDAYS[t['weekday']][:3]} | {t['area']} | {t['minutes']} | {t['title']} | "
                f"{detail}")
        if first_log:
            line += f" | {done[t['id']]}/{expected(t['weekday'])}"
        out.append(line)
    per_day = Counter()
    for t in tasks:
        per_day[t["weekday"]] += t["minutes"]
    total = sum(per_day.values())
    out.append(f"Total {total} min/week: " + ", ".join(f"{plan.WEEKDAYS[d][:3]} {per_day[d]}" for d in range(7)))

    _section(out, "Training log")
    if not first_log:
        out.append("Nothing logged yet.")
        return
    weeks = stats.week_totals(con, 8)
    out.append(f"Logging since {first_log}. Minutes per week (weeks start Monday, oldest first; plan {total}/week): "
               + ", ".join(f"{label} {minutes}" for label, minutes, _tip in weeks))
    plan_area = Counter()
    for t in tasks:
        plan_area[t["area"]] += t["minutes"]
    days = (today - since).days + 1
    done_area = stats.area_minutes(con, days)
    areas = sorted(set(plan_area) | set(done_area), key=lambda a: -plan_area[a])
    out.append(f"Last {days} days, minutes done / planned by area: " + ", ".join(
        f"{a} {done_area[a]}/{round(plan_area[a] * days / 7)}" for a in areas))
    trained = con.execute("SELECT COUNT(DISTINCT date) FROM training_log WHERE minutes > 0 AND date >= ?",
                          (since.isoformat(),)).fetchone()[0]
    out.append(f"Days with training in that time: {trained} of {days}. Current streak: {stats.streak(con)} days.")
    notes = con.execute("SELECT date, area, minutes, note FROM training_log WHERE note IS NOT NULL AND note != '' "
                        "ORDER BY date DESC, id DESC LIMIT 10").fetchall()
    if notes:
        out.append("Notes the player logged:")
        out += [f"- {n['date']} {n['area']} {n['minutes']} min: {n['note']}" for n in notes]


def _ratings(games, out: list[str], today: dt.date) -> None:
    _section(out, "Online ratings (from imported games)")
    series: dict[str, list] = defaultdict(list)
    for g in games:
        if g["user_elo"] and g["date"]:
            series[g["time_class"] or "unknown"].append((g["date"], g["user_elo"]))
    if not series:
        out.append("No rated games imported yet.")
        return
    for tc, pts in sorted(series.items(), key=lambda kv: -len(kv[1])):
        def before(days: int, pts=pts):
            cutoff = (today - dt.timedelta(days=days)).isoformat()
            prior = [e for d, e in pts if d <= cutoff]
            return prior[-1] if prior else "–"
        elos = [e for _d, e in pts]
        out.append(f"- {tc}: {pts[-1][1]} on {pts[-1][0]} ({len(pts)} games); 30 days before: {before(30)}, "
                   f"90 days before: {before(90)}; range {min(elos)}-{max(elos)}")


def _results(games, out: list[str]) -> None:
    _section(out, "Results")
    if not games:
        out.append("No games imported yet.")
        return
    by_tc: dict[str, list] = defaultdict(list)
    for g in games:
        by_tc[g["time_class"] or "unknown"].append(g)
    out.append("By time control: " + "; ".join(f"{tc} {_wdl(gs)}" for tc, gs in by_tc.items()))
    out.append(f"Last 20 games: {_wdl(games[-20:])}")
    buckets: dict[str, list] = defaultdict(list)
    for g in games:
        if g["user_elo"] and g["opp_elo"]:
            diff = g["opp_elo"] - g["user_elo"]
            buckets["stronger (+50 or more)" if diff >= 50 else "weaker (-50 or less)" if diff <= -50
                    else "similar (within 50)"].append(g)
    if buckets:
        out.append("By opponent rating: " + "; ".join(f"{k} {_wdl(v)}" for k, v in buckets.items()))
    ends = Counter((g["user_result"], _how_ended(g["termination"])) for g in games if g["user_result"] in ("win", "loss"))
    if ends:
        out.append("How decided games ended: " + ", ".join(
            f"{res} by {how} {n}" for (res, how), n in sorted(ends.items(), key=lambda kv: -kv[1])))


def _mistakes(con, analysed, out: list[str]) -> None:
    _section(out, "Quality of play (Stockfish)")
    if not analysed:
        out.append("No analysed games yet.")
        return
    out.append(f"Last 10: {_quality(analysed[-10:])}")
    if len(analysed) > 10:
        out.append(f"The 10 before: {_quality(analysed[-20:-10])}")
    out.append(f"All analysed: {_quality(analysed)}")
    slow = [g for g in analysed if g["time_class"] in ("rapid", "classical", "daily")]
    fast = [g for g in analysed if g["time_class"] in ("blitz", "bullet")]
    if slow and fast:
        out.append(f"Slow games (rapid/classical/daily): {_quality(slow)}. Fast games (blitz/bullet): {_quality(fast)}")

    _section(out, "Your mistakes and blunders by category")
    out.append("Categories: " + "; ".join(f"{c} = {h}" for c, h in plan.CATEGORY_HELP.items()))
    recent = analysed[-20:]
    rows_recent = stats.mistake_rows(con, [g["id"] for g in recent])
    rows_all = stats.mistake_rows(con, [g["id"] for g in analysed])
    weights = Counter()
    for r in rows_recent:
        if r["cat"]:
            weights[r["cat"]] += 2 if r["judgement"] == "blunder" else 1
    total = sum(weights.values())
    if total:
        out.append(f"Last {len(recent)} games, weighted (blunder 2, mistake 1): " + ", ".join(
            f"{c} {n} ({round(100 * n / total)}%)" for c, n in weights.most_common()))
    out.append(f"All {len(analysed)} games, count: " + ", ".join(
        f"{c} {n}" for c, n in stats.category_counts(rows_all).most_common()))
    out.append("By game phase: " + ", ".join(f"{p} {n}" for p, n in stats.phase_counts(rows_all).most_common()))
    hung = stats.hung_pieces(rows_all)
    if hung:
        out.append("Pieces left hanging: " + ", ".join(f"{p} {n}" for p, n in hung.most_common()))
    relabelled = sum(1 for r in rows_all if r["user_category"])
    if relabelled:
        out.append(f"The player corrected the category of {relabelled} mistakes by hand.")


def _openings(analysed, out: list[str]) -> None:
    if not analysed:
        return
    _section(out, "Openings (analysed games)")
    for color in ("white", "black"):
        rows = [o for o in stats.opening_stats(analysed) if o["color"] == color][:8]
        if rows:
            out.append(f"As {color}: " + "; ".join(
                f"{o['opening']}: {o['games']} games, score {_fmt(o['score'], 0)}%, accuracy {_fmt(o['accuracy'], 0)}, "
                f"blunders/game {_fmt(o['blunders'], 1)}" for o in rows))


def _drill(con, out: list[str]) -> None:
    cond, params = scope.where(con)
    r = con.execute(f"""SELECT COUNT(*) n, COALESCE(SUM(d.attempts), 0) a, COALESCE(SUM(d.successes), 0) s,
                              COALESCE(SUM(CASE WHEN d.due <= ? THEN 1 ELSE 0 END), 0) due
                       FROM drill d JOIN games g ON g.id = d.game_id WHERE {cond}""",
                    (dt.date.today().isoformat(), *params)).fetchone()
    _section(out, "Own-mistakes drill (spaced repetition; missed puzzles are listed with the puzzles)")
    if not r["n"]:
        out.append("No cards yet.")
        return
    rate = f"{round(100 * r['s'] / r['a'])}%" if r["a"] else "–"
    out.append(f"{r['n']} cards, {r['due']} due today, {r['a']} attempts, {rate} solved.")
    level = human.level_for(con)
    if level is not None:
        aside = human.set_aside_count(con)
        out.append(f"Each card's solution is the best move a player of about {level} would find (Maia's human moves, "
                   f"scored by Stockfish), not Stockfish's first choice. {aside} card(s) are set aside because only "
                   "an engine finds the fix there.")


def _puzzles(con, out: list[str]) -> None:
    from . import lichess, puzzles
    _section(out, "Lichess puzzles played in the app (last 30 days)")
    s = puzzles.summary(con, 30)
    rating = db.get("lichess_puzzle_rating", con)
    status = (f"Lichess account connected, puzzle rating {rating or 'unknown'}." if lichess.connected(con)
              else "Lichess account not connected: results are only in this app.")
    if not s["n"]:
        out.append(f"None yet. {status}")
        return
    days = f"{s['days_played']} day{'s' if s['days_played'] != 1 else ''}"
    line = (f"{s['n']} puzzles on {days}, {round(100 * s['solved'] / s['n'])}% solved on the first "
            f"try (the Lichess rule), average puzzle rating {s['avg_rating']}")
    if s["avg_seconds"]:
        line += f", {s['avg_seconds']} s per puzzle"
    out.append(line + f". {status}")
    if s["rating_first"] and s["rating_last"]:
        out.append(f"Lichess puzzle rating in this period: {s['rating_first']} -> {s['rating_last']}.")
    themes = [(t, n, w) for t, (n, w) in s["themes"] if n >= 3][:12]
    if themes:
        out.append("By theme (puzzles, solved %): " + "; ".join(
            f"{lichess.theme_name(t)} {n}, {round(100 * w / n)}%" for t, n, w in themes))
    r = con.execute("SELECT COUNT(*) n, COALESCE(SUM(CASE WHEN due <= ? THEN 1 ELSE 0 END), 0) due "
                    "FROM puzzle_drill", (dt.date.today().isoformat(),)).fetchone()
    out.append(f"Missed puzzles in the drill: {r['n']} cards, {r['due']} due; repeats in this period: "
               f"{s['repeats']}, {s['repeats_solved']} solved.")


def _recent_games(con, analysed, out: list[str], count: int = 12) -> None:
    if not analysed:
        return
    _section(out, f"Last {min(count, len(analysed))} analysed games, newest first, with your mistakes")
    for g in reversed(analysed[-count:]):
        side = "White" if g["user_color"] == "white" else "Black"
        moves = ((g["plies"] or 0) + 1) // 2
        res = g["user_result"] or "?"
        outcome = res if res in ("draw", "?") else f"{res} by {_how_ended(g['termination'])}"
        out.append(
            f"### {g['date']} {g['time_class'] or ''} {g['time_control'] or ''}: you {side} ({g['user_elo'] or '?'}) vs "
            f"{g['opp_elo'] or '?'}, {outcome} after {moves} moves. "
            f"Opening: {g['opening'] or g['eco'] or '?'}. Accuracy {_fmt(g['accuracy'], 0)}, "
            f"{g['n_blunders'] or 0} blunders, {g['n_mistakes'] or 0} mistakes, {g['n_inacc'] or 0} inaccuracies.")
        rows = con.execute(
            """SELECT *, COALESCE(user_category, category) AS cat FROM moves
               WHERE game_id=? AND color=? AND judgement IN ('mistake', 'blunder') ORDER BY ply""",
            (g["id"], g["user_color"])).fetchall()
        for m in rows:
            no = f"{m['ply'] // 2 + 1}{'.' if m['color'] == 'white' else '...'}"
            mark = "??" if m["judgement"] == "blunder" else "?"
            fixed = ", category set by the player" if m["user_category"] else ""
            out.append(
                f"- {no}{m['san']}{mark} [{m['cat'] or 'uncategorised'}{fixed}, {m['phase']}]: your winning chance "
                f"{_fmt(m['win_before'], 0)}% -> {_fmt(m['win_after'], 0)}%. Best: {m['best_san']} "
                f"({(m['best_line'] or '')[:80]}). Engine reply after your move: {(m['reply_line'] or '')[:80]}. "
                f"Clock {_clock(m['clock'])}. Position before: {m['fen_before']}")


def _earlier_reviews(con, out: list[str]) -> None:
    rows = con.execute("SELECT * FROM coach_reviews ORDER BY id DESC LIMIT 3").fetchall()
    _section(out, "Your earlier reviews (newest first)")
    if not rows:
        out.append("None yet: this is the first review.")
        return
    for r in rows:
        rv = json.loads(r["review"])
        applied = set(json.loads(r["applied"] or "[]"))
        changes = rv.get("plan_changes", [])
        out.append(f"### {r['created'][:10]} (based on {r['games_analysed']} analysed games): {rv.get('headline', '')}")
        out.append(f"Focus: {rv.get('focus_this_week', '')}")
        out.append("Weaknesses named: " + "; ".join(w.get("title", "") for w in rv.get("weaknesses", [])))
        if changes:
            out.append(f"Plan changes the player applied: {len(applied)} of {len(changes)}")
            for i, ch in enumerate(changes):
                what = ch.get("summary") or f"{ch.get('action')} {ch.get('title') or 'task ' + str(ch.get('task_id'))}"
                out.append(f"- {'applied' if i in applied else 'not applied'}: {what}: {ch.get('reason', '')}")
        res = rv.get("resources", [])
        if res:
            out.append("Resources: " + "; ".join(f"{x.get('name')} ({x.get('verdict')})" for x in res))


# ---------------------------------------------------------------------------------------------- credentials

def stored_key(con: sqlite3.Connection | None = None) -> str:
    token = db.get("coach_key", con)
    if not token:
        return ""
    from . import secret
    try:
        return secret.unprotect(token)
    except OSError:
        return ""  # encrypted by another Windows account or PC


def save_key(key: str) -> None:
    from . import secret
    db.put("coach_key", secret.protect(key.strip()))


def clear_key() -> None:
    db.put("coach_key", "")


def signed_in_with_ant() -> bool:
    """An `ant auth login` profile exists (the SDK reads it when no key is given)."""
    folder = os.environ.get("ANTHROPIC_CONFIG_DIR") or os.path.join(os.environ.get("APPDATA", ""), "Anthropic")
    return os.path.isdir(folder) and any(os.scandir(folder))


def backend(con: sqlite3.Connection | None = None) -> str:
    """'cli' = Claude Code on this PC (the player's Claude account), 'api' = Anthropic API key."""
    choice = db.get("coach_backend", con)
    if choice in ("cli", "api"):
        return choice
    return "api" if db.get("coach_key", con) else "cli"


def has_credentials(con: sqlite3.Connection | None = None) -> bool:
    if backend(con) == "cli":
        return find_cli(db.get("claude_path", con)) is not None
    return (bool(db.get("coach_key", con)) or bool(os.environ.get("ANTHROPIC_API_KEY"))
            or signed_in_with_ant())


def _own_settings(*keys: str) -> list[str]:
    """Settings read on a worker thread, which can't use the GUI thread's connection."""
    con = db.connect()
    try:
        return [backend(con) if k == "backend" else db.get(k, con) for k in keys]
    finally:
        con.close()


# ---------------------------------------------------------------------------------------------- Claude Code

CLI_INSTALL = "irm https://claude.ai/install.ps1 | iex"
DEFAULT_CLI = os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe")  # where the installer puts it
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def login_command(exe: str | None = None) -> str:
    """The sign-in command as typed in PowerShell: by full path unless claude is on PATH (the installer may not add it)."""
    exe = exe or find_cli("") or DEFAULT_CLI
    if (shutil.which("claude.exe") or "").lower() == exe.lower():
        return "claude auth login"
    return f'& "{exe}" auth login' if " " in exe else f"{exe} auth login"


def cli_missing() -> str:
    return (f"Claude Code isn't installed on this PC. Install it in PowerShell with: {CLI_INSTALL}  "
            f"Then sign in once with: {login_command()}")


def not_signed_in(exe: str | None = None) -> str:
    return f"Claude Code isn't signed in. Open PowerShell and run: {login_command(exe)}"


class CliError(Exception):
    """Claude Code couldn't answer; the message is ready to show."""


def find_cli(custom: str = "") -> str | None:
    """claude.exe: the path set in Settings, else on PATH, else where Anthropic's installer puts it."""
    candidates = [custom.strip().strip('"')] if custom and custom.strip() else []
    candidates += [shutil.which("claude.exe") or "", DEFAULT_CLI]
    for path in candidates:
        if path and os.path.isfile(path):
            return os.path.abspath(path)
    return None


def _cli_argv(exe: str) -> list[str]:
    return [exe]


def _cli_env() -> dict[str, str]:
    env = dict(os.environ)
    # answer with the Claude account Claude Code is signed in with, not an API key from the environment
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDECODE"):
        env.pop(name, None)
    return env


def cli_status(exe: str) -> dict:
    """Version and sign-in state from `claude auth status` (asks Claude nothing). Raises CliError."""
    def run(*args: str):
        return subprocess.run(_cli_argv(exe) + list(args), capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60, env=_cli_env(), cwd=tempfile.gettempdir(),
                              stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    try:
        version = (run("--version").stdout.strip().split() or ["?"])[0]
        res = run("auth", "status", "--json")
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CliError(f"Couldn't start Claude Code ({exe}): {exc}") from exc
    try:
        status = json.loads(res.stdout)
    except ValueError:
        raise CliError("Claude Code didn't report whether it's signed in: "
                       + ((res.stderr or res.stdout).strip()[:200] or f"exit code {res.returncode}")) from None
    status["version"] = version
    return status


def _cli_error_text(result: dict, exe: str) -> str:
    text = (result.get("result") or "").strip()
    low = text.lower()
    if result.get("api_error") in ("no_credential", "authentication_failed") or "/login" in low \
            or "not logged in" in low:
        return not_signed_in(exe)
    if "limit" in low and any(w in low for w in ("usage", "reset", "hit your")):
        return f"Your Claude plan's usage limit is reached ({text}). Try again after it resets."
    return f"Claude Code: {text or result.get('subtype') or 'unknown error'}"


def _run_cli(system_text: str, prompt: str, effort: str, on_thinking: Callable[[str], None],
             on_text: Callable[[str], None], should_stop: Callable[[], bool], schema: dict | None = None) -> dict:
    """One answer from Claude Code in print mode, streamed. No tools, no saved session, and none of the player's
    Claude Code setup (CLAUDE.md, plugins, MCP servers, skills)."""
    exe = find_cli(_own_settings("claude_path")[0])
    if exe is None:
        raise CliError(cli_missing())
    fd, prompt_file = tempfile.mkstemp(prefix="chesstrainer-coach-", suffix=".txt")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(system_text)
    args = _cli_argv(exe) + [
        "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
        "--model", MODEL, "--effort", effort, "--system-prompt-file", prompt_file,
        "--tools", "", "--no-session-persistence", "--safe-mode", "--disable-slash-commands",
        "--strict-mcp-config", "--permission-prompts", "none"]
    if schema is not None:
        args += ["--json-schema", json.dumps(schema, separators=(",", ":"))]
    try:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", env=_cli_env(),
                                cwd=tempfile.gettempdir(), creationflags=_NO_WINDOW)
    except OSError as exc:
        os.remove(prompt_file)
        raise CliError(f"Couldn't start Claude Code ({exe}): {exc}") from exc

    errors: list[str] = []
    threading.Thread(target=lambda: errors.extend(proc.stderr), daemon=True).start()

    def watch() -> None:  # Stop works even while Claude is thinking and nothing arrives
        while proc.poll() is None:
            if should_stop():
                proc.kill()
                return
            time.sleep(0.2)

    threading.Thread(target=watch, daemon=True).start()
    init: dict = {}
    result: dict | None = None
    try:
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except OSError:
            pass  # it exited early; its output says why
        for line in proc.stdout:
            if should_stop():
                raise Cancelled()
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            kind = msg.get("type")
            if kind == "stream_event" and not msg.get("parent_tool_use_id"):
                event = msg.get("event") or {}
                if event.get("type") == "content_block_delta":
                    delta = event.get("delta") or {}
                    if delta.get("type") == "thinking_delta":
                        on_thinking(delta.get("thinking", ""))
                    elif delta.get("type") == "text_delta":
                        on_text(delta.get("text", ""))
                    elif delta.get("type") == "input_json_delta" and schema is not None:
                        on_text(delta.get("partial_json", ""))  # the structured review arrives as tool input
            elif kind == "system" and msg.get("subtype") == "init":
                init = msg
            elif kind == "result":
                result = msg
        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
        try:
            os.remove(prompt_file)
        except OSError:
            pass
    if should_stop():
        raise Cancelled()
    if result is None:
        detail = " ".join("".join(errors).split())[-300:] or f"exit code {proc.returncode}"
        raise CliError(f"Claude Code stopped without an answer: {detail}")
    if result.get("is_error"):
        raise CliError(_cli_error_text(result, exe))
    models = list((result.get("modelUsage") or {}).keys())
    # signed in with a Claude plan there's no per-answer bill; with an API key Claude Code reports what it cost
    billed = init.get("apiKeySource") not in (None, "", "none")
    return {"text": result.get("result") or "", "structured": result.get("structured_output"),
            "stop_reason": result.get("stop_reason"),
            "cost": float(result.get("total_cost_usd") or 0) if billed else 0.0,
            "model": MODEL if MODEL in models or not models else models[0]}


def _json_in(text: str):
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except ValueError:
        return None


def _chat_prompt(messages: list[dict]) -> str:
    """Claude Code keeps no session here, so each turn carries the conversation so far."""
    *earlier, last = messages
    question = text_of(last["content"]).strip()
    if not earlier:
        return question
    parts = ["Our conversation so far:"]
    for m in earlier:
        tag = "player" if m["role"] == "user" else "coach"
        parts.append(f"<{tag}>\n{text_of(m['content']).strip()}\n</{tag}>")
    parts.append(f"The player's new message:\n\n{question}")
    return "\n\n".join(parts)


def make_client(api_key: str | None = None):
    import anthropic
    import httpx2

    # IPv4 only: where IPv6 is configured but broken, every connection would first hang for ~20 s.
    transport = httpx2.HTTPTransport(local_address="0.0.0.0",
                                     socket_options=[(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)])
    http = anthropic.DefaultHttpxClient(transport=transport)
    if api_key is None:  # may run on a worker thread: use its own connection
        con = db.connect()
        try:
            api_key = stored_key(con)
        finally:
            con.close()
    if api_key:
        key = api_key
        return anthropic.Anthropic(api_key=key, http_client=http)
    return anthropic.Anthropic(http_client=http)  # ANTHROPIC_API_KEY or an `ant auth login` profile


def check_key(api_key: str) -> int:
    """Free call that only succeeds with a working key. Returns a token count."""
    client = make_client(api_key)
    return client.messages.count_tokens(model=MODEL, messages=[{"role": "user", "content": "Hello"}]).input_tokens


def friendly_error(exc: BaseException) -> str:
    if isinstance(exc, CliError):
        return str(exc)
    try:
        import anthropic
    except Exception:
        return str(exc)
    if isinstance(exc, anthropic.AuthenticationError):
        return "Anthropic rejected the API key. Check it in Settings > AI coach."
    if isinstance(exc, anthropic.PermissionDeniedError):
        return f"This API key isn't allowed to use {MODEL}."
    if isinstance(exc, anthropic.NotFoundError):
        return f"The model {MODEL} isn't available to this API key."
    if isinstance(exc, anthropic.RateLimitError):
        return "Anthropic's rate limit was reached. Try again in a minute."
    if isinstance(exc, anthropic.BadRequestError):
        if "credit balance" in exc.message.lower():
            return "Your Anthropic credit balance is too low. Add credit at console.anthropic.com under Billing."
        return f"Anthropic rejected the request: {exc.message}"
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code >= 500:
            return f"Anthropic's servers are busy or down (error {exc.status_code}). Try again shortly."
        return f"Anthropic API error {exc.status_code}: {exc.message}"
    if isinstance(exc, anthropic.APITimeoutError):
        return "The request to Anthropic timed out. Try again."
    if isinstance(exc, anthropic.APIConnectionError):
        return "No connection to Anthropic. Check your internet connection."
    text = str(exc)
    if "api_key" in text or "authentication" in text.lower():
        return "No API key yet. Add one in Settings > AI coach."
    return f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------------------------- calls

class Cancelled(Exception):
    pass


class Refused(Exception):
    pass


def cost_of(usage) -> float:
    def n(field: str) -> int:
        return getattr(usage, field, None) or 0
    return (n("input_tokens") * PRICE["input"] + n("output_tokens") * PRICE["output"]
            + n("cache_read_input_tokens") * PRICE["cache_read"]
            + n("cache_creation_input_tokens") * PRICE["cache_write"]) / 1e6


def _stream(system: list[dict], messages: list[dict], effort: str, on_thinking: Callable[[str], None],
            on_text: Callable[[str], None], should_stop: Callable[[], bool], output_format=None):
    client = make_client()
    # Typed as Any: a dict() of mixed values is inferred as one union type, which no single keyword of stream() takes.
    kwargs: dict[str, Any] = dict(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=system,
        messages=messages,
        thinking={"type": "adaptive", "display": "summarized"},
        output_config={"effort": effort},
        cache_control={"type": "ephemeral"},
        betas=BETAS,
        fallbacks="default",
    )
    if output_format is not None:
        kwargs["output_format"] = output_format
    with client.beta.messages.stream(**kwargs) as stream:
        for event in stream:
            if should_stop():
                raise Cancelled()
            if event.type == "content_block_delta":
                if event.delta.type == "thinking_delta":
                    on_thinking(event.delta.thinking)
                elif event.delta.type == "text_delta":
                    on_text(event.delta.text)
        return stream.get_final_message()


def system_blocks(snap: str, chat: bool) -> list[dict]:
    blocks = [{"type": "text", "text": INSTRUCTIONS}]
    if chat:
        blocks.append({"type": "text", "text": CHAT_STYLE.format(areas=", ".join(plan.AREAS))})
    blocks.append({"type": "text", "text": snap})
    return blocks


def system_text(snap: str, chat: bool) -> str:
    return "\n\n".join(b["text"] for b in system_blocks(snap, chat))


def write_review(snap: str, on_thinking, on_text, should_stop) -> tuple[dict, float, str]:
    from .coach_schema import Review

    request = REVIEW_REQUEST.format(areas=", ".join(plan.AREAS))
    if _own_settings("backend")[0] == "cli":
        out = _run_cli(system_text(snap, chat=False), request, REVIEW_EFFORT, on_thinking, on_text, should_stop,
                       schema=Review.model_json_schema())
        if out["stop_reason"] == "refusal":
            raise Refused("The coach declined to write this review.")
        data = out["structured"] if out["structured"] is not None else _json_in(out["text"])
        try:
            review = Review.model_validate(data)
        except ValueError:
            raise RuntimeError("The review came back incomplete. Try again.") from None
        return review.model_dump(), out["cost"], out["model"]
    final = _stream(system_blocks(snap, chat=False), [{"role": "user", "content": request}], REVIEW_EFFORT,
                    on_thinking, on_text, should_stop, output_format=Review)
    if final.stop_reason == "refusal":
        raise Refused("The coach declined to write this review.")
    if final.stop_reason == "max_tokens" or final.parsed_output is None:
        raise RuntimeError("The review came back incomplete. Try again.")
    return final.parsed_output.model_dump(), cost_of(final.usage), final.model


def echo_content(blocks: list[dict]) -> list[dict]:
    """Assistant content to send back next turn. After a fallback, only text survives before the last boundary."""
    boundary = max((i for i, b in enumerate(blocks) if b.get("type") == "fallback"), default=-1)
    return [{k: v for k, v in b.items() if v is not None} for i, b in enumerate(blocks)
            if i >= boundary or b.get("type") == "text"]


def chat_reply(snap: str, messages: list[dict], on_thinking, on_text, should_stop) -> dict:
    if _own_settings("backend")[0] == "cli":
        out = _run_cli(system_text(snap, chat=True), _chat_prompt(messages), CHAT_EFFORT, on_thinking, on_text,
                       should_stop)
        if out["stop_reason"] == "refusal":
            raise Refused("The coach declined to answer that.")
        content = [{"type": "text", "text": out["text"]}]
        return {"content": content, "text": out["text"], "cost": out["cost"], "model": out["model"],
                "cut_off": out["stop_reason"] == "max_tokens"}
    final = _stream(system_blocks(snap, chat=True), messages, CHAT_EFFORT, on_thinking, on_text, should_stop)
    if final.stop_reason == "refusal":
        raise Refused("The coach declined to answer that.")
    content = echo_content([b.to_dict() for b in final.content])
    return {"content": content, "text": text_of(content), "cost": cost_of(final.usage), "model": final.model,
            "cut_off": final.stop_reason == "max_tokens"}


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if b.get("type") == "text")


# ---------------------------------------------------------------------------------------------- storage

def analysed_count(con: sqlite3.Connection) -> int:
    cond, params = scope.where(con)
    return con.execute(f"SELECT COUNT(*) FROM games g WHERE g.analyzed=1 AND {cond}", params).fetchone()[0]


def save_review(con: sqlite3.Connection, review: dict, cost: float, model: str, games_analysed: int) -> int:
    cur = con.execute(
        "INSERT INTO coach_reviews(created, model, games_analysed, review, applied, cost) VALUES (?,?,?,?,?,?)",
        (dt.datetime.now().isoformat(timespec="seconds"), model, games_analysed, json.dumps(review), "[]", cost))
    con.commit()
    return cur.lastrowid


def latest_review(con: sqlite3.Connection):
    row = con.execute("SELECT * FROM coach_reviews ORDER BY id DESC LIMIT 1").fetchone()
    return (row, json.loads(row["review"])) if row else (None, None)


def mark_applied(con: sqlite3.Connection, review_id: int, index: int) -> None:
    row = con.execute("SELECT applied FROM coach_reviews WHERE id=?", (review_id,)).fetchone()
    applied = set(json.loads(row["applied"] or "[]")) | {index}
    con.execute("UPDATE coach_reviews SET applied=? WHERE id=?", (json.dumps(sorted(applied)), review_id))
    con.commit()


def review_due(con: sqlite3.Connection) -> str | None:
    """Why a new review makes sense now, or None."""
    n = analysed_count(con)
    row, rv = latest_review(con)
    if row is None:
        return "You have analysed games but no coach review yet." if n >= 3 else None
    days = (dt.date.today() - dt.date.fromisoformat(row["created"][:10])).days
    new = n - (row["games_analysed"] or 0)
    wait = max(3, int(rv.get("next_review_days") or 7))
    if days >= wait and (new >= 1 or days >= 14):
        return f"Your last review was {days} days ago" + (f" and you've analysed {new} new games since." if new else ".")
    if new >= 10:
        return f"You've analysed {new} new games since the last review."
    return None


def spent(con: sqlite3.Connection) -> tuple[float, float]:
    """(total, this month) in USD."""
    month = dt.date.today().strftime("%Y-%m")
    total = month_total = 0.0
    for table, col in (("coach_reviews", "created"), ("coach_chats", "started")):
        for r in con.execute(f"SELECT {col} AS d, COALESCE(cost, 0) AS c FROM {table}"):
            total += r["c"]
            if r["d"].startswith(month):
                month_total += r["c"]
    return total, month_total


def new_chat(con: sqlite3.Connection) -> int:
    cur = con.execute("INSERT INTO coach_chats(started, snapshot, messages, cost) VALUES (?,?,?,0)",
                      (dt.datetime.now().isoformat(timespec="seconds"), snapshot(con), "[]"))
    con.commit()
    return cur.lastrowid


def latest_chat(con: sqlite3.Connection):
    return con.execute("SELECT * FROM coach_chats ORDER BY id DESC LIMIT 1").fetchone()


def save_chat(con: sqlite3.Connection, chat_id: int, messages: list[dict], add_cost: float) -> None:
    con.execute("UPDATE coach_chats SET messages=?, cost=COALESCE(cost, 0)+? WHERE id=?",
                (json.dumps(messages), add_cost, chat_id))
    con.commit()


# ---------------------------------------------------------------------------------------------- plan changes in chat

def shown_text(text: str) -> str:
    """A chat answer without its plan-changes block (which the tab shows as Apply links)."""
    return text.split(CHANGES_FENCE, 1)[0].rstrip()


def _int(v, default: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def plan_changes_in(text: str) -> list[dict]:
    """The plan changes a chat answer proposes, with every field present; [] if there are none or they don't parse."""
    if CHANGES_FENCE not in text:
        return []
    block = text.split(CHANGES_FENCE, 1)[1].split("```", 1)[0]
    try:
        items = json.loads(block)
    except ValueError:
        return []
    if isinstance(items, dict):
        items = [items]
    changes = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict) or it.get("action") not in ("add", "change", "remove"):
            continue
        changes.append({
            "action": it["action"], "task_id": _int(it.get("task_id"), 0), "weekday": _int(it.get("weekday"), -1),
            "area": str(it.get("area") or ""), "minutes": _int(it.get("minutes"), 0),
            "title": str(it.get("title") or ""), "detail": str(it.get("detail") or ""),
            "reason": str(it.get("reason") or "")})
    return changes[:6]


def current_plan(con: sqlite3.Connection) -> str:
    lines = ["Current weekly plan (id | day | area | minutes | task | what exactly):"]
    for t in con.execute("SELECT * FROM plan_tasks ORDER BY weekday, sort, id"):
        detail = " ".join((t["detail"] or "").split())
        lines.append(f"{t['id']} | {plan.WEEKDAYS[t['weekday']][:3]} | {t['area']} | {t['minutes']} | {t['title']} | "
                     f"{detail}")
    return "\n".join(lines)


def with_current_plan(con: sqlite3.Connection, messages: list[dict]) -> list[dict]:
    """The conversation as sent to Claude: only role and content, and from the second question on, the plan as it
    is now (the snapshot is from the start of the conversation and the player may have applied changes since)."""
    history = [{"role": m["role"], "content": m["content"]} for m in messages]
    if len(history) > 1 and isinstance(history[-1]["content"], str):
        applied = [m["plan_changes"][i].get("summary", "") for m in messages if m.get("plan_changes")
                   for i in m.get("applied", [])]
        note = ("\n\nPlan changes I applied in this conversation: " + "; ".join(applied)) if applied else ""
        history[-1]["content"] += f"{note}\n\n<app-data>\n{current_plan(con)}\n</app-data>"
    return history


# ---------------------------------------------------------------------------------------------- plan changes

def _task(con, task_id: int):
    return con.execute("SELECT * FROM plan_tasks WHERE id=?", (task_id,)).fetchone()


def describe_change(con: sqlite3.Connection, ch: dict) -> str:
    action = ch.get("action")
    day = plan.WEEKDAYS[ch["weekday"]] if 0 <= ch.get("weekday", -1) <= 6 else None
    if action == "add":
        return f"Add on {day or '?'}: {ch.get('title')} ({ch.get('area')}, {ch.get('minutes')} min)"
    t = _task(con, ch.get("task_id", 0))
    name = f"{plan.WEEKDAYS[t['weekday']]} '{t['title']}' ({t['minutes']} min)" if t else f"task {ch.get('task_id')}"
    if action == "remove":
        return f"Remove {name}"
    return f"Change {name}: " + (", ".join(_differences(t, ch)) or "no visible change")


def _differences(t, ch: dict) -> list[str]:
    parts = []
    day = plan.WEEKDAYS[ch["weekday"]] if 0 <= ch.get("weekday", -1) <= 6 else None
    if day and (not t or t["weekday"] != ch["weekday"]):
        parts.append(f"move to {day}")
    if ch.get("area") and (not t or ch["area"] != t["area"]):
        parts.append(f"area {ch['area']}")
    if ch.get("minutes") and (not t or ch["minutes"] != t["minutes"]):
        parts.append(f"{ch['minutes']} min")
    if ch.get("title") and (not t or ch["title"].strip() != t["title"]):
        parts.append(f"rename to '{ch['title']}'")
    if ch.get("detail") and (not t or ch["detail"].strip() != (t["detail"] or "")):
        parts.append("new instructions")
    return parts


def is_noop(con: sqlite3.Connection, ch: dict) -> bool:
    """A 'change' that would leave the task exactly as it is."""
    if ch.get("action") != "change":
        return False
    t = _task(con, ch.get("task_id", 0))
    return t is not None and not _differences(t, ch)


def apply_change(con: sqlite3.Connection, ch: dict) -> None:
    """Apply one coach-proposed plan change after checking every field. Raises ValueError if it can't."""
    action = ch.get("action")
    weekday, minutes = ch.get("weekday", -1), ch.get("minutes", 0)
    area = ch.get("area") or ""
    if area and area not in plan.AREAS:
        area = "Other"
    if minutes and not 1 <= minutes <= 600:
        raise ValueError(f"{minutes} minutes isn't a sensible session length.")
    if action == "add":
        if not 0 <= weekday <= 6 or not minutes or not (ch.get("title") or "").strip():
            raise ValueError("The new task is missing its day, minutes or title.")
        sort = con.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM plan_tasks WHERE weekday=?", (weekday,)).fetchone()[0]
        con.execute("INSERT INTO plan_tasks(weekday, sort, area, minutes, title, detail) VALUES (?,?,?,?,?,?)",
                    (weekday, sort, area or "Other", minutes, ch["title"].strip(), (ch.get("detail") or "").strip()))
    elif action in ("change", "remove"):
        t = _task(con, ch.get("task_id", 0))
        if t is None:
            raise ValueError("That task isn't in your plan any more.")
        if action == "remove":
            con.execute("DELETE FROM plan_tasks WHERE id=?", (t["id"],))
        else:
            updates = {}
            if 0 <= weekday <= 6:
                updates["weekday"] = weekday
            if area:
                updates["area"] = area
            if minutes:
                updates["minutes"] = minutes
            for field in ("title", "detail"):
                if (ch.get(field) or "").strip():
                    updates[field] = ch[field].strip()
            if updates:
                sets = ", ".join(f"{k}=?" for k in updates)
                con.execute(f"UPDATE plan_tasks SET {sets} WHERE id=?", (*updates.values(), t["id"]))
    else:
        raise ValueError(f"Unknown change '{action}'.")
    con.commit()
