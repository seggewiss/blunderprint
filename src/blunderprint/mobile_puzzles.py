"""Lichess puzzles on the phone (Kotlin, through Chaquopy): a batch per theme without an account, so they are never rated
and no token is used. One session at a time; results go through puzzles.record, so a missed puzzle is a Drill card on
this phone and on the PC. The words are the Puzzles panel's (puzzles.py) plus the phone's own. Every public function
returns a JSON string (phone.answer). No Qt here."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field

import chess

from . import board_svg, db, explain, export, lichess, mobile_train, phone, puzzles, training

COUNT = 10           # a session started from the controls: the desktop's count
LOW_WATER = 3        # fetch ahead when fewer puzzles than this are waiting
MAX_PLIES = 10       # the most of a solution the board plays through (ui/solution.py)
FIRST_DELAY = 600    # ms before the opponent's first move
REPLY_DELAY = 400    # ms before the opponent's answer to a right move
OFFLINE = "This phone is offline. Missed puzzles in the Drill work without a connection."
ACCOUNT = ("Not connected to Lichess on this phone: results stay in Blunderprint. Missed puzzles come back in the "
           "Drill, here and on your PC.")
DIFFICULTY_NOTE = "Relative to a puzzle rating of 1500 while this phone isn't connected."
NO_MOVES = "No moves yet"  # ui/turn_line.py's words for the start of a game


@dataclass
class _Play:
    """What a puzzle session holds between the phone's calls. One session at a time."""
    session: puzzles.Session | None = None
    last: puzzles.Session | None = None  # the session 'more' repeats
    joined: str = ""                     # a Train 10 min's drill summary, joined to the done view
    ended: mobile_train._Drill | None = None  # that drill, for what it put right  # pyright: ignore[reportPrivateUsage]
    queue: list[tuple[dict, str]] = field(default_factory=list)  # (puzzle, theme it was fetched for)
    current: tuple[dict, str] | None = None
    solver: puzzles.Solver | None = None
    pending: str = ""                    # "setup" or "reply": the opponent's move that puzzles_continue plays
    answered: bool = False
    outcome: str = ""                    # 'solved', 'missed' or 'skipped' once locked
    wrong: chess.Move | None = None
    start: chess.Board | None = None     # where the player's moves start (after the opponent's first move)
    tried: list[chess.Move] = field(default_factory=list)
    sol_start: chess.Board | None = None  # the solution's board: where the player went wrong
    line: list[chess.Move] = field(default_factory=list)
    reason: str = ""
    at: int = 0                          # how many steps of the solution are on the board
    t0: float = 0.0                      # when the player got the board (the seconds it took)
    started: float = 0.0
    feedback: str = ""
    heading: str = puzzles.CHOOSE
    message: str = ""
    error: str = ""
    done: dict | None = None             # the done view's words, once the session has ended


_play = _Play()


# ------------------------------------------------------------------ words and boards

def _offline(exc: Exception) -> bool:
    """No connection: a socket error, or lichess.py's words for one."""
    return isinstance(exc, OSError) or str(exc).startswith("Couldn't reach Lichess")


def _saved_difficulty(con: sqlite3.Connection) -> str:
    saved = db.get("puzzle_difficulty", con) or "normal"
    return saved if saved in lichess.DIFFICULTIES else "normal"


def _last_move(board: chess.Board) -> chess.Move | None:
    return board.move_stack[-1] if board.move_stack else None


def _last_text(board: chess.Board) -> str | None:
    """The move that led here, numbered ('13...f5'); 'No moves yet' at the start; None when the board doesn't know."""
    if board.move_stack:
        before = board.copy()
        move = before.pop()
        return export.move_label(before, move)
    if board.board_fen() == chess.STARTING_BOARD_FEN and board.turn == chess.WHITE:
        return NO_MOVES
    return None


def _playable(board: chess.Board, line: list[chess.Move]) -> list[chess.Move]:
    """The line up to its first move that isn't legal, at most MAX_PLIES (as ui/solution.py plays it)."""
    b = board.copy(stack=False)
    out: list[chess.Move] = []
    for move in line[:MAX_PLIES]:
        if not b.is_legal(move):
            break
        out.append(move)
        b.push(move)
    return out


def _tokens(board: chess.Board, moves: list[chess.Move]) -> list[str]:
    """The line as the solution box writes it: '5...Na5', 'Nxe5', '6.Bb5+' (ui/solution.py's line_html)."""
    b = board.copy(stack=False)
    out: list[str] = []
    for move in moves:
        out.append(export.move_label(b, move) if not out or b.turn == chess.WHITE else b.san(move))
        b.push(move)
    return out


def _start_board(s: puzzles.Solver) -> chess.Board:
    """The position the player plays from: after the opponent's first move, when the puzzle has one."""
    board = s.start.copy()
    if s.setup:
        board.push(s.moves[0])
    return board


def _tried(s: puzzles.Solver, wrong: chess.Move | None) -> list[chess.Move]:
    """The moves from the start: the player's and the opponent's answers, the wrong move last when there was one."""
    moves = list(s.board.move_stack[1 if s.setup else 0:])
    return moves + [wrong] if wrong is not None else moves


def _top() -> str:
    s = _play.session
    return puzzles.session_label(s, _play.answered) if s is not None else ""


def _base(state: str, heading: str, message: str = "", error: str = "") -> dict:
    view: dict = {"top": _top(), "state": state, "heading": heading, "message": message, "board": None, "turn": None,
                  "result": None, "solution": None, "category": None, "skip_note": "", "next_label": "",
                  "more_label": ""}
    if error:
        view["error"] = error
    return view


def _then() -> dict:
    if _play.pending == "setup":
        return {"then": "continue", "delay_ms": FIRST_DELAY}
    if _play.pending == "reply":
        return {"then": "continue", "delay_ms": REPLY_DELAY}
    return {}


def _playing(sess: puzzles.Session, s: puzzles.Solver) -> dict:
    """Your move: the board, whose turn it is and the last move, and the one try's note. Nothing about the theme."""
    view = _base("play", puzzles.puzzle_heading(len(sess.done) + 1, sess.count), _play.feedback)
    view["skip_note"] = puzzles.SKIP_NOTE
    view["board"] = phone.board_view(s.board, s.player, _last_move(s.board), interactive=s.board.turn == s.player)
    view["turn"] = phone.turn_view(s.board, _last_text(s.board), waiting=_play.pending == "setup")
    view.update(_then())
    return view


def _locked(sess: puzzles.Session, s: puzzles.Solver, cur: tuple[dict, str]) -> dict:
    """The puzzle is over: its result, its theme, and after a miss or a skip the solution from where you went wrong."""
    p = _play
    item, theme = cur
    kind = p.outcome
    move = ""
    if kind == "missed" and p.wrong is not None:
        move = export.move_label(s.board, p.wrong)
    elif kind == "solved" and p.tried and p.start is not None:
        move = export.move_label(p.start, p.tried[0])
    note = {"missed": puzzles.NOTE_MISSED, "skipped": puzzles.NOTE_SKIPPED}.get(kind, "")
    view = _base("locked", puzzles.puzzle_heading(len(sess.done), sess.count))
    view["result"] = {"kind": kind, "title": puzzles.result_title(kind, move), "note": note, "grade": []}
    view["category"] = {"pill": puzzles.category(item.get("themes"), theme),
                        "detail": puzzles.rating_text(item.get("rating")), "line": []}
    view["next_label"] = puzzles.FINISH if len(sess.done) >= sess.count else puzzles.NEXT
    arrows: list[board_svg.Arrow] = []
    if p.sol_start is not None and p.line and kind != "solved":
        steps = _playable(p.sol_start, p.line)
        board = p.sol_start.copy()
        for step in steps[:p.at]:
            board.push(step)
        last = steps[p.at - 1] if p.at else _last_move(p.sol_start)
        if p.at == 0:  # your wrong move in red, the solution in green, on the position you went wrong from
            arrows = board_svg.move_arrows(p.wrong, p.line[0], board_svg.PLAYED_ARROW)
        view["solution"] = {"title": puzzles.solution_title(export.move_label(p.sol_start, p.line[0])),
                            "reason": p.reason, "moves": _tokens(p.sol_start, steps), "at": p.at,
                            "yours": False, "showing": "move"}
    else:
        board, last = s.board, _last_move(s.board)
    view["board"] = phone.board_view(board, s.player, last, arrows)
    return view


def _done(done: dict) -> dict:
    view = _base("done", done["heading"])
    view["summary"] = done["summary"]
    view["logged"] = done["logged"]
    view["praise"] = done["praise"]
    view["none_solved"] = done["none_solved"]
    view["more_label"] = done["more_label"]
    return view


def _idle() -> dict:
    """No puzzle on the board: the start, an error in the last fetch, or no new puzzles."""
    p = _play
    if p.session is None:
        return _base("none", puzzles.CHOOSE)
    if p.error:
        return _base("error", p.heading, puzzles.TRY_AGAIN, p.error)
    return _base("none", p.heading, p.message)


def _view() -> dict:
    p = _play
    if p.session is None and p.done is not None:
        return _done(p.done)
    s, cur = p.solver, p.current
    if p.session is None or s is None or cur is None:
        return _idle()
    return _locked(p.session, s, cur) if p.answered else _playing(p.session, s)


# ------------------------------------------------------------------ the session's steps

def _ready() -> None:
    """The player may move now: the clock for the seconds starts."""
    _play.pending = ""
    _play.t0 = time.monotonic()


def _put_on_board(item: dict, theme: str) -> None:
    p = _play
    p.current = (item, theme)
    p.solver = puzzles.Solver(item["fen"], item["moves"], bool(item["setup"]))
    p.answered = False
    p.t0 = 0.0
    if p.solver.setup:
        p.pending = "setup"  # the opponent's first move: puzzles_continue plays it after a moment
    else:
        _ready()


def _clear_round() -> None:
    p = _play
    p.current, p.solver, p.wrong, p.start, p.sol_start = None, None, None, None, None
    p.answered, p.pending, p.outcome, p.feedback, p.error, p.reason = False, "", "", "", "", ""
    p.tried, p.line, p.at, p.t0 = [], [], 0, 0.0


def _fetch(sess: puzzles.Session) -> bool:
    """One Lichess batch per theme, as the desktop asks, without a token. Puzzles the library has played are skipped;
    the new ones are stored and queued, taking turns between the themes. False when Lichess couldn't be reached."""
    p = _play
    con = db.db()
    remaining = max(1, sess.count - len(sess.done) - len(p.queue))
    per = puzzles.per_theme_batch(remaining, len(sess.themes))
    difficulty = _saved_difficulty(con)
    try:
        batches = [(theme, lichess.fetch(theme, difficulty, per, "")[0]) for theme in sess.themes]
    except (lichess.LichessError, OSError) as exc:
        p.error = OFFLINE if _offline(exc) else str(exc)
        p.heading = puzzles.LOAD_FAILED
        return False
    have = puzzles.seen_ids(con) | {item["id"] for item, _t in p.queue}
    if p.current is not None:
        have.add(p.current[0]["id"])
    lists: list[list[tuple[dict, str]]] = []
    for theme, items in batches:
        fresh: list[tuple[dict, str]] = []
        for item in items:
            if item["id"] not in have:
                have.add(item["id"])
                puzzles.store(con, item)
                fresh.append((item, theme))
        lists.append(fresh)
    while any(lists):  # take turns between the themes
        for lst in lists:
            if lst:
                p.queue.append(lst.pop(0))
    return True


def _load_next() -> None:
    """The next puzzle onto the board, fetched first when none is waiting. After the session's last one it closes."""
    p = _play
    sess = p.session
    if sess is None:
        return
    if len(sess.done) >= sess.count:
        _close()
        return
    _clear_round()
    p.message = ""
    if not p.queue and not _fetch(sess):
        return
    if not p.queue:
        p.heading, p.message = puzzles.NO_NEW, puzzles.NO_NEW_TEXT
        return
    item, theme = p.queue.pop(0)
    _put_on_board(item, theme)
    if len(p.queue) < LOW_WATER and sess.count - len(sess.done) - 1 > len(p.queue):
        _fetch(sess)  # ahead of the next puzzle; a failure shows only when the queue runs out
        p.error = ""


def _lock(outcome: str) -> None:
    """The puzzle is over: record it (a miss goes to the Drill), and after a miss or a skip keep the solution from
    where the player went wrong, to show on the locked puzzle."""
    p = _play
    s, cur, sess = p.solver, p.current, p.session
    if s is None or cur is None or sess is None:
        return
    item, theme = cur
    clean = outcome == "solved"
    seconds = time.monotonic() - p.t0 if p.t0 and outcome != "skipped" else None
    sess.done.append((item["id"], theme, clean))
    puzzles.record(db.db(), item["id"], theme, clean, False, seconds, source="new")
    p.answered, p.outcome, p.pending, p.feedback = True, outcome, "", ""
    p.start = _start_board(s)
    p.tried = _tried(s, p.wrong)
    if not clean and not s.done:
        p.sol_start = s.board.copy()
        p.line = s.moves[s.i:]
        p.reason = explain.puzzle_reason(s.board, p.line)
        p.at = 0


def _close(quiet: bool = False) -> None:
    """The session ends: logged on Today as the desktop logs it, with its summary. Quiet when it's replaced."""
    p = _play
    sess = p.session
    if sess is None:
        return
    con = db.db()
    minutes = (time.monotonic() - p.started) / 60 if p.started else 0.0
    logged = puzzles.finish_session(con, sess, minutes)
    n, solved = len(sess.done), sum(1 for d in sess.done if d[2])
    summary = " · ".join(x for x in (p.joined, puzzles.session_summary(n, solved) if n else "") if x)
    right, none_solved = mobile_train.session_words(p.ended, n, solved)
    p.session, p.joined, p.ended, p.queue = None, "", None, []
    _clear_round()
    if quiet:
        return
    p.done = {"heading": puzzles.SESSION_DONE if n >= sess.count else puzzles.SESSION_ENDED, "summary": summary,
              "logged": logged, "praise": right, "none_solved": none_solved, "more_label": puzzles.more_label(sess.count)}


def _begin(sess: puzzles.Session, joined: str = "") -> dict:
    p = _play
    if p.session is not None and p.session.done:
        _close(quiet=True)  # a session replaced after some puzzles is logged, as on the PC
    _clear_round()
    p.session, p.last, p.started, p.done = sess, sess, time.monotonic(), None
    p.joined = joined
    p.ended = mobile_train.take_ended() if sess.title == training.TRAIN_TITLE else None
    p.heading = puzzles.LOADING
    _load_next()
    return _view()


def _again() -> dict:
    """The same session again (its themes, count and title), after a session has ended."""
    last = _play.last
    if last is None:
        return _view()
    return _begin(puzzles.Session(themes=list(last.themes), count=last.count, why=last.why, title=last.title))


# ------------------------------------------------------------------ the screens' functions

@phone.answer
def puzzles_screen() -> dict:
    """The Puzzles screen's setup: the themes (the first is this week's focus), the difficulties and the saved one."""
    con = db.db()
    themes, _why = puzzles.focus_themes(con)
    return {
        "account": ACCOUNT,
        "themes": [["", puzzles.focus_label(themes)]] + [[key, name] for _g, key, name in lichess.THEMES],
        "difficulties": [[d, d.capitalize()] for d in lichess.DIFFICULTIES],
        "difficulty": _saved_difficulty(con),
        "difficulty_note": DIFFICULTY_NOTE,
        "prompt": puzzles.CHOOSE,
    }


@phone.answer
def puzzles_start(theme: str, difficulty: str, train: bool, drill: str = "") -> dict:
    """Start a session. train: Train 10 min's puzzles on this week's focus. Else COUNT puzzles on the theme chosen ('' for
    this week's focus). difficulty is saved as the desktop saves it. drill: a Train 10 min's drill summary, joined to
    this session's summary at the end."""
    con = db.db()
    if difficulty in lichess.DIFFICULTIES and difficulty != _saved_difficulty(con):
        db.put("puzzle_difficulty", difficulty, con)
    if train:
        themes, why = puzzles.focus_themes(con)
        sess = puzzles.Session(themes=themes, count=training.TRAIN_PUZZLES, why=why, title=training.TRAIN_TITLE)
    elif theme in lichess.NAMES:
        sess = puzzles.Session(themes=[theme], count=COUNT, why="chosen here")
    else:
        themes, why = puzzles.focus_themes(con)
        sess = puzzles.Session(themes=themes, count=COUNT, why=why)
    return _begin(sess, drill)


@phone.answer
def puzzles_view() -> dict:
    return _view()


@phone.answer
def puzzles_move(uci: str) -> dict:
    """The player's move. A right one (the opponent answers after a moment), the puzzle's last one, or the one try
    that's missed. Any other move is ignored: the board shows nothing more than whose turn it is."""
    p = _play
    s = p.solver
    if s is None or p.current is None or p.answered or p.pending or s.board.turn != s.player:
        return _view()
    move = chess.Move.from_uci(uci)
    if move not in s.board.legal_moves:
        return _view()
    san = s.board.san(move)
    result = s.try_move(move)
    if result == "wrong":
        p.wrong = move
        _lock("missed")
    elif result == "solved":
        _lock("solved")
    else:
        p.feedback = f"{san} is right. Keep going."
        p.pending = "reply"
    return _view()


@phone.answer
def puzzles_continue() -> dict:
    """The opponent's move that's due: the puzzle's first move, or its answer to a right move."""
    p = _play
    s = p.solver
    if s is not None and not p.answered:
        if p.pending == "setup":
            s.setup_move()
            _ready()
        elif p.pending == "reply":
            p.pending = ""
            s.reply()
            if s.done:  # the opponent's move ended the puzzle: solved
                _lock("solved")
    return _view()


@phone.answer
def puzzles_skip() -> dict:
    """Skip counts as missed. An opponent's move still to come is played first, so the solution starts at yours."""
    p = _play
    s = p.solver
    if s is None or p.current is None or p.answered:
        return _view()
    if s.board.turn != s.player and not s.done:
        s.reply()
    _lock("skipped")
    return _view()


@phone.answer
def puzzles_next() -> dict:
    """Next puzzle, or Finish session after the last one. After a session has ended: the same again."""
    p = _play
    if p.session is None:
        return _again()
    if p.answered:
        _load_next()
    return _view()


@phone.answer
def puzzles_step(delta: int) -> dict:
    """Through the solution's line, one move at a time (← →), from where the player went wrong."""
    p = _play
    if p.answered and p.sol_start is not None and p.outcome != "solved":
        p.at = max(0, min(len(_playable(p.sol_start, p.line)), p.at + delta))
    return _view()


@phone.answer
def puzzles_show(which: str) -> dict:
    """'move' or 'yours'. A puzzle has one line (the solution), so there is no 'Your move' line to switch to."""
    return _view()


@phone.answer
def puzzles_end() -> dict:
    """End the session now: it's logged for what was done, and the done view says so ('Session ended')."""
    if _play.session is not None:
        _close()
    return _view()


@phone.answer
def puzzles_more() -> dict:
    """The same again, after the done view: another session with the same themes and count."""
    if _play.session is None:
        return _again()
    return _view()


@phone.answer
def puzzles_pgn() -> dict:
    """The locked puzzle as PGN and its file name (nothing before it locks)."""
    p = _play
    cur = p.current
    if cur is None or not p.answered or p.start is None:
        return {"pgn": "", "name": ""}
    item, theme = cur
    text = export.puzzle_pgn(p.start, p.tried, p.outcome, item["id"], item.get("url"), item.get("rating"),
                             puzzles.category(item.get("themes"), theme), solution=p.line,
                             solution_at=len(p.tried) - (1 if p.wrong is not None else 0), solution_text=p.reason)
    return {"pgn": text, "name": export.puzzle_file_name(item["id"])}
