"""The phone's Books: exercise books, the pages photographed and read here (diagrams.py), the diagrams checked by hand,
and the pages' exercises solved with the PC's rules: one try, no hints before the move, sound moves are Hard and never
wrong. Missed and sound exercises come back in the Drill (books.py).

scan_read runs on the app's analysis thread: it opens no database connection and keeps the page in memory. Everything
else runs on the main thread. The photo's path is never kept; the app deletes the photo after scan_save. Every public
function returns a JSON string (phone.answer). No Qt here.
"""
from __future__ import annotations

import dataclasses
import sqlite3
from pathlib import Path

import chess

from . import analysis, board_svg, books, db, diagrams, export, phone, training

MODEL_FILE = "diagrams.npz"       # the page reader's network, in the data folder (the app copies it there)
MODEL_PATH: Path | None = None    # where the network is; None: the data folder's (tests put another one here)
BLURRY = 16                       # a diagram with more squares than this unsure of is too blurry to read
PALETTE = "PNBRQKpnbrqk."         # the pieces the palette offers; "." is an empty square
PIECE_NAMES = {"P": "pawn", "N": "knight", "B": "bishop", "R": "rook", "Q": "queen", "K": "king"}
SIDES = ((chess.WHITE, "White"), (chess.BLACK, "Black"))
PIECE_FLAGS = chess.STATUS_TOO_MUCH_MATERIAL  # more than 16 pieces or 8 pawns of a side
TASK_WORDS = {books.FIND: ("Find the move", "We check your answer with Stockfish."),
              books.OTHER: ("Another task", "You mark it right or wrong from the answer booklet."),
              books.POSITIONS: ("Just the positions", "For setting up and playing out, no score.")}
ARROW = {analysis.SOLVED: board_svg.INFO_ARROW, analysis.SOUND: board_svg.SOUND_ARROW}  # else red, as the drill
OUTCOME = {analysis.SOLVED: books.SOLVED, analysis.SOUND: books.SOUND, analysis.MISTAKE_OUTCOME: books.MISSED}

# ---------------------------------------------------------------- words

TITLE = "Books"
SCAN = "Scan a page"
NO_BOOKS = "No books yet"
EMPTY_TEXT = "Photograph a page of any book with diagrams. We find the positions; you check them."
REDO = "Redo"
NOT_STARTED = "not started"
NO_DIAGRAMS = "No diagrams on this photo"
NO_DIAGRAMS_TEXT = "Hold the phone flat over the page, with all four corners in the picture and good light."
RETAKE, CANCEL, CHECK_BY_HAND = "Retake", "Cancel", "Check by hand"
BLURRY_TEXT = "Retake the photo, or check those squares by hand."
ASK = "Tap the piece that stands there in the book."
CANT_SAVE = "Check the marked squares. The page can't be saved until it's fixed or left out."
CHOOSE_BOOK = "Choose a book or type a name."
TYPE_PAGE = "Type the page number."
KEEP_ONE = "Keep at least one diagram in."
REPLACE_TEXT = "Scanning it again replaces the positions. Your answers stay."
SAVED_TEXT = "The photo is deleted from this phone."
POSITION_SUB = "Play it out: moves are free here, nothing is scored."
HINT = "Make your move on the screen. One try."
BOOKLET = "Wrong ones stay on the page, to redo."
COMES_BACK = "Comes back in your drill tomorrow."
SOUND_GRADE = "Counts as Hard: back {when}."  # when: the Drill's schedule for a Hard answer (training.days_text)
MISSED_BACK = "The {n} you missed come back in your drill."
MISSED_ONE = "The one you missed comes back in your drill."
MISSED_STAY = "The {n} marked wrong stay on the page, to redo."
MISSED_STAY_ONE = "The one marked wrong stays on the page, to redo."
NEXT_IN_BOOK = "Next in this book: page {n}."
DELETE_TEXT = "Its pages and exercises are deleted on all your devices. Cards already in your drill stay."


def _s(n: int) -> str:
    return "" if n == 1 else "s"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{_s(n)}"


def _join(items: list[str]) -> str:
    """'7', '7 and 11', '7, 9 and 11'."""
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _line(t: books.Tally) -> str:
    """A book's or a page's counts: '12 exercises · 10 solved · 2 to redo', parts at 0 left out, 'not started' before any
    answer."""
    if not t.answered:
        return NOT_STARTED
    parts = []
    if t.total:
        parts.append(_plural(t.total, "exercise"))
    if t.solved:
        parts.append(f"{t.solved} solved")
    if t.redo:
        parts.append(f"{t.redo} to redo")
    if t.open:
        parts.append(f"{t.open} open")
    return " · ".join(parts)


def _board(board: chess.Board, orientation: chess.Color = chess.WHITE, *, lastmove: chess.Move | None = None,
           arrows: list[board_svg.Arrow] | None = None, fill: dict[int, str] | None = None,
           interactive: bool = False) -> dict:
    """A board for the phone's screens, as phone.board_view gives it, with squares that can be filled in."""
    return {"svg": board_svg.svg(board, orientation, lastmove, arrows or [], fill), "fen": board.fen(),
            "flip": orientation == chess.BLACK,
            "legal": [m.uci() for m in board.legal_moves] if interactive else [], "promotion": "ask"}


def _legal(board: chess.Board, uci: str) -> chess.Move | None:
    """The move as uci, when it's legal here; None otherwise."""
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        return None
    return move if move in board.legal_moves else None


# ---------------------------------------------------------------- the books

def _books_dict() -> dict:
    con = db.db()
    rows = books.books(con)
    redo = books.due_redo(con)
    return {
        "title": TITLE,
        "scan": SCAN,
        "empty": None if rows else {"title": NO_BOOKS, "text": EMPTY_TEXT, "button": SCAN},
        "redo": {"title": f"{_plural(redo, 'exercise')} to redo", "text": "The ones you missed, due today",
                 "button": REDO} if redo else None,
        "books": [{"uid": b["uid"], "name": b["name"], "line1": _plural(len(books.pages(con, b["uid"])), "page"),
                   "line2": _line(books.book_tally(con, b["uid"]))} for b in rows],
    }


def _book_dict(uid: str) -> dict:
    con = db.db()
    found = books.book(con, uid)
    if found is None:
        raise ValueError("That book isn't there any more.")
    name = found["name"]
    return {
        "uid": uid,
        "name": name,
        "pages": [{"uid": p["uid"], "title": f"Page {p['number']}", "line": _line(books.page_tally(con, p["uid"]))}
                  for p in books.pages(con, uid)],
        "menu": [{"id": "rename", "label": "Rename book"}, {"id": "delete", "label": "Delete book"}],
        "delete": {"title": f"Delete {name}?", "text": DELETE_TEXT, "confirm": "Delete", "cancel": "Keep it"},
    }


@phone.answer
def books_screen() -> dict:
    """The Books list: the scan button, the redo card when exercises are due, and each book's counts."""
    return _books_dict()


@phone.answer
def book_open(uid: str) -> dict:
    """One book: its pages with their counts, the overflow menu and the delete dialog's words."""
    return _book_dict(uid)


@phone.answer
def book_rename(uid: str, name: str) -> dict:
    """Renames the book (a blank name keeps the old one); the book's screen again."""
    if name.strip():
        books.rename(db.db(), uid, name)
    return _book_dict(uid)


@phone.answer
def book_delete(uid: str) -> dict:
    """Deletes the book with its pages and exercises (the drill's cards stay); the Books list again."""
    books.delete(db.db(), uid)
    return _books_dict()


# ---------------------------------------------------------------- the scan

@dataclasses.dataclass
class _Diagram:
    """One diagram of the page: what the reader saw, and the position as it stands now."""
    read: list[str]           # the reader's symbols, a8 .. h1 ("." for an empty square)
    confidence: list[float]   # how sure the reader was of each square
    unsure: list[int]         # the squares the reader wants checked
    pieces: list[str]         # the position now, with your changes
    turn: chess.Color
    out: bool = False         # left out: not an exercise
    checked: set[int] = dataclasses.field(default_factory=set)  # squares you've set

    def marked(self) -> list[int]:
        """The squares still to check, in reading order."""
        return sorted(i for i in self.unsure if i not in self.checked)


@dataclasses.dataclass
class _Scan:
    """The page being scanned, and what the save screen and the fix screen show of it."""
    diagrams: list[_Diagram]
    by_hand: bool = False          # the blurry diagrams are being checked by hand
    book_uid: str = ""
    new_book: str = ""
    page: int | None = None
    task: str = books.FIND
    task_text: str = ""
    n: int = 1                     # the diagram on the fix screen (1-based)
    square: int | None = None      # the square on the fix screen (0 .. 63); None: none to show


_scan: _Scan | None = None                       # the page being checked; None: none
_model: diagrams.SquareModel | None = None       # the reader's network, loaded once
_model_file: Path | None = None


def _load_model() -> diagrams.SquareModel:
    """The page reader's network from the data folder (or MODEL_PATH), loaded once. Runs on the analysis thread."""
    global _model, _model_file
    path = MODEL_PATH or db.data_dir() / MODEL_FILE
    if _model is None or _model_file != path:
        _model, _model_file = diagrams.SquareModel.load(path), path
    return _model


def _from_reader(d: diagrams.Diagram) -> _Diagram:
    return _Diagram(read=list(d.pieces), confidence=[float(c) for c in d.confidence], unsure=sorted(d.unsure),
                    pieces=list(d.pieces), turn=chess.BLACK if d.black_to_move else chess.WHITE)


@phone.answer
def scan_read(path: str) -> dict:
    """Reads a photo's diagrams. Runs on the app's analysis thread: no database connection, the page kept in memory,
    the path not kept. ok False when the photo can't be read: the scan then says there are no diagrams."""
    global _scan
    try:
        found = diagrams.read_page(diagrams.load_image(path), _load_model())
    except Exception:
        _scan = _Scan(diagrams=[])
        return {"ok": False}
    _scan = _Scan(diagrams=[_from_reader(d) for d in found])
    return {"ok": True}


def _need() -> _Scan:
    if _scan is None:
        raise ValueError("No photo is being checked. Take or choose a photo first.")
    return _scan


def _diagram(s: _Scan, n: int) -> _Diagram:
    if not 1 <= n <= len(s.diagrams):
        raise ValueError("There's no diagram with that number.")
    return s.diagrams[n - 1]


def _position(d: _Diagram) -> chess.Board:
    """The diagram's position as it stands: its pieces and the side to move (no castling, as a book shows none)."""
    board = chess.Board(None)
    for i, symbol in enumerate(d.pieces):
        if symbol != ".":
            board.set_piece_at(diagrams.square_at(i), chess.Piece.from_symbol(symbol))
    board.turn = d.turn
    return board


def _reason(board: chess.Board) -> str:
    """Why the position can't be right, in words ('' when it can): chess.Board.status()'s flags, in words."""
    status = board.status()
    if status == chess.STATUS_VALID:
        return ""
    for colour, side in SIDES:
        kings = len(board.pieces(chess.KING, colour))
        if kings == 0:
            return f"{side} has no king"
        if kings > 1:
            return f"{side} has two kings"
    if status & chess.STATUS_PAWNS_ON_BACKRANK:
        return "a pawn on the back rank"
    if status & chess.STATUS_OPPOSITE_CHECK:
        return "the side not to move is in check"
    if status & PIECE_FLAGS:
        return "too many pieces"
    return "the position can't be right"


def _problem_title(n: int, reason: str) -> str:
    return f"Diagram {n} can't be right: {reason}"


def _status(d: _Diagram) -> str:
    """read (green), check (orange: squares to check), impossible (the position can't be right) or out (left out)."""
    if d.out:
        return "out"
    if _reason(_position(d)):
        return "impossible"
    return "check" if d.marked() else "read"


def _to_check(s: _Scan) -> list[int]:
    """The diagrams (1-based) that need you: to check, or impossible."""
    return [i for i, d in enumerate(s.diagrams, 1) if _status(d) in ("check", "impossible")]


def _name(i: int) -> str:
    return chess.square_name(diagrams.square_at(i))


def _index(name: str) -> int:
    """A square's index (0 = a8 .. 63 = h1) from its name."""
    try:
        sq = chess.parse_square(name.strip().lower())
    except ValueError:
        raise ValueError("That isn't a square of the board.") from None
    return (7 - chess.square_rank(sq)) * 8 + chess.square_file(sq)


def _piece_label(symbol: str) -> str:
    if symbol == ".":
        return "Empty square"
    colour = "White" if symbol.isupper() else "Black"
    return f"{colour} {PIECE_NAMES[symbol.upper()]}"


def _article(symbol: str) -> str:
    """'a black bishop', 'an empty square': the reader's piece in a sentence."""
    if symbol == ".":
        return "an empty square"
    return "a " + _piece_label(symbol).lower()


def _turn_line(s: _Scan) -> str:
    """'White on all 12', or 'White on 9, Black on 3'."""
    n = len(s.diagrams)
    if not n:
        return ""
    white = sum(d.turn == chess.WHITE for d in s.diagrams)
    if white == n:
        return f"White on all {n}"
    if white == 0:
        return f"Black on all {n}"
    return f"White on {white}, Black on {n - white}"


def _check_problem(s: _Scan) -> str:
    """What stops the page being saved, about its diagrams: '' when nothing does."""
    for i, d in enumerate(s.diagrams, 1):
        reason = "" if d.out else _reason(_position(d))
        if reason:
            return _problem_title(i, reason)
    waiting = sum(_status(d) == "check" for d in s.diagrams)
    return f"Check {_plural(waiting, 'diagram')} first." if waiting else ""


def _fens(s: _Scan) -> list[str]:
    """The positions that stay in the page, in order."""
    return [_position(d).fen() for d in s.diagrams if not d.out]


def _read_text(n: int, statuses: list[str], to_check: list[int]) -> str:
    """'1 read. 2 to check: 7 and 11.', 'All 10 read.', '6 read. 4 left out.' (both parts when some are left out too)."""
    read, out = statuses.count("read"), statuses.count("out")
    if to_check:
        parts = [f"{read} read. {len(to_check)} to check: {_join([str(i) for i in to_check])}."]
    elif out:
        parts = [f"{read} read."]
    else:
        return f"All {n} read."
    if out:
        parts.append(f"{out} left out.")
    return " ".join(parts)


def _scan_screen(s: _Scan) -> dict:
    """The scan screen: the diagrams in a grid, the book and page to save to, and what to do next."""
    con = db.db()
    n = len(s.diagrams)
    statuses = [_status(d) for d in s.diagrams]
    to_check = _to_check(s)
    blurry = sum(len(d.unsure) > BLURRY for d in s.diagrams)
    state, error = "read", None
    text = ""
    if n == 0:
        state, text = "none", NO_DIAGRAMS_TEXT
        error = {"title": NO_DIAGRAMS, "text": NO_DIAGRAMS_TEXT,
                 "buttons": [{"id": "retake", "label": RETAKE}, {"id": "cancel", "label": CANCEL}]}
    else:
        text = _read_text(n, statuses, to_check)
    if blurry and not s.by_hand:
        state = "blurry"
        error = {"title": f"{_plural(n, 'diagram')} found, {blurry} too blurry to read", "text": BLURRY_TEXT,
                 "buttons": [{"id": "retake", "label": RETAKE}, {"id": "check", "label": CHECK_BY_HAND}]}
    return {
        "state": state,
        "title": SCAN if n == 0 else f"{_plural(n, 'diagram')} found",
        "text": text,
        "diagrams": [{"n": i, "board": _board(_position(d)), "status": st,
                      "turn": "white" if d.turn == chess.WHITE else "black"}
                     for i, (d, st) in enumerate(zip(s.diagrams, statuses, strict=True), 1)],
        "turn_line": _turn_line(s),
        "books": [{"uid": r["uid"], "name": r["name"]} for r in books.books(con)],
        "book_uid": s.book_uid,
        "new_book": s.new_book,
        "page": s.page,
        "task": s.task,
        "tasks": [{"id": t, "title": TASK_WORDS[t][0], "text": TASK_WORDS[t][1]} for t in books.TASKS],
        "task_text": s.task_text,
        "error": error,
        "primary": {"id": "check", "label": f"Check {_plural(len(to_check), 'diagram')}"} if to_check
        else {"id": "save", "label": "Save page"},
        "retake": RETAKE,
        "problem": "" if n == 0 else _blocker(s, con),
    }


def _next_target(s: _Scan) -> tuple[str, int]:
    """Where Next goes from the fix screen: ('square', index) in this diagram, ('diagram', n), or ('done', 0)."""
    d = _diagram(s, s.n)
    cur = -1 if s.square is None else s.square
    candidates = [] if d.out else [i for i in d.marked() if i != s.square]  # a left-out diagram has no squares to check
    if candidates:
        later = [i for i in candidates if i > cur]
        return "square", (later or candidates)[0]
    for k in range(s.n + 1, len(s.diagrams) + 1):
        if _status(s.diagrams[k - 1]) in ("check", "impossible"):
            return "diagram", k
    return "done", 0


def _fix(s: _Scan) -> dict:
    """The fix screen for the diagram on it: its board with the square to check marked, the reader's read of it, the
    palette and the side to move."""
    d = _diagram(s, s.n)
    marked = d.marked()
    sq = s.square
    reason = "" if d.out else _reason(_position(d))
    if sq is None:
        text = ""
    elif sq in d.checked:  # set by you: the line names the new piece, not the reader's read
        text = f"{_name(sq)}: now {_article(d.pieces[sq])}."
    else:
        text = f"{_name(sq)}: we read {_article(d.read[sq])}, {round(d.confidence[sq] * 100)} % sure."
    kind, value = _next_target(s)
    if kind == "square":
        following = {"id": "square", "label": f"Next: {_name(value)}"}
    elif kind == "diagram":
        following = {"id": "diagram", "label": "Next diagram"}
    else:
        following = {"id": "done", "label": "Done"}
    n = s.n
    return {
        "n": n,
        "title": f"Diagram {n} of {len(s.diagrams)}",
        "sub": "Left out" if d.out else f"{_plural(len(marked), 'square')} to check" if marked else "Looks right",
        # board_svg fills by python-chess square (0 = a1); the reader's index counts from a8, so map it
        "board": _board(_position(d), fill={diagrams.square_at(sq): board_svg.SELECTED_FILL} if sq is not None else None),
        "square": _name(sq) if sq is not None else "",
        "text": text,
        "ask": ASK,
        "pieces": [{"id": p, "label": _piece_label(p)} for p in PALETTE],
        "turn": "white" if d.turn == chess.WHITE else "black",
        "turns": [{"id": "white", "label": "White to move"}, {"id": "black", "label": "Black to move"}],
        "problem": {"title": _problem_title(n, reason), "text": CANT_SAVE} if reason else None,
        "leave": "Put it back" if d.out else "Leave it out",
        "next": following,
    }


def _focus(s: _Scan, n: int) -> None:
    """The fix screen on diagram n, its first square to check selected."""
    s.n = n
    marked = _diagram(s, n).marked()
    s.square = marked[0] if marked else None


@phone.answer
def scan_view() -> dict:
    """The scan screen as it is."""
    return _scan_screen(_need())


@phone.answer
def scan_set(field: str, value: str | int | None) -> dict:
    """Sets one choice of the save form: book_uid (a book chip), new_book (a typed name), page, task or task_text."""
    s = _need()
    if field == "book_uid":
        s.book_uid, s.new_book = str(value or ""), ""
    elif field == "new_book":
        s.new_book, s.book_uid = str(value or ""), ""
    elif field == "page":
        s.page = _page_number(value)
    elif field == "task":
        if value not in books.TASKS:
            raise ValueError("A page asks for the move, another task or only positions.")
        s.task = str(value)
    elif field == "task_text":
        s.task_text = str(value or "")
    else:
        raise ValueError(f"The save form has no {field}.")
    return _scan_screen(s)


def _page_number(value: str | int | None) -> int | None:
    try:
        number = int(str(value).strip())
    except ValueError:
        return None
    return number if number >= 1 else None


@phone.answer
def scan_by_hand() -> dict:
    """The blurry diagrams are to be checked by hand: the scan screen without the blur error."""
    s = _need()
    s.by_hand = True
    return _scan_screen(s)


@phone.answer
def scan_diagram(n: int) -> dict:
    """Opens diagram n on the fix screen, its first square to check selected."""
    s = _need()
    _diagram(s, n)
    _focus(s, n)
    return _fix(s)


@phone.answer
def scan_square(square: str) -> dict:
    """Selects a square of the diagram on the fix screen (the palette then sets it)."""
    s = _need()
    s.square = _index(square)
    return _fix(s)


@phone.answer
def scan_piece(symbol: str) -> dict:
    """Sets the selected square to a palette piece ('.' for an empty square); the square counts as checked."""
    s = _need()
    d = _diagram(s, s.n)
    if symbol not in PALETTE:
        raise ValueError("That piece isn't on the palette.")
    if s.square is not None:
        d.pieces[s.square] = symbol
        d.checked.add(s.square)
    return _fix(s)


@phone.answer
def scan_turn(n: int, colour: str, from_grid: bool = False) -> dict:
    """Who moves in diagram n: from the grid (from_grid) the scan screen, else the fix screen."""
    s = _need()
    d = _diagram(s, n)
    if colour not in ("white", "black"):
        raise ValueError("The side to move is white or black.")
    d.turn = chess.WHITE if colour == "white" else chess.BLACK
    if from_grid:
        return _scan_screen(s)
    if s.n != n:
        _focus(s, n)
    return _fix(s)


@phone.answer
def scan_leave(n: int) -> dict:
    """Leaves diagram n out of the page, or puts it back."""
    s = _need()
    d = _diagram(s, n)
    if s.n != n:
        _focus(s, n)
    d.out = not d.out
    return _fix(s)


@phone.answer
def scan_next() -> dict:
    """Next on the fix screen: the next square to check, or the next diagram with something to check. 'Done' (no
    move) is for the screen to leave for the scan screen."""
    s = _need()
    kind, value = _next_target(s)
    if kind == "square":
        s.square = value
    elif kind == "diagram":
        _focus(s, value)
    return _fix(s)


@phone.answer
def scan_cancel() -> dict:
    """Drops the read page: nothing of it is kept."""
    global _scan
    _scan = None
    return {"cancelled": True}


def _book_uid(s: _Scan, con: sqlite3.Connection) -> str:
    """The book the page goes to: the chosen book, else a book of the typed name; '' when there's none yet."""
    if s.book_uid and books.book(con, s.book_uid) is not None:
        return s.book_uid
    name = s.new_book.strip()
    return (books.find_by_name(con, name) or "") if name else ""


def _blocker(s: _Scan, con: sqlite3.Connection) -> str:
    """What stops the page being saved, in the order the screen asks: the diagrams, then the book, the page number and
    one diagram kept in. '' when nothing does. The scan screen shows it, and Save gives the same words."""
    problem = _check_problem(s)
    if problem:
        return problem
    if not _book_uid(s, con) and not s.new_book.strip():
        return CHOOSE_BOOK
    if s.page is None:
        return TYPE_PAGE
    return "" if _fens(s) else KEEP_ONE


def _save_out(saved: bool, *, problem: str = "", exists: dict | None = None, title: str = "", text: str = "",
              page_uid: str = "", buttons: list[dict] | None = None) -> dict:
    return {"saved": saved, "exists": exists, "title": title, "text": text, "page_uid": page_uid,
            "buttons": buttons or [], "problem": problem}


@phone.answer
def scan_save(replace: bool = False) -> dict:
    """Saves the page: its exercises, and the photo's read is dropped. A page already in the book asks first
    (exists); replace=True replaces it, keeping the answers of the positions that stay the same."""
    global _scan
    s = _need()
    con = db.db()
    problem = _blocker(s, con)
    if problem:
        return _save_out(False, problem=problem)
    book_uid = _book_uid(s, con)
    number = s.page if s.page is not None else 0
    if book_uid and books.page_uid(con, book_uid, number) and not replace:
        found = books.book(con, book_uid)  # there: _book_uid checked it
        name = found["name"] if found is not None else s.new_book.strip()
        return _save_out(False, exists={"title": f"Page {number} is already in {name}", "text": REPLACE_TEXT,
                                        "replace": "Replace", "cancel": "Cancel"})
    if not book_uid:
        book_uid = books.create(con, s.new_book)
    fens = _fens(s)
    page = books.save_page(con, book_uid, number, fens, s.task, s.task_text.strip())
    _scan = None
    return _save_out(True, title=f"Page {number} saved: {_plural(len(fens), 'exercise')}", text=SAVED_TEXT,
                     page_uid=page, buttons=[{"id": "solve", "label": "Solve exercise 1"},
                                             {"id": "later", "label": "Later"}])


# ---------------------------------------------------------------- solving a page

@dataclasses.dataclass
class _Ex:
    """The page being solved: its book and page, and the exercises still to come (the first one is on screen)."""
    book_uid: str
    book: str
    page_uid: str
    page: int
    task: str
    task_text: str
    count: int
    queue: list[str]                                              # exercise uids still to come
    row: sqlite3.Row | None = None                                # the exercise on screen; None: the page is done
    start: chess.Board = dataclasses.field(default_factory=chess.Board)  # the exercise's position
    board: chess.Board = dataclasses.field(default_factory=chess.Board)  # the position on screen (positions: moved)
    orientation: chess.Color = chess.WHITE                        # the side to move at the start: at the bottom
    answered: bool = False
    mark: bool = False                                            # booklet task: the mark is showing
    tried: chess.Move | None = None
    solution: str = ""                                            # the best move's uci, once judged or shown
    result: dict | None = None
    line_start: chess.Board | None = None                         # where the solution's line starts
    line: list[chess.Move] = dataclasses.field(default_factory=list)
    pos: int = 0                                                  # moves of the line on the board
    arrows: list[board_svg.Arrow] = dataclasses.field(default_factory=list)


_ex: _Ex | None = None


def _current() -> _Ex:
    if _ex is None:
        raise ValueError("No exercise is open. Open a page of a book first.")
    return _ex


def _load(x: _Ex) -> None:
    """The exercise at the front of the queue, as it starts: its position, nothing answered."""
    x.answered, x.mark, x.tried, x.solution, x.result = False, False, None, "", None
    x.line_start, x.line, x.pos, x.arrows = None, [], 0, []
    con = db.db()
    while x.queue:
        row = con.execute("SELECT * FROM book_exercises WHERE uid=?", (x.queue[0],)).fetchone()
        if row is not None:
            x.row = row
            x.start = chess.Board(row["fen"])
            x.board = x.start.copy()
            x.orientation = x.start.turn
            x.solution = row["solution"] or ""
            return
        x.queue.pop(0)  # taken off the page meanwhile
    x.row = None


def _evaluate(x: _Ex) -> tuple[int, str]:
    """Stockfish's score of the exercise's position (from the side to move) and its best move ('' when none)."""
    cp, pv = analysis.evaluate(phone.engine(), x.start, analysis.ATTEMPT_LIMIT)
    return analysis.pov(cp, x.start.turn), pv[0].uci() if pv else ""


def _result(x: _Ex, status: str, move: chess.Move, best: chess.Move | None, a: analysis.Attempt,
            days: int | None) -> dict:
    """The verdict as the exercise shows it: its title, the words, the book's task (after a solve) and the drill's word
    (days: when the drill card comes back)."""
    mine = export.move_label(x.start, move)
    label = export.move_label(x.start, best) if best is not None else ""
    if status == books.SOLVED:
        return {"kind": status, "title": "Solved",
                "spans": phone.spans(("b", f"{label} is the move."), ("", f" {a.move_text}" if a.move_text else "")),
                "book": f"From the book: {x.task_text}" if x.task_text else "", "grade": None}
    if status == books.MISSED:
        return {"kind": status, "title": "Missed",
                "spans": phone.spans(("", f"You played {mine}. {a.try_text} "), ("b", f"{label} was the move.")),
                "book": "", "grade": phone.spans(COMES_BACK)}
    return {"kind": status, "title": "Sound, not the best",
            "spans": phone.spans(("", f"Your move keeps everything you had. {label} wins more: it's shown beside yours "
                                      "on the board, with its line.")),
            "book": "", "grade": phone.spans(SOUND_GRADE.format(when=training.days_text(days or 1)))}


def _judged(x: _Ex, move: chess.Move, a: analysis.Attempt) -> None:
    """A find exercise's one try, judged: its status and drill card, the solution's line and the verdict."""
    if x.row is None:  # the page is done: nothing to judge
        return
    best = a.best_pv[0] if a.best_pv else None
    status = OUTCOME[a.outcome]
    best_uci = best.uci() if best is not None else x.solution
    days = books.answer(db.db(), x.row["uid"], status, tried=move.uci(), solution=best_uci)
    x.answered, x.tried, x.solution = True, move, best_uci
    x.line_start = x.start.copy()
    x.line = training.playable(x.start, a.best_pv)
    x.pos = min(1, len(x.line)) if status == books.SOLVED and best == move else 0
    x.arrows = board_svg.move_arrows(move, best, ARROW.get(a.outcome, board_svg.PLAYED_ARROW))
    x.result = _result(x, status, move, best, a, days)


def _on_board(x: _Ex) -> tuple[chess.Board, chess.Move | None, list[board_svg.Arrow]]:
    """The position on the board, the move that led there, and the arrows (the solution's, before its first move)."""
    if x.answered and x.line_start is not None:
        board = x.line_start.copy(stack=False)
        for move in x.line[:x.pos]:
            board.push(move)
        return board, (x.line[x.pos - 1] if x.pos else None), (x.arrows if x.pos == 0 else [])
    return x.board, (x.board.peek() if x.board.move_stack else None), []


def _buttons(x: _Ex) -> list[dict]:
    if x.task == books.POSITIONS:
        return [{"id": "next", "label": "Next position"}]
    if x.answered:
        return [{"id": "next", "label": "Next exercise"}]
    if x.task == books.OTHER:
        return [] if x.mark else [{"id": "show", "label": "Show the answer"}, {"id": "skip", "label": "Skip"}]
    return [{"id": "skip", "label": "Skip"}]


def _mark(x: _Ex) -> dict | None:
    if x.task != books.OTHER or x.answered or not x.mark or x.row is None:
        return None
    return {"title": f"Exercise {x.row['number']}: check the answer booklet",
            "task": f"From the book: {x.task_text}" if x.task_text else "", "text": BOOKLET,
            "right": "Right", "wrong": "Wrong"}


def _done(x: _Ex, error: str = "") -> dict:
    """The page is done: its count, the misses that come back, and the next page of the book."""
    con = db.db()
    t = books.page_tally(con, x.page_uid)
    next_page = books.next_number(con, x.book_uid)
    positions = x.task == books.POSITIONS
    title = f"Page {x.page} done" if positions else f"Page {x.page} done: {t.solved} of {t.total} solved"
    if positions or not t.missed:
        missed = ""
    elif x.task == books.OTHER:  # marked wrong from the answer booklet: no solution, so no drill card
        missed = MISSED_STAY_ONE if t.missed == 1 else MISSED_STAY.format(n=t.missed)
    else:
        missed = MISSED_ONE if t.missed == 1 else MISSED_BACK.format(n=t.missed)
    text = " ".join(s for s in (missed, NEXT_IN_BOOK.format(n=next_page)) if s)
    out = {
        "title": "", "sub": "", "board": _board(x.board, x.orientation), "prompt": "", "hint": "", "answered": True,
        "kind": x.task, "result": None, "mark": None, "line": None, "buttons": [],
        "done": {"title": title, "text": text,
                 "next_page": next_page,
                 "buttons": [{"id": "scan", "label": f"Scan page {next_page}"}, {"id": "books", "label": "Back to Books"}]},
        "page_uid": x.page_uid, "book_uid": x.book_uid,
    }
    if error:
        out["error"] = error
    return out


def _view(x: _Ex | None = None, error: str = "") -> dict:
    """The exercise as the phone shows it: its title and position, the board, the verdict, the solution's line."""
    if x is None:
        x = _current()
    if x.row is None:
        return _done(x, error)
    n = x.row["number"]
    positions = x.task == books.POSITIONS
    board, last, arrows = _on_board(x)
    out = {
        "uid": x.row["uid"],  # the exercise's own uid: mobile_setup.setup_start takes it
        "title": f"Position {n} of {x.count}" if positions else f"Exercise {n} of {x.count}",
        "sub": POSITION_SUB if positions else f"{x.book} · page {x.page}",
        "board": _board(board, x.orientation, lastmove=last, arrows=arrows, interactive=not x.answered and not x.mark),
        "prompt": "" if x.answered else f"{training.side_name(board.turn)} to move.",
        "hint": "" if x.answered or positions else HINT,
        "answered": x.answered,
        "kind": x.task,
        "result": x.result if x.answered else None,
        "mark": _mark(x),
        "line": ({"labels": training.line_labels(x.line_start, x.line), "pos": x.pos}
                 if x.answered and x.line and x.line_start is not None else None),
        "buttons": _buttons(x),
        "done": None,
        "page_uid": x.page_uid,
        "book_uid": x.book_uid,
    }
    if error:
        out["error"] = error
    return out


@phone.answer
def exercise_start(page_uid: str, number: int = 0) -> dict:
    """Opens a page for solving: its first open exercise (number 0), or the exercise with that number."""
    global _ex
    con = db.db()
    page = books.page(con, page_uid)
    if page is None:
        raise ValueError("That page isn't there any more.")
    rows = books.queue(con, page_uid)
    uids = [r["uid"] for r in rows]
    if number:
        at = next((i for i, r in enumerate(rows) if r["number"] == number), None)
        if at is not None:
            uids = uids[at:]
    found = books.book(con, page["book_uid"])
    _ex = _Ex(book_uid=page["book_uid"], book=found["name"] if found is not None else "", page_uid=page_uid,
              page=page["number"], task=page["task"], task_text=page["task_text"] or "",
              count=len(books.exercises(con, page_uid)), queue=uids)
    _load(_ex)
    return _view(_ex)


@phone.answer
def exercise_view() -> dict:
    """The exercise on screen as it is."""
    return _view()


@phone.answer
def exercise_move(uci: str) -> dict:
    """Your one try at the exercise, as a move in uci (free moves on a positions page). A find exercise is judged at once
    (Stockfish); an answer-booklet exercise shows its mark, and the right or wrong is marked by exercise_mark."""
    x = _current()
    if x.row is None or x.answered or x.mark:
        return _view(x)
    move = _legal(x.board, uci)
    if move is None:
        return _view(x, error="That move isn't legal here.")
    if x.task == books.POSITIONS:
        x.board.push(move)
        return _view(x)
    if x.task == books.OTHER:  # the answer booklet judges it: no engine here
        x.tried, x.mark = move, True
        return _view(x)
    try:
        before, best = _evaluate(x)
        attempt = analysis.check_attempt(phone.engine(), x.row["fen"], move, target_uci=(x.solution or best) or None,
                                         before_cp=before)
    except Exception as exc:  # the move doesn't count: the exercise stays open
        return _view(x, error=f"Couldn't check the move: {exc}")
    _judged(x, move, attempt)
    return _view(x)


@phone.answer
def exercise_skip() -> dict:
    """Skip: the exercise is set aside as skipped (no drill card) and the next one shows."""
    x = _current()
    if x.row is None or x.answered or x.task == books.POSITIONS:
        return _view(x)
    books.skip(db.db(), x.row["uid"])
    x.queue.pop(0)
    _load(x)
    return _view(x)


@phone.answer
def exercise_show() -> dict:
    """Show the answer, with no move (an answer-booklet exercise): the mark shows. No engine: the booklet has the answer."""
    x = _current()
    if x.row is None or x.answered or x.mark or x.task != books.OTHER:
        return _view(x)
    x.mark = True
    return _view(x)


@phone.answer
def exercise_mark(right: bool) -> dict:
    """The answer booklet's verdict on the mark: right, or wrong (wrong comes back in the drill)."""
    x = _current()
    if x.row is None or x.answered or not x.mark:
        return _view(x)
    status = books.RIGHT if right else books.WRONG
    books.answer(db.db(), x.row["uid"], status, tried=x.tried.uci() if x.tried is not None else "", solution=x.solution)
    x.answered, x.mark = True, False
    x.result = {"kind": status, "title": "Right" if right else "Wrong", "spans": [], "book": "",
                "grade": None if right else phone.spans(BOOKLET)}
    return _view(x)


@phone.answer
def exercise_step(delta: int) -> dict:
    """One move forward (1) or back (-1) in the solution's line, after the answer."""
    x = _current()
    if x.answered and x.line:
        x.pos = max(0, min(len(x.line), x.pos + delta))
    return _view(x)


@phone.answer
def exercise_next() -> dict:
    """The next exercise (or position) after an answer; after the last one, the page is done."""
    x = _current()
    if x.row is None or (x.task != books.POSITIONS and not x.answered):
        return _view(x)
    x.queue.pop(0)
    _load(x)
    return _view(x)
