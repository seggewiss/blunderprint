"""The phone's Train screen and Drill: Train 10 min's drill cards, then its puzzles (mobile_puzzles), and the free drill.
The same cards, one try and words as ui/drill.py, through training.py. One drill at a time, kept here. Every public
function returns a JSON string (phone.answer). The drill can be limited to one category of game cards (Plan's focus
on Today and Plan: 'Practise · N cards').

The phone has no Maia, so it never works out a card's solution and never deletes another level's solutions (that's the
PC's job, and the deletes would sync): a card without a solution for the level the PC stored waits for the PC. The
games the phone analyses itself (mobile_analysis) give cards the same way, and those wait for the PC too. No Qt
here."""
from __future__ import annotations

import dataclasses
import time
from collections.abc import Callable

import chess

from . import (
    analysis,
    board_svg,
    db,
    endgames,
    explain,
    export,
    human,
    lichess,
    mobile_own,
    phone,
    plan,
    praise,
    puzzles,
    srs,
    training,
)

TRY_ARROW = {analysis.SOLVED: board_svg.INFO_ARROW, analysis.SOUND: board_svg.SOUND_ARROW}  # else red
SETUP_MS = 600  # before the opponent's first move of a puzzle
REPLY_MS = 400  # before the opponent answers a right move of a puzzle
NONE_SOLVED = "None solved this time. The cards you missed come back tomorrow."


@dataclasses.dataclass
class _Line:
    """The solution on the board: its line from `start` (or your move's line, after a mistake, when showing 'yours')."""
    title: str
    reason: str
    start: chess.Board
    lines: dict[str, list[chess.Move]]
    arrows: list[board_svg.Arrow]
    showing: str = "move"
    at: int = 0  # how many moves of the line are on the board


@dataclasses.dataclass
class _Drill:
    """The drill on the phone: a Train 10 min session (session, title, limit, done, solved) or the free drill, and the
    card on screen."""
    session: bool = False
    title: str = ""
    limit: int = 0
    done: int = 0
    solved: int = 0
    missed: int = 0
    found: list[tuple[str, str]] = dataclasses.field(default_factory=list)  # solved game cards: the move, the opponent
    started: float = 0.0
    include_all: bool = False
    category: str = ""        # only game cards of this category ("" for all cards, and the puzzles)
    level: int | None = None  # the Maia level the PC stored the solutions for; None: Stockfish's first choice
    cards: list[dict] = dataclasses.field(default_factory=list)
    held_back: int = 0
    card: dict | None = None
    answered: bool = False  # the card is locked: one try made
    shown_at: float = 0.0
    orientation: chess.Color = chess.WHITE
    start: chess.Board | None = None      # a game card's position
    solver: puzzles.Solver | None = None  # a missed puzzle, played move by move
    pending: str = ""                     # "setup" or "reply": the opponent's move, to play after a delay
    wrong: chess.Move | None = None       # a puzzle's wrong move
    outcome: str = ""
    tried: list[chess.Move] = dataclasses.field(default_factory=list)
    try_text: str = ""
    result: dict | None = None            # the locked card: kind, title, note, grade
    sol: _Line | None = None
    after: chess.Board | None = None      # the locked card's board, when there's no solution to show
    pgn_start: chess.Board | None = None
    pgn_sol: tuple[list[chess.Move], str, int] = dataclasses.field(default_factory=lambda: ([], "", 0))
    undo: Callable[[], None] | None = None


_drill: _Drill | None = None  # the drill in progress; None: none
_ended: _Drill | None = None  # Train 10 min's drill, once over: its puzzles' done view says what it put right


def _s(n: int) -> str:
    return "" if n == 1 else "s"


def _game_pgn(game_id: int) -> str | None:
    row = db.db().execute("SELECT pgn FROM games WHERE id=?", (game_id,)).fetchone()
    return row[0] if row else None


def _legal(board: chess.Board, uci: str) -> chess.Move | None:
    """The move as uci, when it's legal here; None otherwise."""
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        return None
    return move if move in board.legal_moves else None


def _seconds(d: _Drill) -> float:
    return round(time.monotonic() - d.shown_at, 1)


def _count(d: _Drill, outcome: str) -> None:
    if d.session:
        d.done += 1
        d.solved += int(outcome == analysis.SOLVED)
        d.missed += int(outcome not in (analysis.SOLVED, analysis.SOUND))


def _opponent(c: dict) -> str:
    return c["opponent"] or f"{c['white']} – {c['black']}"


def _missed_before(c: dict) -> str:
    """The day of the card's last answer when that was a miss, else ''. Ask before the new answer is counted."""
    r = db.db().execute("""SELECT r.at, r.grade FROM drill_reviews r JOIN games g ON g.hash = r.game_hash
                           WHERE r.kind='game' AND g.id=? AND r.ply=? ORDER BY r.at DESC, r.id DESC LIMIT 1""",
                        (c["game_id"], c["ply"])).fetchone()
    return r["at"][:10] if r is not None and r["grade"] == srs.AGAIN else ""


def _solved_note(c: dict, missed: str) -> str:
    """What a solved card of your own game says: you missed this move before, and found it now."""
    if not missed:
        return f"That's the move you missed against {_opponent(c)}. This time you found it."
    when = "earlier today" if missed == db.today() else f"on {praise.day_text(missed)}"
    return f"You missed this card {when}. This time you found it."


def session_words(ended: _Drill | None, puzzles_done: int, puzzles_solved: int) -> tuple[dict | None, str]:
    """The end of a session: the card of your mistakes put right (None for none), and the words when nothing at all was
    solved ('' otherwise). ended: Train 10 min's drill, None for puzzles alone."""
    if ended is not None and ended.found:
        return praise.put_right(ended.found), ""
    if puzzles_solved or (ended is not None and ended.solved):
        return None, ""
    if ended is not None and ended.missed:
        return None, NONE_SOLVED
    return None, "None solved this time. The puzzles you missed come back in the Drill." if puzzles_done else ""


def take_ended() -> _Drill | None:
    """Train 10 min's drill that just ended, once: its puzzles follow."""
    global _ended
    d, _ended = _ended, None
    return d


# ------------------------------------------------------------------ the cards

def _load(d: _Drill, advance: bool = False) -> None:
    """The cards again (the desktop's refresh): a locked card stays on screen until Next card, unless advance."""
    con = db.db()
    cards, held = training.due_cards(con, d.level, all_cards=d.include_all,
                                     category=d.category or None)  # waiting_ok=False: the PC's cards wait
    for c in cards:
        if c["kind"] == "game" and d.level is not None:
            row = human.stored(con, c["game_id"], c["ply"], d.level)
            c["human"] = dict(row) if row is not None else None
    d.cards, d.held_back = cards, held
    cur = d.card
    key = cur["key"] if cur is not None else None
    in_list = any(c["key"] == key for c in cards)
    if cur is None or (not d.answered and not in_list):
        _show(d, cards[0] if cards else None)
    elif d.answered and advance:  # the next card, not the one just answered unless it's the only one left
        rest = [c for c in cards if c["key"] != key]
        _show(d, rest[0] if rest else (cards[0] if cards else None))


def _show(d: _Drill, c: dict | None) -> None:
    d.card, d.answered, d.wrong, d.outcome, d.tried, d.try_text = c, False, None, "", [], ""
    d.result, d.sol, d.after, d.pgn_start, d.pgn_sol = None, None, None, None, ([], "", 0)
    d.solver, d.start, d.pending = None, None, ""
    d.shown_at = time.monotonic()
    if c is None:
        return
    if c["kind"] == "puzzle":
        s = puzzles.Solver(c["fen"], c["moves"], bool(c["setup"]))
        d.solver, d.orientation = s, s.player
        d.pending = "setup" if s.setup else ""
    else:
        board = human.card_board(_game_pgn(c["game_id"]), c["ply"], c["fen_before"])
        d.start, d.orientation = board, board.turn


def _advance(d: _Drill) -> None:
    d.answered = True  # the card is done: the next one (the desktop's refresh(advance=True))
    _load(d, advance=True)


def _current() -> _Drill:
    global _drill
    if _drill is None:
        _drill = _Drill(level=training.stored_level(db.db()))
        _load(_drill)
    return _drill


def _lock_game(d: _Drill, c: dict, move: chess.Move, j: dict, r: srs.Review, missed: str) -> None:
    """A game card's one try is counted: the verdict, and the solution on the board when there's one. missed: the day
    you missed the card last (_missed_before)."""
    board = chess.Board(c["fen_before"])
    outcome = j["outcome"]
    if outcome == analysis.SOLVED:
        d.found.append((j["move"], _opponent(c)))
    d.outcome, d.answered, d.tried, d.try_text = outcome, True, [move], j["try_text"]
    d.pgn_start = d.start
    _count(d, outcome)
    note = _solved_note(c, missed) if j["note"] == training.SOLVED_NOTE else j["note"]
    d.result = {"kind": outcome, "title": training.result_title(outcome, j["move"]), "note": note,
                "grade": training.grade_spans(outcome, r)}
    best = j["best"]
    if best is None:  # no line to show: your move stays on the board
        after = board.copy()
        after.push(move)
        d.after = after
        return
    start = d.start if d.start is not None and d.start.fen() == board.fen() else board
    d.pgn_sol = (j["best_pv"], j["move_text"], 0)
    d.sol = _Line(title=f"The move: {j['best_label']}", reason=j["move_text"], start=start.copy(),
                  lines={"move": training.playable(start, j["best_pv"]), "yours": training.playable(start, j["yours"])},
                  arrows=board_svg.move_arrows(move, best, TRY_ARROW.get(outcome, board_svg.PLAYED_ARROW)),
                  at=1 if move == best else 0)
    d.sol.at = min(d.sol.at, len(d.sol.lines["move"]))


def _lock_puzzle(d: _Drill, outcome: str) -> None:
    """A missed puzzle, or a solved one, is counted; a missed one shows its solution from where you went wrong."""
    c, s = d.card, d.solver
    if c is None or s is None:
        return
    start = s.start.copy()  # the position you play from: after the opponent's first move
    if s.setup:
        start.push(s.moves[0])
    tried = list(s.board.move_stack[1 if s.setup else 0:]) + ([d.wrong] if d.wrong is not None else [])
    d.pgn_start, d.tried, d.outcome, d.answered = start, tried, outcome, True
    r = training.lock(db.db(), c, outcome, _seconds(d))
    _count(d, outcome)
    solved = outcome == analysis.SOLVED
    if not solved and d.wrong is not None:
        label = export.move_label(s.board, d.wrong)
    elif tried:
        label = export.move_label(start, tried[0])
    else:
        label = ""
    d.result = {"kind": outcome, "title": training.result_title(outcome, label),
                "note": "" if solved else training.NOT_ONE_LINE, "grade": training.grade_spans(outcome, r)}
    if not solved and not s.done:  # the solution from where you went wrong
        line = s.moves[s.i:]
        reason = explain.puzzle_reason(s.board, line)
        d.pgn_sol = (line, reason, len(tried) - (1 if d.wrong is not None else 0))
        d.sol = _Line(title=f"The solution: {export.move_label(s.board, line[0])}", reason=reason, start=s.board.copy(),
                      lines={"move": training.playable(s.board, line), "yours": []},
                      arrows=board_svg.move_arrows(d.wrong, line[0], board_svg.PLAYED_ARROW))
    else:
        d.after = s.board.copy()


def _puzzle_move(d: _Drill, uci: str) -> dict:
    s = d.solver
    if s is None or d.pending:
        return _view(d)
    move = _legal(s.board, uci)
    if move is None:
        return _view(d, error="That move isn't legal here.")
    san = s.board.san(move)
    result = s.try_move(move)
    if result == "wrong":
        d.wrong = move
        _lock_puzzle(d, "missed")
    elif result == "solved":
        _lock_puzzle(d, "solved")
    else:  # right: the opponent answers after a moment
        d.pending = "reply"
        return _view(d, toast=f"{san} is right. Keep going.")
    return _view(d)


# ------------------------------------------------------------------ the views

def _board(d: _Drill) -> dict:
    if d.card is None:
        return phone.board_view(chess.Board(), chess.WHITE)
    if d.answered:
        if d.sol is not None:
            ln = d.sol
            line = ln.lines[ln.showing]
            board = ln.start.copy(stack=False)
            for move in line[:ln.at]:
                board.push(move)
            last = line[ln.at - 1] if ln.at else (ln.start.peek() if ln.start.move_stack else None)
            return phone.board_view(board, d.orientation, last, ln.arrows if ln.at == 0 else [], False)
        board = d.after if d.after is not None else chess.Board()
        return phone.board_view(board, d.orientation, board.peek() if board.move_stack else None, [], False)
    if d.solver is not None:
        s = d.solver
        return phone.board_view(s.board, d.orientation, s.board.peek() if s.board.move_stack else None, [],
                                not d.pending, True)
    board = d.start if d.start is not None else chess.Board()
    return phone.board_view(board, d.orientation, board.peek() if board.move_stack else None, [], True, False)


def _turn(d: _Drill) -> dict | None:
    if d.card is None or d.answered:
        return None
    if d.solver is not None:
        s = d.solver
        return phone.turn_view(s.board, training.last_move_text(s.board), d.pending == "setup")
    board = d.start if d.start is not None else chess.Board()
    return phone.turn_view(board, training.last_move_text(board))


def _solution(d: _Drill) -> dict | None:
    ln = d.sol
    if ln is None or not d.answered:
        return None
    return {"title": ln.title, "reason": ln.reason, "moves": training.line_labels(ln.start, ln.lines[ln.showing]),
            "at": ln.at, "yours": bool(ln.lines["yours"]), "showing": ln.showing}


def _category(d: _Drill) -> dict | None:
    c = d.card
    if c is None or not d.answered:
        return None
    pill, detail, line = training.category_parts(c, d.outcome, d.tried)
    return {"pill": pill, "detail": detail, "line": line}


def _view(d: _Drill, toast: str = "", undo: bool = False, error: str = "") -> dict:
    """The drill as the phone shows it (see the shapes in the phone's design)."""
    con = db.db()
    card = d.card
    state = "empty" if card is None else ("locked" if d.answered else "card")
    out: dict = {
        "top": (training.session_text(d.title, d.limit, d.done, d.answered) if d.session
                else training.counter_text(con, d.level)),
        "session": d.session,
        "state": state,
        "board": _board(d),
        "turn": _turn(d),
        "result": d.result if d.answered else None,
        "solution": _solution(d),
        "category": _category(d),
        "next_label": "Finish" if d.session and d.answered and d.done >= d.limit else "Next card",
        "empty": None,
        "include_all": d.include_all,
        "wrong": [{"id": i, "title": t, "text": x} for i, t, x in
                  training.wrong_actions(card, d.answered, d.level)] if card is not None else [],
    }
    if state == "empty":
        title, text = training.empty_words(d.held_back, srs.daily_limit(con) if d.held_back else 0, phone=True)
        out["empty"] = {"title": title, "text": text}
    if state == "card" and d.pending:
        out["then"] = "continue"
        out["delay_ms"] = SETUP_MS if d.pending == "setup" else REPLY_MS
    if toast:
        out["toast"] = toast
    if undo:
        out["undo"] = True
    if error:
        out["error"] = error
    return out


def _finish(d: _Drill) -> str:
    """The drill is over: a Train 10 min session goes on Today (srs.log_session). Returns that sentence."""
    global _drill, _ended
    _drill = None
    if not d.session:
        return ""
    _ended = d
    return srs.log_session(db.db(), d.done, d.solved, (time.monotonic() - d.started) / 60, d.title)


def _end_view(d: _Drill, toast: str = "") -> dict:
    logged = _finish(d)
    out = {"next": "puzzles", "summary": f"{d.done} card{_s(d.done)}, {d.solved} solved", "logged": logged}
    if toast:
        out["toast"] = toast
    return out


# ------------------------------------------------------------------ the Train screen and the drill

@phone.answer
def train_screen() -> dict:
    """Train's lines: the drill's counter, this week's puzzle focus, the endgame topic, the exercises on
    your own games, and the cards waiting for the PC."""
    con = db.db()
    level = training.stored_level(con)
    themes, _why = puzzles.focus_themes(con)
    topic = endgames.TOPIC[endgames.next_topic(con)]
    return {
        "drill_line": training.counter_text(con, level),
        "puzzles_line": "Lichess puzzles · this week's focus: " + ", ".join(lichess.theme_name(t) for t in themes),
        "endgames_line": f"{topic.name}: {endgames.progress_text(con, topic.id)}",
        "own": mobile_own.train_rows(con),
        "waiting_line": training.waiting_text(training.waiting_count(con, level)),
    }


@phone.answer
def drill_start(session: bool = False, category: str = "") -> dict:
    """Train 10 min (session=True): the due drill cards, up to the Train limit; no cards: {"next": "puzzles"}. The free
    drill (session=False) otherwise. category: only the game cards of that category (the focus's 'Practise' button), or
    training.BOOK_FILTER for the exercises from your books (the Books screen's Redo)."""
    global _drill, _ended
    con = db.db()
    level = training.stored_level(con)
    _ended = None
    if session:
        cards, _held = training.due_cards(con, level, category=category or None)
        if not cards:
            return {"next": "puzzles"}
        d = _Drill(session=True, title=training.TRAIN_TITLE, limit=min(training.TRAIN_CARDS, len(cards)),
                   started=time.monotonic(), level=level, category=category)
    else:
        d = _Drill(level=level, category=category)
    _drill = d
    _load(d)
    return _view(d)


@phone.answer
def drill_view() -> dict:
    """The drill as it is now (the free drill when none is on)."""
    return _view(_current())


@phone.answer
def drill_move(uci: str) -> dict:
    """Your one try at the card, as a move in uci. Locks the card with its outcome, or says why the move didn't count."""
    d = _current()
    c = d.card
    if c is None or d.answered:
        return _view(d)
    if c["kind"] == "puzzle":
        return _puzzle_move(d, uci)
    move = _legal(chess.Board(c["fen_before"]), uci)
    if move is None:
        return _view(d, error="That move isn't legal here.")
    try:
        j = training.judge(phone.engine(), c, move)
    except Exception as exc:  # the move doesn't count: the card stays open
        return _view(d, error=f"Couldn't check the move: {exc}")
    missed = _missed_before(c)
    r = training.lock(db.db(), c, j["outcome"], _seconds(d))
    _lock_game(d, c, move, j, r, missed)
    return _view(d)


@phone.answer
def drill_continue() -> dict:
    """The opponent's move of a puzzle: its first move, or its answer to a right move (after the view's delay)."""
    d = _current()
    s = d.solver
    if d.card is None or d.answered or s is None or not d.pending:
        return _view(d)
    was_reply = d.pending == "reply"
    if was_reply:
        s.reply()
    else:
        s.setup_move()
    d.pending = ""
    if was_reply and s.done:  # a solution that ends on the opponent's move
        _lock_puzzle(d, "solved")
    return _view(d)


@phone.answer
def drill_step(delta: int) -> dict:
    """One move forward (1) or back (-1) in the solution's line on the board."""
    d = _current()
    ln = d.sol
    if ln is not None and d.answered:
        ln.at = max(0, min(len(ln.lines[ln.showing]), ln.at + delta))
    return _view(d)


@phone.answer
def drill_show(which: str) -> dict:
    """'move' (the solution's line) or 'yours' (your move's line, after a mistake), from the start of that line."""
    d = _current()
    ln = d.sol
    if ln is not None and d.answered and which != ln.showing and which in ln.lines and (which == "move" or ln.lines[which]):
        ln.showing, ln.at = which, 0
    return _view(d)


@phone.answer
def drill_skip() -> dict:
    """Skip: the card counts as missed and comes back tomorrow; the next card shows."""
    d = _current()
    c = d.card
    if c is None or d.answered:
        return _view(d)
    training.lock(db.db(), c, "skipped", _seconds(d))
    _count(d, "skipped")
    _advance(d)
    if d.session and d.card is None:
        return _end_view(d, training.SKIPPED_TOAST)
    return _view(d, toast=training.SKIPPED_TOAST)


@phone.answer
def drill_next() -> dict:
    """Next card after a locked one; after the last card of a Train 10 min session, the session is logged and the
    puzzles come next."""
    d = _current()
    if d.session and (d.card is None or (d.answered and d.done >= d.limit)):
        return _end_view(d)
    if d.card is not None and not d.answered:
        return _view(d)
    _advance(d)
    if d.session and d.card is None:
        return _end_view(d)
    return _view(d)


@phone.answer
def drill_leave() -> dict:
    """Leave the Train 10 min session: it's logged for the cards done. {"message": the sentence for Today}, and for a
    session what it put right ("praise") or that nothing was solved ("none_solved")."""
    d = _drill
    if d is None:
        return {"message": ""}
    out: dict = {"message": _finish(d)}
    if d.session:
        out["praise"], out["none_solved"] = session_words(take_ended(), 0, 0)
    return out


@phone.answer
def drill_wrong(action_id: str) -> dict:
    """Wrong card?: 'not_human' or 'suspend' takes the card out (with Undo). 'category' goes through drill_categories."""
    d = _current()
    c = d.card
    if c is None:
        return _view(d)
    if action_id not in {i for i, _t, _x in training.wrong_actions(c, d.answered, d.level)} or action_id == "category":
        return _view(d, error="That isn't offered for this card.")
    reason = "not human" if action_id == "not_human" else "suspended"
    training.take_out(db.db(), c, reason)
    _advance(d)

    def undo() -> None:
        training.put_back(db.db(), c)
        d.card, d.answered = None, True
        _load(d)
    d.undo = undo
    return _view(d, toast=training.taken_out_text(reason), undo=True)


@phone.answer
def drill_undo() -> dict:
    """Takes back the last change that had an Undo (a card taken out, a category changed)."""
    d = _current()
    fn, d.undo = d.undo, None
    if fn is not None:
        fn()
    return _view(d)


@phone.answer
def drill_categories() -> dict:
    """The categories to choose from for a locked game card, and its current one."""
    c = _current().card
    if c is None or c["kind"] != "game":
        return {"categories": [], "current": ""}
    return {"categories": list(plan.CATEGORIES), "current": c["cat"] or ""}


@phone.answer
def drill_set_category(cat: str) -> dict:
    """The card's category is changed (stored like the desktop's), with Undo."""
    d = _current()
    c = d.card
    if c is None or c["kind"] != "game" or not d.answered or cat not in plan.CATEGORIES or cat == c["cat"]:
        return _view(d)
    before = training.set_category(db.db(), c, cat)
    d.undo = lambda: training.restore_category(db.db(), c, before)
    return _view(d, toast=f"Category changed to '{cat}'.", undo=True)


@phone.answer
def drill_pgn() -> dict:
    """The locked card as PGN, for a chess program such as Fritz: {"pgn": text, "name": file name}; '' before it locks."""
    d = _current()
    if d.card is None or not d.answered:
        return {"pgn": "", "name": ""}
    text, name = training.pgn(db.db(), d.card, d.pgn_start, d.tried, d.outcome, d.try_text, d.pgn_sol)
    return {"pgn": text, "name": name}


@phone.answer
def drill_include_all(on: bool) -> dict:
    """Include cards that aren't due (the free drill's switch)."""
    d = _current()
    d.include_all = bool(on)
    _load(d, advance=True)
    return _view(d)
