"""Your data in common formats: games as PGN with your notes and mistakes, statistics as CSV, the plan as a calendar."""
from __future__ import annotations

import csv
import datetime as dt
import io
import sqlite3

import chess
import chess.pgn

from . import db

NAG = {"inaccuracy": chess.pgn.NAG_DUBIOUS_MOVE, "mistake": chess.pgn.NAG_MISTAKE,
       "blunder": chess.pgn.NAG_BLUNDER}
CSV_COLUMNS = ["date", "white", "black", "user_color", "result", "user_result", "user_elo", "opp_elo", "time_class",
               "time_control", "opening", "eco", "accuracy", "n_blunders", "n_mistakes", "n_inacc", "source", "url"]


def game_pgn(con: sqlite3.Connection, game_id: int) -> str:
    """One game with your notes as the game comment, and each of your analysed mistakes marked (?!, ?, ??) with its
    category and the better move."""
    g = con.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
    game = chess.pgn.read_game(io.StringIO(g["pgn"]))
    if game is None:
        return ""
    if g["notes"] and g["notes"].strip():
        game.comments.append(g["notes"].strip())
    rows = {r["ply"]: r for r in con.execute("SELECT * FROM moves WHERE game_id=?", (game_id,))}
    node: chess.pgn.GameNode = game
    ply = 0
    while node.variations:
        node = node.variations[0]
        r = rows.get(ply)
        if r is not None and r["judgement"] in NAG and (g["user_color"] is None or r["color"] == g["user_color"]):
            node.nags.add(NAG[r["judgement"]])
            category = r["user_category"] or r["category"]
            bits = [r["judgement"].capitalize() + (f": {category}" if category else "")]
            if r["best_san"]:
                bits.append(f"better was {r['best_san']}")
            node.comments.append(", ".join(bits) + ".")
        ply += 1
    exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
    return game.accept(exporter)


def games_pgn(con: sqlite3.Connection, ids: list[int] | None = None) -> str:
    if ids is None:
        ids = [r[0] for r in con.execute("SELECT id FROM games ORDER BY date, end_time, id")]
    return "\n\n".join(p for p in (game_pgn(con, i) for i in ids) if p) + "\n"


def games_csv(con: sqlite3.Connection) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for r in con.execute(f"SELECT {', '.join(CSV_COLUMNS)} FROM games ORDER BY date, end_time, id"):
        w.writerow(["" if v is None else v for v in r])
    return out.getvalue()


def _ics_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> list[str]:
    """iCalendar lines are at most 75 bytes; longer ones continue on lines starting with a space."""
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode("utf-8")) > (75 if not out else 74):
            out.append(cur)
            cur = ""
        cur += ch
    out.append(cur)
    return [out[0]] + [" " + x for x in out[1:]]


DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def plan_ics(con: sqlite3.Connection, today: dt.date | None = None) -> str:
    """The weekly plan as all-day events that repeat every week, for any calendar app."""
    today = today or dt.date.today()
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Blunderprint//Weekly plan//EN", "CALSCALE:GREGORIAN"]
    for t in con.execute("SELECT * FROM plan_tasks ORDER BY weekday, sort"):
        first = today + dt.timedelta(days=(t["weekday"] - today.weekday()) % 7)
        summary = _ics_text(f"{t['title']} ({t['minutes']} min)")
        lines += ["BEGIN:VEVENT",
                  f"UID:plan-task-{t['id']}-{db.new_uid()}@blunderprint",
                  f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{first:%Y%m%d}",
                  f"RRULE:FREQ=WEEKLY;BYDAY={DAYS[t['weekday']]}",
                  f"SUMMARY:{summary}",
                  f"CATEGORIES:{_ics_text(t['area'])}"]
        if t["detail"]:
            lines.append(f"DESCRIPTION:{_ics_text(t['detail'])}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(x for line in lines for x in _fold(line)) + "\r\n"
