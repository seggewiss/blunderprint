"""Training's rules and words, shared by the desktop's Qt screens and the phone (mobile_train). No Qt here.

Train 10 min: your due drill cards (up to TRAIN_CARDS), then TRAIN_PUZZLES puzzles on this week's theme. The drill's
cards, their solutions, the one try and how it's counted are here too, so the desktop Drill (ui/drill.py) and the
phone's Drill work the same way. Styled text is a list of [style, text] pairs (phone.spans); the desktop turns it into
rich text with theme.spans_html."""
from __future__ import annotations

import datetime as dt
import sqlite3

import chess
import chess.engine

from . import analysis, books, db, export, human, puzzles, scope, srs, stats

TRAIN_TITLE = "Train 10 min"
TRAIN_CARDS = 8     # a Train 10 min session: up to this many drill cards…
TRAIN_PUZZLES = 5   # …then this many puzzles on this week's theme
PUZZLE_FILTER = "Missed Lichess puzzles"  # the Drill's category filter for missed puzzles
BOOK_FILTER = "book"                      # the Drill's category for exercises from your books (books.py)
BOOK_SOURCE = "From your book"            # a book's exercise as the drill card shows it (no Lichess puzzle)
NO_MOVES = "No moves yet"
MAX_PLIES = 10  # the most of a line the solution shows and plays through

OUTCOME_TITLE = {"solved": "✓ Solved", "sound": "Sound, not the best", "mistake": "Mistake", "missed": "Missed",
                 "skipped": "Skipped"}
OUTCOME_STYLE = {"solved": "good", "sound": "warning"}  # the grade's colour; the rest are critical
JUDGEMENT_MARK = {"inaccuracy": "?!", "mistake": "?", "blunder": "??"}
JUDGEMENT_STYLE = {"blunder": "critical b", "mistake": "serious b", "inaccuracy": "warning b"}
SOLVED_NOTE = "That's the move. Step through its line below."
NOT_ONE_LINE = "A puzzle has one line: any other move counts as a miss."
SKIPPED_TOAST = "Skipped: counted as missed, back tomorrow."
BRINGS_BACK_PHONE = "Settings › Training on your PC brings it back."
BRINGS_BACK_DESKTOP = "Settings › Training brings it back."
NONE_DUE = "No cards due. Well done."
NONE_DUE_PHONE = ("New cards come from games your PC or this phone analyses and from puzzles you miss. Or switch on "
                  "Include cards that aren't due.")
NONE_DUE_DESKTOP = "Analyse more games or play puzzles to get new cards, or tick 'Include cards that aren't due'."


def _s(n: int) -> str:
    return "" if n == 1 else "s"


def train_cards(con: sqlite3.Connection, set_aside: bool | None = None) -> int:
    """How many drill cards a Train 10 min session starts with (set_aside: see stats.drill_due)."""
    return min(stats.drill_due(con, set_aside=set_aside), TRAIN_CARDS)


def hero(con: sqlite3.Connection, set_aside: bool | None = None) -> tuple[str, str]:
    """Today's training box: its title and the line under it (set_aside: see stats.drill_due)."""
    cards = train_cards(con, set_aside)
    minutes = round(cards * 0.75 + TRAIN_PUZZLES)
    if cards:
        return "Ready to train", f"{cards} drill card{_s(cards)} and {TRAIN_PUZZLES} puzzles · about {minutes} min"
    return "No cards due", f"{TRAIN_PUZZLES} puzzles on this week's theme · about {minutes} min"


# ------------------------------------------------------------------ words

def side_name(color: chess.Color) -> str:
    return "White" if color == chess.WHITE else "Black"


def last_move_text(board: chess.Board) -> str | None:
    """The move that led to this position, numbered ('13...f5'); 'No moves yet' at the start of a game; None when
    the board doesn't know (a position without the moves before it)."""
    if board.move_stack:
        before = board.copy()
        move = before.pop()
        return export.move_label(before, move)
    if board.board_fen() == chess.STARTING_BOARD_FEN and board.turn == chess.WHITE:
        return NO_MOVES
    return None


def days_text(n: int) -> str:
    return "tomorrow" if n == 1 else f"in {n} days"


def date_text(iso: str | None) -> str:
    """'16 Dec 2026'."""
    try:
        d = dt.date.fromisoformat(iso or "")
    except ValueError:
        return iso or ""
    return f"{d.day} {d:%b %Y}"


def how_text(level: int | None) -> str:
    """'How the drill works': the rules of the one try, and where the card's move comes from."""
    if level is not None:
        solution = (f"The move a card wants is the best move a player of about {level} would find: Maia, a "
                    "network trained on millions of human games, says which moves those players look at (plus "
                    "every check and capture), and Stockfish says which of them is best. Cards where only an "
                    "engine finds the fix are set aside. ")
    else:
        solution = "The move a card wants is Stockfish's first choice. "
    return ("Every mistake and blunder from your analysed games becomes a card, and so does every Lichess puzzle you "
            "miss. The card shows only whose turn it is and the last move. " + solution
            + "You get one move, no hints. Solved (Good): the move, or one about as good that loses nothing the move "
              "keeps. Sound, not the best (Hard): your move gives nothing away, but lets the chance go, so the card "
              "comes back until you find it. Mistake (Again): your move loses material, or leaves you clearly worse "
              "than before the chance came. A puzzle has one line: the first wrong move misses it, and Skip counts "
              "as missed. Then the card locks and shows the move with a green arrow, why it works, and its line to "
              f"play through with ← →. A card comes back when your chance of still knowing it drops to "
              f"{round(srs.retention() * 100)} %: mistakes tomorrow, the others later.")


def due_counts(con: sqlite3.Connection, level: int | None) -> tuple[int, int]:
    """(own mistakes, missed puzzles) due today, as the Drill counts them: cards set aside for this level left out."""
    hide = f" AND NOT {human.SET_ASIDE}" if level is not None else ""
    own = con.execute(f"SELECT COUNT(*) FROM drill d WHERE due <= ? AND suspended IS NULL{hide}",
                      (db.today(),)).fetchone()[0]
    return own, puzzles.due_count(con)


def counter_text(con: sqlite3.Connection, level: int | None) -> str:
    """The Drill's counter line: cards due today, what came back today, and the cards set aside for this level."""
    own, missed = due_counts(con, level)
    due = f"{own + missed} due today" + (f" ({own} own mistakes, {missed} missed puzzles)" if missed else "")
    limit = srs.daily_limit(con)
    done = srs.reviewed_on(con)
    today = f" · {done} of today's {limit} done" if limit else f" · {done} done today"
    aside = human.set_aside_count(con) if level is not None else 0
    aside_text = f" · {aside} set aside (only an engine finds the fix)" if aside else ""
    return f"{due}{today}{aside_text}"


def session_text(title: str, limit: int, done: int, answered: bool) -> str:
    """'Train 10 min · card 3 of 8 · about 4 min left'."""
    n = min(limit, done + (0 if answered else 1))
    left = max(0, round((limit - done) * 0.75))
    return f"{title} · card {max(1, n)} of {limit}" + (f" · about {left} min left" if left else "")


def empty_words(held_back: int, limit: int, *, phone: bool = False) -> tuple[str, str]:
    """The Drill with no card on screen: its title and text. held_back: due cards over today's limit (limit: that limit)."""
    if held_back:
        return (f"That's today's {limit} cards. Well done.",
                f"The other {held_back} come back over the next days, so no day gets more than your limit "
                + ("(Settings › Training on your PC)." if phone else "(Settings › Training)."))
    return NONE_DUE, (NONE_DUE_PHONE if phone else NONE_DUE_DESKTOP)


def waiting_text(n: int) -> str:
    """The Train screen's line about cards that wait for the PC ('' for none)."""
    if not n:
        return ""
    if n == 1:
        return "1 card waits for your PC: it works out the move a player at your level would find."
    return f"{n} cards wait for your PC: it works out the move a player at your level would find."


def result_title(kind: str, move: str) -> str:
    """'✓ Solved: 9.Nb5', 'Mistake: 2...e6'; the outcome alone when there's no move."""
    title = OUTCOME_TITLE.get(kind, OUTCOME_TITLE["missed"])
    return f"{title}: {move}" if move else title


# ------------------------------------------------------------------ the cards

def _key(card: dict) -> tuple:
    return ("game", (card["game_id"], card["ply"])) if card["kind"] == "game" else ("puzzle", card["puzzle_id"])


def due_cards(con: sqlite3.Connection, level: int | None, *, all_cards: bool = False, category: str | None = None,
              waiting_ok: bool = False) -> tuple[list[dict], int]:
    """The cards to show, in order, and how many due cards today's limit holds back. level: the Maia level of the
    solutions (None: no Maia, Stockfish's first choice). Cards set aside for it are left out. A game card without a
    solution for this level is left out too, unless waiting_ok (the desktop works its solution out when it's shown;
    the phone can't, so such a card waits for the PC). category: None for all cards, PUZZLE_FILTER for the missed
    Lichess puzzles only, BOOK_FILTER for the exercises from your books only, or one category of game cards."""
    cards: list[dict] = []
    if category not in (PUZZLE_FILTER, BOOK_FILTER):
        cond, params = scope.where(con)  # cards of games that don't count are paused
        q = f"""SELECT d.*, m.fen_before, m.san, m.uci, m.best_uci, m.best_san, m.best_line, m.reply_line,
                      m.eval_before, m.eval_after, m.judgement, COALESCE(m.user_category, m.category) AS cat,
                      m.category AS auto_cat, m.user_category, m.color, p.eval_before AS prev_eval,
                      g.date, g.opponent, g.white, g.black, g.time_class
               FROM drill d JOIN moves m ON m.game_id = d.game_id AND m.ply = d.ply
               LEFT JOIN moves p ON p.game_id = d.game_id AND p.ply = d.ply - 1
               JOIN games g ON g.id = d.game_id
               WHERE {cond} AND d.suspended IS NULL"""
        if level is not None:
            q += f" AND NOT {human.SET_ASIDE}"
            if not waiting_ok:
                q += " AND EXISTS (SELECT 1 FROM drill_human h WHERE h.game_id = d.game_id AND h.ply = d.ply AND h.level = ?)"
                params.append(level)
        if not all_cards:
            q += " AND d.due <= ?"
            params.append(db.today())
        if category:
            q += " AND COALESCE(m.user_category, m.category) = ?"
            params.append(category)
        q += " ORDER BY d.due, d.interval, g.date DESC"
        for r in con.execute(q, params):
            d = dict(r)
            d["kind"], d["key"] = "game", ("game", r["game_id"], r["ply"])
            cards.append(d)
    if category in (None, PUZZLE_FILTER, BOOK_FILTER):
        for r in puzzles.due_cards(con, all_cards):
            from_book = books.is_book_card(r["puzzle_id"])
            if (category == BOOK_FILTER) != from_book and category is not None:
                continue  # a Lichess puzzle under BOOK_FILTER, or a book's exercise under PUZZLE_FILTER
            d = dict(r)
            d["kind"], d["key"] = "puzzle", ("puzzle", r["puzzle_id"])
            cards.append(d)
    cards.sort(key=lambda c: (c["due"] or "", c["interval"] or 0))  # stable: keeps the games' order
    held_back = 0
    left = srs.left_today(con)
    if left is not None and not all_cards:  # an answered card is no longer due: not counted
        held_back = max(0, len(cards) - left)
        cards = cards[:left]
    return cards, held_back


def waiting_count(con: sqlite3.Connection, level: int | None) -> int:
    """Due game cards without a solution for this level: they wait for the PC (due_cards, waiting_ok=False)."""
    if level is None:
        return 0
    cond, params = scope.where(con)
    n = con.execute(f"""SELECT COUNT(*) FROM drill d JOIN moves m ON m.game_id = d.game_id AND m.ply = d.ply
                        JOIN games g ON g.id = d.game_id
                        WHERE {cond} AND d.suspended IS NULL AND d.due <= ?
                          AND NOT EXISTS (SELECT 1 FROM drill_human h
                                          WHERE h.game_id = d.game_id AND h.ply = d.ply AND h.level = ?)""",
                    (*params, db.today(), level)).fetchone()
    return n[0]


def stored_level(con: sqlite3.Connection) -> int | None:
    """The Maia level of the solutions the PC stored (the one with the most rows), None when there are none. The phone
    has no Maia: it uses these solutions and leaves the rest to the PC."""
    row = con.execute("SELECT level FROM drill_human GROUP BY level ORDER BY COUNT(*) DESC, level DESC LIMIT 1").fetchone()
    return row[0] if row else None


def solution(card: dict) -> tuple[str | None, str, str]:
    """The card's solution: (uci, SAN, line), the human-best move when there is one."""
    h = card.get("human")
    if h and h["uci"]:
        return h["uci"], h["san"], h["line"]
    return card["best_uci"], card["best_san"], card["best_line"]


def before_cp(card: dict, board: chess.Board) -> int | None:
    """The position's score before the move, for the player (from the game's analysis)."""
    return analysis.pov(card["eval_before"], board.turn) if card.get("eval_before") is not None else None


def prev_cp(card: dict, board: chess.Board) -> int | None:
    """The score before the opponent's last move, for the player: what you had before the chance came."""
    return analysis.pov(card["prev_eval"], board.turn) if card.get("prev_eval") is not None else None


def playable(board: chess.Board, line: list[chess.Move]) -> list[chess.Move]:
    """The line up to its first move that isn't legal (an old stored line, a puzzle that doesn't fit)."""
    b = board.copy(stack=False)
    out: list[chess.Move] = []
    for move in line[:MAX_PLIES]:
        if not b.is_legal(move):
            break
        out.append(move)
        b.push(move)
    return out


def line_labels(board: chess.Board, line: list[chess.Move]) -> list[str]:
    """The line's moves as the desktop's line shows them: '9.Nb5', then 'Nxe5' or '10.dxe5' by who moves."""
    b = board.copy(stack=False)
    out: list[str] = []
    for i, move in enumerate(line):
        out.append(export.move_label(b, move) if i == 0 or b.turn == chess.WHITE else b.san(move))
        b.push(move)
    return out


def judge(engine: chess.engine.SimpleEngine, card: dict, move: chess.Move) -> dict:
    """One try at a game card, judged (analysis.check_attempt) against its solution. The keys: outcome (analysis.SOLVED /
    SOUND / MISTAKE_OUTCOME), note (what the card shows under the verdict), try_text (what the move costs), move (your
    move with its number), best and best_label (the solution's move, None when there's none), best_pv and yours (the
    lines: the solution's, and your move's after a mistake), move_text (why the solution works). Raises when the
    engine fails: the try doesn't count then."""
    board = chess.Board(card["fen_before"])
    target, _san, _line = solution(card)
    a = analysis.check_attempt(engine, card["fen_before"], move, card["uci"],
                               target_uci=target if card.get("human") else None,
                               before_cp=before_cp(card, board), prev_cp=prev_cp(card, board))
    best = a.best_pv[0] if a.best_pv else None
    if a.outcome == analysis.SOLVED and (best is None or best == move):
        note = SOLVED_NOTE if best is not None else ""
    else:
        note = a.try_text
    mistake = a.outcome == analysis.MISTAKE_OUTCOME and move != best  # your line is worth showing after a mistake
    return {"outcome": a.outcome, "note": note, "try_text": a.try_text, "move": export.move_label(board, move),
            "best": best, "best_label": export.move_label(board, best) if best is not None else "",
            "best_pv": list(a.best_pv), "yours": list(a.played_pv) if mistake else [], "move_text": a.move_text}


def lock(con: sqlite3.Connection, card: dict, outcome: str, seconds: float | None) -> srs.Review:
    """The one try is counted (or Skip, outcome 'skipped'): a review of a game card (srs.review), or a missed puzzle
    answered again (puzzles.repeat). outcome: analysis.SOLVED / SOUND / MISTAKE_OUTCOME, or a puzzle's 'solved' /
    'missed'."""
    grade = srs.grade_for(outcome)
    if card["kind"] == "puzzle":
        return puzzles.repeat(con, card["puzzle_id"], grade, seconds=seconds)
    return srs.review(con, "game", (card["game_id"], card["ply"]), grade, seconds=seconds)


def grade_spans(outcome: str, review: srs.Review) -> list[list[str]]:
    """How the answer was counted: 'Counted as Good · back in 3 days', with ', until you find the move' for a sound move."""
    tail = ", until you find the move" if outcome == analysis.SOUND else ""
    return [["", "Counted as "], [f"{OUTCOME_STYLE.get(outcome, 'critical')} b", srs.GRADE_NAMES[review.grade]],
            ["", f" · back {days_text(review.interval)}{tail}"]]


def category_parts(card: dict, outcome: str, tried: list[chess.Move]) -> tuple[str, str, list[list[str]]]:
    """What a locked card shows about its category: the pill, a detail beside it, and the line under it (the game move
    with its judgement, or that it only let the chance go). A puzzle has no line."""
    if card["kind"] == "puzzle":
        n = (card["attempts"] or 0) + 1
        seen = "first time in the Drill" if n == 1 else f"{n} times in the Drill"
        if books.is_book_card(card.get("puzzle_id") or ""):  # a book's exercise: its source, not a Lichess puzzle
            return BOOK_SOURCE, seen, []
        rating = f"Puzzle rating {card['rating']}" if card["rating"] else ""
        return puzzles.category(card["themes"]), " · ".join(x for x in (rating, seen) if x), []
    opp = card["opponent"] or f"{card['white']} – {card['black']}"
    detail = " · ".join(x for x in (f"vs {opp}", date_text(card["date"]), card.get("time_class") or "") if x)
    start = chess.Board(card["fen_before"])
    try:
        played = export.move_label(start, chess.Move.from_uci(card["uci"]))
    except (ValueError, AssertionError):
        played = card["san"] or ""
    j = (card["judgement"] or "").lower()
    if analysis.let_go(card["cat"], start.turn, card.get("eval_before"), card.get("eval_after"), card.get("prev_eval")):
        too = outcome == analysis.SOUND and bool(tried) and tried[0].uci() != card["uci"]
        let_go = export.LET_GO.replace("sound,", "sound too,") if too else export.LET_GO
        line = [["", "In the game you played "], ["b", played], ["", f": {let_go}"]]
    else:
        line = [["", "In the game you played "], ["b", played + JUDGEMENT_MARK.get(j, "")]]
        if j in JUDGEMENT_STYLE:
            line += [["", " "], [JUDGEMENT_STYLE[j], f" {j} "]]
    return card["cat"] or "", detail, line


def wrong_actions(card: dict, answered: bool, level: int | None, *, back: str = BRINGS_BACK_PHONE) -> list[tuple[str, str, str]]:
    """What 'Wrong card?' offers for a card: (id, title, text). The category only once the card is locked: before the
    move the menu would give the answer away. back: the line that says how the card comes back."""
    out: list[tuple[str, str, str]] = []
    if card["kind"] == "game" and level is not None:
        out.append(("not_human", "Not a human move", "Takes the card out: the solution is a move players at your level "
                                                     f"wouldn't find. {back}"))
    if card["kind"] == "game" and answered:
        out.append(("category", "Wrong category…", "Choose the right kind of mistake. Your focus and statistics follow it."))
    out.append(("suspend", "Suspend card", f"Takes the card out of the drill. {back}"))
    return out


def take_out(con: sqlite3.Connection, card: dict, reason: str) -> None:
    """'not human' or 'suspended': the card leaves the drill until put_back."""
    kind, key = _key(card)
    srs.suspend(con, kind, key, reason)


def put_back(con: sqlite3.Connection, card: dict) -> None:
    kind, key = _key(card)
    srs.suspend(con, kind, key, None)


def taken_out_text(reason: str) -> str:
    return f"Card taken out: {'not a human move' if reason == 'not human' else 'suspended'}."


def set_category(con: sqlite3.Connection, card: dict, cat: str) -> tuple[str, str | None]:
    """Your category for a game card (stored only when it differs from the game's). Returns what it was before, for
    restore_category: the card's category and your stored one."""
    before = (card["cat"], card["user_category"])
    user = None if cat == card["auto_cat"] else cat
    con.execute("UPDATE moves SET user_category=? WHERE game_id=? AND ply=?", (user, card["game_id"], card["ply"]))
    con.commit()
    card["cat"], card["user_category"] = cat, user
    return before


def restore_category(con: sqlite3.Connection, card: dict, before: tuple[str, str | None]) -> None:
    cat, user = before
    con.execute("UPDATE moves SET user_category=? WHERE game_id=? AND ply=?", (user, card["game_id"], card["ply"]))
    con.commit()
    card["cat"], card["user_category"] = cat, user


def pgn(con: sqlite3.Connection, card: dict, start: chess.Board | None, tried: list[chess.Move], outcome: str,
        try_text: str, sol: tuple[list[chess.Move], str, int]) -> tuple[str, str]:
    """The locked card as PGN, and a file name for it ('', '' before the card has a start). sol: the solution's line,
    its reason, and where it branches from your moves."""
    if start is None:
        return "", ""
    line, reason, at = sol
    if card["kind"] == "puzzle":
        pid = card["puzzle_id"]
        from_book = books.is_book_card(pid)  # a book's exercise: named by its book, not as a Lichess puzzle
        event = f"{BOOK_SOURCE}: {books.card_source(con, pid)}".removesuffix(": ") if from_book else ""
        category = "" if from_book else puzzles.category(card["themes"])
        return (export.puzzle_pgn(start, tried, outcome, pid, card["url"], card["rating"], category, solution=line,
                                  solution_at=at, solution_text=reason, event=event),
                export.puzzle_file_name(pid, event))
    return (export.game_card_pgn(con, card["game_id"], card["ply"], tried, outcome, try_text, line, reason),
            export.game_card_file_name(con, card["game_id"], card["ply"]))
