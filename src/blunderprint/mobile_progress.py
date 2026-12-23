"""The phone's Progress screen and the coach's review to read: the desktop's Progress (ui/progress.py) and the review
card of the Coach tab (ui/coach_tab.py), as numbers and words for the phone. Nothing here is asked of the coach; the
reviews are read-only. Every public function returns a JSON string (phone.answer). No Qt here."""
from __future__ import annotations

import json
import re
import sqlite3

from . import analysis, coach, db, phone, plan, playout, praise, scope, stats, swings

# The desktop's colours (ui/theme.py), copied here because that module imports Qt.
SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"]
TEXT = "#efefef"
WARNING = "#fbb315"
SERIOUS = "#f18a59"
CRITICAL = "#dc3c3d"
TIME_CLASS_COLOR = {"rapid": SERIES[0], "blitz": SERIES[1], "classical": SERIES[2], "daily": SERIES[3],
                    "bullet": SERIES[4]}
JUDGEMENT_COLOR = {"inaccuracy": WARNING, "mistake": SERIOUS, "blunder": CRITICAL}
JUDGEMENT_MARK = {"inaccuracy": "?!", "mistake": "?", "blunder": "??"}

TCS = [("all", "All types"), ("rapid", "Rapid"), ("blitz", "Blitz"), ("bullet", "Bullet"), ("classical", "Classical"),
       ("daily", "Daily")]
RANGES = [(20, "Last 20 games"), (50, "Last 50 games"), (100, "Last 100 games"), (0, "All games")]
RECENT_LIMIT = 40  # the desktop's list of recent mistakes
CHANGE_ON_PC = "Change on your PC: Plan › Games that count."
EMPTY = {"title": "No analysed games yet",
         "text": "Progress fills in once your games are analysed: on your PC, or here while the phone charges."}
NO_REVIEW = {"title": "No review yet", "text": "Your PC's coach writes one: Coach › Write a new review."}
NO_REVIEW_TEXT = "There's no coach review yet. Your PC's coach writes one: Coach › Write a new review."
ROLLING_TEXT = "Rolling average over 10 games. Down is good."
RATED_FROM = 20  # rated games in range before the rating tile shows a change: the first ones still find your level
BEST_LIMIT = 5
SWING_LIMIT = 5  # games named under each line of the winning and lost positions
RESULT_WORD = {"win": "won", "draw": "drew", "loss": "lost"}
NOT_YET = "Nothing has clearly improved in your last 10 games yet. Your focus this week is the place to start."


def _move_label(ply: int, san: str, mark: str = "") -> str:
    """A move as the desktop writes it: 3.Nf3, or 2...Nf6 for Black."""
    return f"{ply // 2 + 1}{'.' if ply % 2 == 0 else '...'}{san}{mark}"


def _points(result: str | None) -> float:
    """What a result is worth to you: a win 1, a draw half, a loss nothing."""
    return 1 if result == "win" else 0.5 if result == "draw" else 0


def _avg(rows: list[sqlite3.Row], key: str) -> float | None:
    vals = [r[key] for r in rows if r[key] is not None]
    return sum(vals) / len(vals) if vals else None


def _count(n: int, word: str) -> str:
    """'1 game', '2 games'."""
    return f"{n} {word}{'' if n == 1 else 's'}"


def _tile(title: str, value: str, sub: str = "", good: bool | None = None) -> dict:
    return {"title": title, "value": value, "sub": sub, "good": good}


def _tiles(games: list[sqlite3.Row], analysed: list[sqlite3.Row], all_analysed: list[sqlite3.Row]) -> list[dict]:
    """The five tiles. The window is compared with the same number of games before it."""
    n = len(analysed)
    prev = all_analysed[-2 * n:-n] if n and len(all_analysed) >= 2 * n else []
    tiles = [_tile("Games analysed", str(n), f"of {_count(len(games), 'game')} in range")]

    acc, acc_prev = _avg(analysed, "accuracy"), _avg(prev, "accuracy")
    if acc is None:
        tiles.append(_tile("Accuracy", "–"))
    elif acc_prev is None:
        tiles.append(_tile("Accuracy", f"{acc:.0f}%", "average"))
    else:
        d = acc - acc_prev
        tiles.append(_tile("Accuracy", f"{acc:.0f}%", f"{'▲' if d >= 0 else '▼'} {abs(d):.1f} vs previous {n}", d >= 0))

    bl, bl_prev = _avg(analysed, "n_blunders"), _avg(prev, "n_blunders")
    if bl is None:
        tiles.append(_tile("Blunders per game", "–"))
    elif bl_prev is None:
        tiles.append(_tile("Blunders per game", f"{bl:.1f}", "average"))
    else:
        d = bl - bl_prev
        tiles.append(_tile("Blunders per game", f"{bl:.1f}", f"{'▼' if d <= 0 else '▲'} {abs(d):.1f} vs previous {n}",
                           d <= 0))

    decided = [g for g in games if g["user_result"]]
    if decided:
        score = sum(_points(g["user_result"]) for g in decided)
        wins = sum(1 for g in decided if g["user_result"] == "win")
        tiles.append(_tile("Score", f"{100 * score / len(decided):.0f}%", f"{_count(wins, 'win')} in {_count(len(decided), 'game')}"))
    else:
        tiles.append(_tile("Score", "–"))

    rated = [g for g in games if g["user_elo"]]
    if rated:
        first, last = rated[0], rated[-1]
        d = last["user_elo"] - first["user_elo"]
        if len(rated) < RATED_FROM:
            tiles.append(_tile("Current rating", str(last["user_elo"]), last["time_class"] or ""))
        else:
            tiles.append(_tile("Current rating", str(last["user_elo"]),
                               f"{last['time_class']} · {'+' if d >= 0 else ''}{d} in range", d >= 0))
    else:
        tiles.append(_tile("Current rating", "–"))
    return tiles


def _rating(con: sqlite3.Connection, tc: str, last: int | None) -> dict:
    """Rating over time: one line per time class in the desktop's colours; x is days since the first point."""
    raw = stats.rating_series(con, tc, last)
    order = list(TIME_CLASS_COLOR)
    classes = sorted(raw, key=lambda c: order.index(c) if c in order else 99)
    first = min((p[0] for c in raw for p in raw[c]), default=0.0)
    series = [{"name": c.capitalize(), "color": TIME_CLASS_COLOR.get(c, SERIES[6]),
               "points": [[x - first, y, label] for x, y, label in raw[c]]} for c in classes]
    return {"title": "Rating over time", "text": "Your rating after each game that counts, per time control",
            "series": series}


def _charts(analysed: list[sqlite3.Row]) -> tuple[dict, dict]:
    """Errors per game and accuracy: rolling averages over 10 games, x is the game number."""
    labels = [f"Game {i + 1} · {stats.short_date(g['date'])}" for i, g in enumerate(analysed)]
    b = stats.rolling([g["n_blunders"] or 0 for g in analysed])
    m = stats.rolling([g["n_mistakes"] or 0 for g in analysed])
    error_series = [
        {"name": "Blunders", "color": SERIES[0], "points": [[i + 1, v, labels[i]] for i, v in enumerate(b)]},
        {"name": "Mistakes", "color": SERIES[1], "points": [[i + 1, v, labels[i]] for i, v in enumerate(m)]},
    ]
    errors = {"title": "Errors per game", "text": ROLLING_TEXT, "series": error_series if analysed else []}

    accs = [(i, g["accuracy"]) for i, g in enumerate(analysed) if g["accuracy"] is not None]
    roll = stats.rolling([a for _, a in accs])
    acc_series = [{"name": "Accuracy", "color": SERIES[0],
                   "points": [[accs[k][0] + 1, v, labels[accs[k][0]]] for k, v in enumerate(roll)]}]
    accuracy = {"title": "Accuracy", "text": "Rolling average over 10 games (Lichess-style accuracy)",
                "series": acc_series if accs else []}
    return errors, accuracy


def _bars(con: sqlite3.Connection, analysed: list[sqlite3.Row]) -> list[dict]:
    """Mistake types, phases, hung pieces and training minutes: the desktop's bar lists."""
    rows = stats.mistake_rows(con, [g["id"] for g in analysed])
    total = len(rows) or 1
    cats = stats.category_counts(rows)
    ph = stats.phase_counts(rows)
    hp = stats.hung_pieces(rows)
    am = stats.area_minutes(con)
    return [
        {"id": "cats", "title": "Your mistake types",
         "text": "Mistakes and blunders in the games that count. Your training focus comes from this.", "empty": "",
         "rows": [{"label": c, "value": float(k), "text": f"{k} of {_count(len(rows), 'error')} ({100 * k / total:.0f}%)"}
                  for c, k in cats.most_common()]},
        {"id": "phases", "title": "When it goes wrong", "text": "Mistakes and blunders by game phase", "empty": "",
         "rows": [{"label": p.capitalize(), "value": float(ph.get(p, 0)), "text": _count(ph.get(p, 0), "error")}
                  for p in ("opening", "middlegame", "endgame") if rows]},
        {"id": "pieces", "title": "Pieces you hang", "text": "Pieces lost to 'Hung a piece' errors",
         "empty": "No hung pieces in these games",
         "rows": [{"label": p.capitalize(), "value": float(k), "text": _count(k, "time")} for p, k in hp.most_common()]},
        {"id": "areas", "title": "Training time, last 28 days", "text": "Minutes per area from the Today tab",
         "empty": "Nothing logged yet",
         "rows": [{"label": a, "value": float(k), "text": f"{k} min ({k / 60:.1f} h)"} for a, k in am.most_common()]},
    ]


def _openings(games: list[sqlite3.Row]) -> dict:
    rows = []
    for o in stats.opening_stats(games):
        score = f"{o['score']:.0f}%" if o["score"] is not None else "–"
        parts = [o["color"].capitalize(), _count(o["games"], "game"), f"score {score}"]
        if o["accuracy"] is not None:  # unanalysed games have neither: left out rather than shown as dashes
            parts.append(f"accuracy {o['accuracy']:.0f}%")
        if o["blunders"] is not None:
            parts.append(f"{o['blunders']:.1f} blunders/game")
        rows.append({"title": o["opening"], "line": " · ".join(parts)})
    return {"title": "Openings", "text": "Score and errors per opening, most played first", "rows": rows}


def _recent(con: sqlite3.Connection, analysed: list[sqlite3.Row]) -> dict:
    rows = stats.mistake_rows(con, [g["id"] for g in analysed])
    out = []
    for r in list(reversed(rows))[:RECENT_LIMIT]:
        mark = JUDGEMENT_MARK.get(r["judgement"], "")
        out.append({"title": f"{r['date']} · {r['opponent'] or ''}",
                    "line": f"{_move_label(r['ply'], r['san'] or '', mark)}  {r['cat'] or ''} · better was "
                            f"{r['best_san'] or ''}",
                    "game_id": r["game_id"], "ply": r["ply"],
                    "color": JUDGEMENT_COLOR.get(r["judgement"], TEXT)})
    return {"title": "Recent mistakes and blunders", "text": "Tap one to open it in the game", "rows": out}


def _better(con: sqlite3.Connection) -> dict | None:
    """'Getting better': what clearly improved in your last games that count, whatever the screen's filters. good: there
    is something. None before the first analysed game."""
    games, rows = praise.getting_better(con)
    if not games:
        return None
    start = 2 * praise.WINDOW
    if games < start:
        text = f"This starts at {start} games that count. You have {games}."
    else:
        text = f"Your last {praise.WINDOW} games against the {praise.WINDOW} before" if rows else NOT_YET
    return {"title": "Getting better", "text": text, "good": bool(rows),
            "rows": [{"title": title, "text": line} for title, line in rows]}


def _best(con: sqlite3.Connection, analysed: list[sqlite3.Row]) -> dict | None:
    """'Your best moves': one per game, newest first. ply is the move's index, as in the recent mistakes."""
    rows = [{"move": m.label + m.mark,
             "line": " · ".join(x for x in (praise.day_text(g["date"]), g["opponent"] or "", m.does.removeprefix("is "))
                                if x),
             "game_id": g["id"], "ply": m.ply} for g, m in praise.best_moves(con, analysed, BEST_LIMIT)]
    return {"title": "Your best moves", "text": "Tap one to open it in the game", "rows": rows} if rows else None


def _swing_row(kind: str, s: swings.Swing) -> dict:
    """One game of the winning and lost positions: where it stood, how it ended, and the move to open it on."""
    g = s.game
    result = RESULT_WORD[g["user_result"]]
    score = analysis.score_text(s.best)
    where = f"move {s.last // 2 + 1}"
    if kind == swings.LOST:
        line = f"At worst {score}, lost until {where}, and you {result}"
    elif swings.kept(kind, g):
        line = f"At best {score}, and you won"
    elif s.to_the_end:
        line = f"At best {score}, still winning at the end, and you {result}"
    else:
        line = f"At best {score}, winning until {where}, and you {result}"
    return {"title": " · ".join(x for x in (praise.day_text(g["date"]), g["opponent"] or "") if x), "line": line,
            "good": swings.kept(kind, g), "game_id": g["id"], "ply": max(0, min(s.last, s.moves - 1))}


def _swings(con: sqlite3.Connection, analysed: list[sqlite3.Row]) -> dict | None:
    """'Winning and lost positions': how many of the games where you stood clearly winning you won, and how many lost ones
    you saved, as counts (a handful of games makes no percentage). The rows are the wins that got away and the games
    you saved. None before the first analysed game."""
    if not analysed:
        return None
    won, lost = swings.find(con, analysed, swings.WINNING), swings.find(con, analysed, swings.LOST)
    kept_won = sum(swings.kept(swings.WINNING, s.game) for s in won)
    kept_lost = [s for s in lost if swings.kept(swings.LOST, s.game)]
    away = [s for s in won if not swings.kept(swings.WINNING, s.game)]
    groups = [
        {"line": (f"You won {kept_won} of the {_count(len(won), 'game')} where you were clearly winning." if won
                  else "You weren't clearly winning in any of these games."),
         "good": bool(won) and kept_won == len(won),
         "label": "Wins that got away" if away else "",
         "rows": [_swing_row(swings.WINNING, s) for s in reversed(away[-SWING_LIMIT:])]},
        {"line": (f"You saved {len(kept_lost)} of the {_count(len(lost), 'game')} where you were lost." if lost
                  else "You weren't lost in any of these games."),
         "good": bool(kept_lost) or not lost,
         "label": "Games you saved" if kept_lost else "",
         "rows": [_swing_row(swings.LOST, s) for s in reversed(kept_lost[-SWING_LIMIT:])]},
    ]
    left = playout.counts(con)
    return {"title": "Winning and lost positions",
            "text": "Winning is +3 or better for you at some point in the game, lost is -3 or worse. A draw saves a lost game.",
            "groups": groups, "button": f"Play it out · {_count(left.open, 'position')}" if left.open else ""}


def _coach_card(con: sqlite3.Connection) -> dict:
    row, review = coach.latest_review(con)
    if row is None or review is None:
        return dict(NO_REVIEW)
    return {"title": "Coach's review", "headline": review.get("headline", ""),
            "date": stats.short_date(row["created"][:10]), "button": "Read it"}


@phone.answer
def progress_screen(tc: str = "all", last: int = 20) -> dict:
    """The Progress screen for one time control and the last N games (0: all games). Counts only the games that count
    (Plan › Games that count)."""
    con = db.db()
    head, rest = scope.summary(con)
    games = stats.user_games(con, tc, last)
    analysed = [g for g in games if g["analyzed"]]
    all_analysed = stats.user_games(con, tc, None, analyzed_only=True)
    errors, accuracy = _charts(analysed)
    return {
        "title": "Progress",
        "scope": {"head": head, "rest": rest, "change": CHANGE_ON_PC},
        "tcs": [{"id": i, "label": label} for i, label in TCS],
        "tc": tc,
        "ranges": [{"id": i, "label": label} for i, label in RANGES],
        "last": last,
        "empty": None if analysed else EMPTY,
        "coach": _coach_card(con),
        "tiles": _tiles(games, analysed, all_analysed),
        "better": _better(con),
        "best": _best(con, analysed),
        "swings": _swings(con, analysed),
        "rating": _rating(con, tc, last),
        "errors": errors,
        "accuracy": accuracy,
        "bars": _bars(con, analysed),
        "openings": _openings(games),
        "recent": _recent(con, analysed),
    }


# ------------------------------------------------------------------ the coach's review to read

def _paragraphs(text: str) -> list[list[list[str]]]:
    """Markdown-lite: paragraphs split on blank lines; **bold** is a ["b", text] span, the rest ["", text]."""
    out = []
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        parts = re.split(r"\*\*(.+?)\*\*", block.strip())
        spans = [["b" if i % 2 else "", part] for i, part in enumerate(parts) if part]
        if spans:
            out.append(spans)
    return out


def _changes(con: sqlite3.Connection, review: dict, applied: set[int]) -> dict | None:
    changes = review.get("plan_changes") or []
    if not changes:
        return None
    rows = []
    for i, ch in enumerate(changes):
        summary = ch.get("summary") or coach.describe_change(con, ch)
        detail = f"What exactly: {ch['detail']}" if ch.get("action") in ("add", "change") and ch.get("detail") else ""
        rows.append({"summary": summary, "reason": ch.get("reason", ""), "detail": detail,
                     "state": "Applied" if i in applied else "Apply it on your PC"})
    return {"title": "SUGGESTED PLAN CHANGES", "rows": rows}


def _phase(con: sqlite3.Connection, review: dict) -> dict:
    phase_now = int(db.get("phase", con) or 1)
    rec = review.get("recommended_phase") or phase_now
    reason = review.get("phase_reason", "")
    if rec != phase_now and rec in plan.PHASES:
        text = f"Move to Phase {rec}: {plan.PHASES[rec][0]}. {reason}"
    else:
        text = f"Stay in Phase {phase_now}: {plan.PHASES.get(phase_now, ('',))[0]}. {reason}"
    return {"title": "TRAINING PHASE", "text": text.strip()}


def _resources(review: dict) -> dict | None:
    res = review.get("resources") or []
    if not res:
        return None
    rows = [{"title": f"{r.get('name', '')} ({r.get('kind', '')})",
             "text": " · ".join(x for x in (str(r.get("verdict", "")).capitalize(), r.get("why", ""), r.get("when", ""))
                                if x),
             "url": ""} for r in res]
    return {"title": "BOOKS, COURSES AND OTHER RESOURCES", "rows": rows}


def _older(con: sqlite3.Connection, row_id: int) -> list[dict]:
    rows = con.execute("SELECT uid, created, review FROM coach_reviews WHERE id<? ORDER BY id DESC", (row_id,))
    return [{"uid": r["uid"] or "", "date": stats.short_date(r["created"][:10]),
             "headline": json.loads(r["review"]).get("headline", "")} for r in rows.fetchall()]


@phone.answer
def coach_review(review_uid: str = "") -> dict:
    """One coach review to read: the latest when review_uid is empty, else that one. Nothing here applies a change."""
    con = db.db()
    if review_uid:
        row = con.execute("SELECT * FROM coach_reviews WHERE uid=?", (review_uid,)).fetchone()
        if row is None:
            return {"error": "none", "text": "That review isn't on this phone."}
    else:
        row, _review = coach.latest_review(con)
        if row is None:
            return {"error": "none", "text": NO_REVIEW_TEXT}
    review = json.loads(row["review"])
    applied = set(json.loads(row["applied"] or "[]"))
    return {
        "title": "Coach's review",
        "date": stats.short_date(row["created"][:10]),
        "headline": review.get("headline", ""),
        "assessment": _paragraphs(review.get("assessment", "")),
        "weaknesses": [{"n": i, "title": w.get("title", ""), "evidence": w.get("evidence", ""), "fix": w.get("fix", "")}
                       for i, w in enumerate(review.get("weaknesses") or [], 1)],
        "week": {"title": "THIS WEEK", "focus": review.get("focus_this_week", ""),
                 "theme": f"Puzzle theme: {review.get('puzzle_theme', '')}"},
        "changes": _changes(con, review, applied),
        "phase": _phase(con, review),
        "resources": _resources(review),
        "older": _older(con, row["id"]),
    }
