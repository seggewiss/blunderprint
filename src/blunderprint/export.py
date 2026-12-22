"""Your data in common formats: games as PGN with your notes and mistakes, statistics as CSV, the plan as a calendar."""
from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import io
import json
import re
import sqlite3
from dataclasses import dataclass

import chess
import chess.engine
import chess.pgn

from . import analysis, db
from .analysis import MATE

NAG = {"inaccuracy": chess.pgn.NAG_DUBIOUS_MOVE, "mistake": chess.pgn.NAG_MISTAKE,
       "blunder": chess.pgn.NAG_BLUNDER}
CSV_COLUMNS = ["date", "white", "black", "user_color", "result", "user_result", "user_elo", "opp_elo", "time_class",
               "time_control", "opening", "eco", "accuracy", "n_blunders", "n_mistakes", "n_inacc", "source", "url"]

OPTIONS_KEY = "pgn_export"   # the export dialog's boxes, as JSON
FOLDER_KEY = "pgn_export_dir"  # the folder the last PGN was saved in


@dataclass(frozen=True)
class PgnOptions:
    """What goes into an exported PGN besides headers and moves. The defaults give the export as it always was."""
    notes: bool = True    # your notes, as the comment before the first move
    marks: bool = True    # ?!, ?, ?? on your moves, with the category and the better move
    lines: bool = False   # Stockfish's line from the better move, as a variation after each marked move
    evals: bool = False   # [%eval] after every analysed move
    clocks: bool = True   # [%clk] from the original game


def load_options(con: sqlite3.Connection | None = None) -> PgnOptions:
    try:
        saved = json.loads(db.get(OPTIONS_KEY, con) or "{}")
    except ValueError:
        saved = {}
    names = {f.name for f in dataclasses.fields(PgnOptions)}
    return PgnOptions(**{k: bool(v) for k, v in saved.items() if k in names}) if isinstance(saved, dict) else PgnOptions()


def save_options(opts: PgnOptions, con: sqlite3.Connection | None = None) -> None:
    db.put(OPTIONS_KEY, json.dumps(dataclasses.asdict(opts)), con)


def _score(cp: int | None) -> chess.engine.PovScore | None:
    """A stored evaluation (centipawns from White's view, a mate in N moves as ±(MATE - N)) as python-chess scores
    it; None for no evaluation or a position that is already mate."""
    if cp is None:
        return None
    if abs(cp) >= MATE - 1000:
        n = MATE - abs(cp)
        return chess.engine.PovScore(chess.engine.Mate(n if cp > 0 else -n), chess.WHITE) if n else None
    return chess.engine.PovScore(chess.engine.Cp(cp), chess.WHITE)


_MOVE_NUMBER = re.compile(r"^\d+\.(?:\.\.)?")


def _add_line(parent: chess.pgn.GameNode, line: str) -> bool:
    """A SAN line like '4. Nxd4 exd4 5. O-O' as a variation from `parent`'s position, up to the first move that doesn't
    parse (an old row whose line no longer fits the game). Never one that starts with a move already there."""
    board = parent.board()
    moves: list[chess.Move] = []
    for token in line.split():
        san = _MOVE_NUMBER.sub("", token)
        if not san:
            continue
        try:
            move = board.parse_san(san)
        except ValueError:
            break
        moves.append(move)
        board.push(move)
    if not moves or parent.has_variation(moves[0]):
        return False
    node = parent
    for move in moves:
        node = node.add_variation(move)
    return True


def _one_comment(node: chess.pgn.GameNode) -> None:
    """One comment per move, evaluation first, the way Lichess writes it: { [%eval -0.48] [%clk 0:09:31] text }
    instead of python-chess's separate { } for each part."""
    parts = [c.strip() for c in node.comments if c and c.strip()]
    parts.sort(key=lambda c: 0 if c.startswith("[%eval") else 1)
    node.comments = [" ".join(parts)] if parts else []


def game_pgn(con: sqlite3.Connection, game_id: int, opts: PgnOptions | None = None) -> str:
    """One game as PGN. By default with your notes as the game comment, each of your analysed mistakes marked (?!, ?,
    ??) with its category and the better move, and the clock times. Comments that came with the game stay."""
    opts = opts or PgnOptions()
    g = con.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
    if g is None:
        return ""
    game = chess.pgn.read_game(io.StringIO(g["pgn"]))
    if game is None:
        return ""
    if opts.notes and g["notes"] and g["notes"].strip():
        game.comments.append(g["notes"].strip())
    _one_comment(game)
    rows = {r["ply"]: r for r in con.execute("SELECT * FROM moves WHERE game_id=?", (game_id,))}
    annotated = False
    node: chess.pgn.GameNode = game
    ply = 0
    while node.variations:
        node = node.variations[0]
        r = rows.get(ply)
        if not opts.clocks:
            node.set_clock(None)
        if opts.evals and r is not None:
            score = _score(r["eval_after"])
            node.set_eval(score)  # replaces an [%eval] that came with the game; None removes it
            annotated = annotated or score is not None
        if (opts.marks or opts.lines) and r is not None and r["judgement"] in NAG \
                and (g["user_color"] is None or r["color"] == g["user_color"]):
            if opts.marks:
                node.nags.add(NAG[r["judgement"]])
                category = r["user_category"] or r["category"]
                bits = [r["judgement"].capitalize() + (f": {category}" if category else "")]
                if r["best_san"]:
                    bits.append(f"better was {r['best_san']}")
                node.comments.append(", ".join(bits) + ".")
                annotated = True
            if opts.lines and r["best_line"] and r["best_uci"] != r["uci"] and node.parent is not None:
                annotated = _add_line(node.parent, r["best_line"]) or annotated
        _one_comment(node)
        ply += 1
    if annotated and "Annotator" not in game.headers:  # a club game annotated elsewhere keeps its annotator
        game.headers["Annotator"] = "Blunderprint"
    exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
    return game.accept(exporter)


def games_pgn(con: sqlite3.Connection, ids: list[int] | None = None, opts: PgnOptions | None = None) -> str:
    if ids is None:
        ids = [r[0] for r in con.execute("SELECT id FROM games ORDER BY date, end_time, id")]
    return "\n\n".join(p for p in (game_pgn(con, i, opts) for i in ids) if p) + "\n"


def chronological(con: sqlite3.Connection, ids: list[int]) -> list[int]:
    """The games in the order they were played, the order an exported file lists them in."""
    wanted = set(ids)
    return [r[0] for r in con.execute("SELECT id FROM games ORDER BY date, end_time, id") if r[0] in wanted]


def unanalysed(con: sqlite3.Connection, ids: list[int]) -> int:
    """How many of these games have no analysis yet, so no marks, lines or evaluations."""
    pending = {r[0] for r in con.execute("SELECT id FROM games WHERE analyzed=0")}
    return sum(1 for i in ids if i in pending)


_NOT_IN_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def file_name(con: sqlite3.Connection, ids: list[int], today: dt.date | None = None) -> str:
    """'2026-12-12 YourName vs Opponent A.pgn' for one game, 'Blunderprint 48 games 2026-12-17.pgn' for several,
    without the characters Windows doesn't allow in a file name."""
    if len(ids) == 1:
        g = con.execute("SELECT date, white, black FROM games WHERE id=?", (ids[0],)).fetchone()
        if g is not None:
            name = _clean_name(f"{g['date'] or ''} {g['white'] or '?'} vs {g['black'] or '?'}")
            if name:
                return name + ".pgn"
    return f"Blunderprint {len(ids)} game{'s' if len(ids) != 1 else ''} {(today or dt.date.today()).isoformat()}.pgn"


def _clean_name(name: str) -> str:
    return " ".join(_NOT_IN_NAMES.sub("", name).split())[:120].rstrip(". ")


# ---------------------------------------------------------------------- one position, from the Drill or Puzzles

# Your try's outcome (analysis.SOLVED / SOUND / MISTAKE_OUTCOME; a puzzle is solved or missed)
TRIED = {"solved": "Your try: solved.", "sound": "Your try: sound, not the best.", "mistake": "Your try: a mistake.",
         "missed": "Your try: missed.", "skipped": "Skipped."}
LET_GO = "sound, but it let the chance go."  # a game move that only missed the chance (analysis.let_go)


def move_label(board: chess.Board, move: chess.Move) -> str:
    """'14.Ned2' or '13...f5': the move in SAN with its number, from the position before it."""
    return f"{board.fullmove_number}{'.' if board.turn == chess.WHITE else '...'}{board.san(move)}"


def _add_moves(node: chess.pgn.GameNode, moves: list[chess.Move]) -> list[chess.pgn.GameNode]:
    """These moves from `node`, as its main line when it has none yet, up to the first one that isn't legal; the new
    nodes."""
    out = []
    for move in moves:
        if not node.board().is_legal(move):
            break
        node = node.add_variation(move)
        out.append(node)
    return out


def position_pgn(start: chess.Board, moves: list[chess.Move], headers: dict[str, str], before: str = "",
                 after: str = "", then: list[chess.Move] | None = None, alt: list[chess.Move] | None = None,
                 alt_at: int = 0, alt_comment: str = "") -> str:
    """A position as PGN that starts there (SetUp and FEN), so a chess program such as Fritz opens it at that
    position with the right side to move, then these moves. `before` is the comment ahead of the first move, `after`
    the one after the last of `moves`; `then` goes on after them without comments. `alt` is another line from the
    position after `alt_at` of the moves, as a variation (as the main line when nothing follows there), with
    `alt_comment` after its first move."""
    game = chess.pgn.Game()
    for key, value in headers.items():
        if value:
            game.headers[key] = value
    game.setup(start.fen())
    game.headers["Annotator"] = "Blunderprint"
    if before:
        game.comments = [before]
    nodes: list[chess.pgn.GameNode] = [game, *_add_moves(game, moves)]
    if after:
        nodes[-1].comments = [*nodes[-1].comments, after]
    if then:
        _add_moves(nodes[-1], then)
    if alt:
        parent = nodes[max(0, min(alt_at, len(nodes) - 1))]
        if not parent.has_variation(alt[0]):
            added = _add_moves(parent, alt)
            if added and alt_comment:
                added[0].comments = [alt_comment]
    exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
    return game.accept(exporter) + "\n"


def _pgn_date(iso: str | None) -> str:
    return iso.replace("-", ".") if iso and len(iso) == 10 else "????.??.??"


def _sentence(*parts: str) -> str:
    return " ".join(p for p in parts if p)


def game_card_pgn(con: sqlite3.Connection, game_id: int, ply: int, tried: list[chess.Move], outcome: str,
                  try_text: str = "", solution: list[chess.Move] | None = None, solution_text: str = "") -> str:
    """A drill card from one of your games, opening at the card's position: what the locked card shows (the category
    and your game move) as the comment before your try, your try with its outcome and what it costs, and the card's
    move with its line and reason as a variation (or as the rest of the line when your try was the move).
    outcome: analysis.SOLVED / SOUND / MISTAKE_OUTCOME."""
    g = con.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
    m = con.execute("SELECT * FROM moves WHERE game_id=? AND ply=?", (game_id, ply)).fetchone()
    if g is None or m is None:
        return ""
    start = chess.Board(m["fen_before"])
    bits = []
    category = m["user_category"] or m["category"]
    if category:
        bits.append(f"{category}.")
    try:
        played = move_label(start, chess.Move.from_uci(m["uci"]))
        prev = con.execute("SELECT eval_before FROM moves WHERE game_id=? AND ply=?", (game_id, ply - 1)).fetchone()
        if analysis.let_go(category, start.turn, m["eval_before"], m["eval_after"], prev[0] if prev else None):
            bits.append(f"In the game you played {played}: {LET_GO}")
        else:
            judgement = (m["judgement"] or "").lower()
            mark = {"inaccuracy": "?!", "mistake": "?", "blunder": "??"}.get(judgement, "")
            bits.append(f"In the game you played {played}{mark}" + (f" ({judgement})." if judgement else "."))
    except (ValueError, AssertionError):
        pass
    headers = {"Event": "Blunderprint drill", "Site": g["url"] or "", "Date": _pgn_date(g["date"]),
               "White": g["white"] or "?", "Black": g["black"] or "?", "Result": "*"}
    after = _sentence(TRIED.get(outcome, TRIED["missed"]), try_text)
    if solution and tried and tried[0] == solution[0]:  # your try was the move: its line goes on from it
        return position_pgn(start, tried[:1], headers, " ".join(bits), _sentence(after, solution_text),
                            then=solution[1:])
    return position_pgn(start, tried, headers, " ".join(bits), after, alt=solution, alt_at=0,
                        alt_comment=_sentence("The move.", solution_text))


def puzzle_pgn(start: chess.Board, tried: list[chess.Move], outcome: str, puzzle_id: str, url: str | None = None,
               rating: int | None = None, category: str = "", today: dt.date | None = None,
               solution: list[chess.Move] | None = None, solution_at: int = 0, solution_text: str = "",
               event: str = "") -> str:
    """A Lichess puzzle, opening where you play from (after the opponent's first move): the moves you made, the last
    of them the wrong one when you missed it, and the theme and rating as the comment before them. outcome: 'solved',
    'missed' or 'skipped'. After a miss, `solution` is the puzzle's line from the position after `solution_at` of
    your moves (where you went wrong), as a variation with `solution_text`. event: the Event header for a puzzle that
    isn't from Lichess (an exercise from your book); '' for 'Lichess puzzle <id>'."""
    bits = [f"{category}." if category else "", f"Puzzle rating {rating}." if rating else "",
            TRIED["skipped"] if outcome == "skipped" and not tried else ""]
    headers = {"Event": event or f"Lichess puzzle {puzzle_id}", "Site": url or "",
               "Date": (today or dt.date.today()).strftime("%Y.%m.%d"), "Result": "*"}
    return position_pgn(start, tried, headers, " ".join(b for b in bits if b),
                        TRIED.get(outcome, TRIED["missed"]) if tried else "",
                        alt=solution if outcome != "solved" else None, alt_at=solution_at,
                        alt_comment=_sentence("The solution.", solution_text))


def game_card_file_name(con: sqlite3.Connection, game_id: int, ply: int) -> str:
    """'2026-12-16 YourName vs Opponent M, move 14.pgn'."""
    g = con.execute("SELECT date, white, black FROM games WHERE id=?", (game_id,)).fetchone()
    if g is None:
        return "Blunderprint drill.pgn"
    name = _clean_name(f"{g['date'] or ''} {g['white'] or '?'} vs {g['black'] or '?'}, move {ply // 2 + 1}")
    return (name or "Blunderprint drill") + ".pgn"


def puzzle_file_name(puzzle_id: str, event: str = "") -> str:
    """'Lichess puzzle 00sHx.pgn', or the event's name for a puzzle that isn't from Lichess (puzzle_pgn)."""
    if event:
        return (_clean_name(event) or "Blunderprint drill") + ".pgn"
    return (_clean_name(f"Lichess puzzle {puzzle_id}") or "Lichess puzzle") + ".pgn"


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
