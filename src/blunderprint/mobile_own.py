"""Training on your own games on the phone, beside the Drill: Play it out (playout.py), What's hanging? (hanging.py) and
Where did it go wrong? (spot.py). Every public function returns a JSON string (phone.answer). No Qt here.

One screen shows all three, so every answer has the same shape: a title and what Android's back does, and then what
there is of a board, its words, steps through a game, rows to tap and buttons, each named by an id. The phone sends the
id back (own_button, own_row) and knows nothing about the exercises. {"closed": true} says the screen is to be left."""
from __future__ import annotations

import io
import random
import sqlite3
import time
from typing import Protocol

import chess
import chess.pgn

from . import analysis, board_svg, db, explain, hanging, own, phone, playout, praise, reasons, spot, training

REPLY_DELAY_MS = 300  # Stockfish's answer comes after your own move has landed
RESULT_WORD = {"win": "won", "draw": "drew", "loss": "lost"}
RESULT_TEXT = {"win": "Win", "loss": "Loss", "draw": "Draw"}
FOUND_FILL = "#3fa55acc"    # what hangs and you tapped it…
MISSED_FILL = "#e5484dcc"   # …what hangs and you didn't…
WRONG_FILL = "#e2a336cc"    # …and what you tapped but doesn't hang
NO_GAMES = "Analyse a game first: open it in Games and tap Analyse now."


def _s(n: int) -> str:
    return "" if n == 1 else "s"


def _button(id_: str, label: str, primary: bool = False, enabled: bool = True) -> dict:
    return {"id": id_, "label": label, "primary": primary, "enabled": enabled}


def _row(key: str, title: str, line: str, style: str = "") -> dict:
    return {"key": key, "title": title, "line": line, "style": style}


def _name(g: sqlite3.Row) -> str:
    """'17 Dec · opponent'."""
    return " · ".join(x for x in (praise.day_text(g["date"]), g["opponent"] or f"{g['white']} – {g['black']}") if x)


class _Exercise(Protocol):
    """One of the three. The functions below hand it what was tapped and answer with view()."""

    def view(self) -> dict: ...
    def button(self, id_: str) -> None: ...
    def row(self, key: str) -> None: ...
    def move(self, uci: str) -> None: ...
    def square(self, name: str) -> None: ...
    def go_on(self) -> None: ...
    def back(self) -> bool: ...       # False: the screen is to be left
    def leave(self) -> str: ...       # what leaving logged


class _Base:
    """What an exercise doesn't use does nothing."""

    title = ""
    area = ""

    def __init__(self) -> None:
        self.started = time.monotonic()
        self.answered = 0
        self.right = 0
        self.message = ""

    def button(self, id_: str) -> None: ...
    def row(self, key: str) -> None: ...
    def move(self, uci: str) -> None: ...
    def square(self, name: str) -> None: ...
    def go_on(self) -> None: ...

    def _view(self, **parts) -> dict:
        out: dict = {"title": self.title, "back": "Back", "text": [], "rows": [], "buttons": [], "message": self.message}
        out.update(parts)
        return out

    def _note(self) -> str:
        return f"{self.answered} position{_s(self.answered)}, {self.right} right"

    def leave(self) -> str:
        if not self.answered:
            return ""
        text = own.log_minutes(db.db(), self.area, self.title, time.monotonic() - self.started, self._note())
        self.answered = self.right = 0
        return text


# ------------------------------------------------------------------ Play it out

class _Playout(_Base):
    title = "Play it out"
    area = "Play"

    def __init__(self, game_id: int = 0) -> None:
        super().__init__()
        self.att: playout.Attempt | None = None
        if game_id > 0:
            self.row(str(game_id))

    def _finished(self, won: bool) -> None:
        self.answered += 1
        self.right += int(won)

    def _note(self) -> str:
        return f"{self.answered} position{_s(self.answered)}, {self.right} won"

    def _start(self, pos: playout.Position | None) -> None:
        self.att = playout.Attempt(phone.engine, pos, self._finished) if pos is not None else None

    def _list(self) -> dict:
        con = db.db()
        found, tried = playout.positions(con), playout.standing(con)
        if not found:
            text = ("No game here yet where you were clearly winning and didn't win. When one gets away, its position "
                    "waits here.")
            return self._view(text=phone.spans(text))
        rows = []
        for p in found:
            n, won = tried.get(p.game["hash"], (0, False))
            state = "won since" if won else f"tried {n} time{_s(n)}" if n else "not played yet"
            rows.append(_row(str(p.game["id"]), _name(p.game),
                             f"{analysis.score_text(p.score)} at move {p.ply // 2 + 1}, and you "
                             f"{RESULT_WORD[p.game['user_result']]} · {state}", "good" if won else ""))
        return self._view(
            text=phone.spans("You were clearly winning in these games and didn't win. Play on from there against Stockfish "
                             f"until you win, or until the win is gone (under {analysis.score_text(playout.SLIPPED)})."),
            rows=rows, buttons=[_button("next", "Play the next one", primary=True)])

    def view(self) -> dict:
        att = self.att
        if att is None:
            return self._list()
        side = explain.side(att.me)
        g = att.pos.game
        if att.state == "over":
            heading = "Won" if att.won else "Not won" if att.won is not None else "Stopped"
            buttons = [_button("next", "Next position", primary=bool(att.won)),
                       _button("again", "Play it again", primary=not att.won), _button("game", "See the game")]
        else:
            heading = f"You are {side}. Win this." if att.state == "player" else "Stockfish is thinking…"
            buttons = [_button("giveup", "Give up")]
        text = att.feedback or phone.spans(
            f"{_name(g)}. You stood {analysis.score_text(att.pos.score)} here, at move {att.pos.ply // 2 + 1}.")
        board = att.view_board
        view = self._view(
            back="Back to the list", heading=heading, text=text, buttons=buttons, follow=att.state != "over",
            board=phone.board_view(board, att.me, board.peek() if board.move_stack else None, att.arrows,
                                   interactive=att.state == "player"))
        if att.state == "thinking":
            view |= {"then": "continue", "delay_ms": REPLY_DELAY_MS}
        return view

    def button(self, id_: str) -> None:
        self.message = ""
        if id_ == "next":
            self._start(playout.following(db.db(), self.att.pos if self.att is not None else None))
        elif id_ == "again" and self.att is not None:
            self._start(self.att.pos)
        elif id_ == "giveup" and self.att is not None:
            self.att.give_up()

    def row(self, key: str) -> None:
        self._start(next((p for p in playout.positions(db.db()) if str(p.game["id"]) == key), None))

    def move(self, uci: str) -> None:
        if self.att is not None:
            self.att.move(uci)

    def go_on(self) -> None:
        if self.att is not None:
            self.att.opponent()

    def back(self) -> bool:
        if self.att is None:
            return False
        self.att = None
        return True

    def open_game(self) -> dict | None:
        """The game behind the attempt, for See the game."""
        return {"id": self.att.pos.game["id"], "ply": self.att.pos.ply} if self.att is not None else None


# ------------------------------------------------------------------ What's hanging?

class _Hanging(_Base):
    title = "What's hanging?"
    area = "Puzzles"

    def __init__(self) -> None:
        super().__init__()
        self.rng = random.Random()
        self.pos: hanging.Position | None = None
        self.board = chess.Board()
        self.tapped: set[chess.Square] = set()
        self.result: hanging.Result | None = None
        self.shown_at = 0.0
        self.seconds = 0.0
        self._next()

    def _next(self) -> None:
        self.pos = hanging.pick(db.db(), self.rng, db.today(), self.pos.game["hash"] if self.pos is not None else "")
        self.board = chess.Board(self.pos.fen) if self.pos is not None else chess.Board()
        self.tapped, self.result, self.shown_at = set(), None, time.monotonic()

    def _fill(self) -> dict[int, str]:
        r = self.result
        if r is None:
            return dict.fromkeys(self.tapped, board_svg.SELECTED_FILL)
        return {**dict.fromkeys(r.found, FOUND_FILL), **dict.fromkeys(r.missed, MISSED_FILL),
                **dict.fromkeys(r.wrong, WRONG_FILL)}

    def _said(self, square: chess.Square) -> str:
        text = explain.name(self.board, square, self.board.turn)
        return text[0].upper() + text[1:]

    def _answer(self) -> tuple[str, phone.Spans, list[dict]]:
        r = self.result
        assert r is not None
        rows = [_row("", self._said(s), r.reasons[s], "good") for s in r.found]
        rows += [_row("", self._said(s), f"missed: {r.reasons[s]}", "critical") for s in r.missed]
        rows += [_row("", self._said(s), "doesn't hang: taking it wins nothing", "warning") for s in r.wrong]
        n = len(r.reasons)
        if r.right:
            what = "Nothing hangs here, and you saw it" if not n else \
                "The one piece that hangs, found" if n == 1 else f"All {n} found"
            return "Right", phone.spans(("good b", what), f" in {self.seconds:.0f} s."), rows
        return "Not quite", phone.spans(f"You found {len(r.found)} of {n}." if n else "Nothing hangs here."), rows

    def view(self) -> dict:
        if self.pos is None:
            return self._view(text=phone.spans("The positions come from your own analysed games. " + NO_GAMES))
        last = chess.Move.from_uci(self.pos.last) if self.pos.last else None
        parts: dict = {"board": phone.board_view(self.board, self.board.turn, last, fill=self._fill()),
                       "tap": self.result is None,
                       "top": f"{self.right} of {self.answered} right" if self.answered else ""}
        if self.result is None:
            label = "Check" if self.tapped else "Nothing hangs"
            return self._view(
                **parts, heading="Tap every piece that can simply be taken",
                text=phone.spans(f"Yours and theirs, pawns too. There may be none. You are {explain.side(self.board.turn)}, "
                                 "to move."),
                buttons=[_button("check", label, primary=True), _button("done", "Done")])
        heading, text, rows = self._answer()
        return self._view(**parts, heading=heading, text=text, rows=rows,
                          buttons=[_button("next", "Next position", primary=True), _button("game", "See the game"),
                                   _button("done", "Done")])

    def square(self, name: str) -> None:
        square = chess.parse_square(name)
        kind = self.board.piece_type_at(square)
        if self.pos is None or self.result is not None or kind in (None, chess.KING):
            return
        self.tapped ^= {square}

    def button(self, id_: str) -> None:
        if id_ == "next":
            self._next()
        elif id_ == "check" and self.pos is not None and self.result is None:
            r = self.result = hanging.check(self.board, self.tapped)
            self.seconds = round(time.monotonic() - self.shown_at, 1)
            self.answered += 1
            self.right += int(r.right)
            own.record(db.db(), own.HANGING, self.pos.game["hash"], self.pos.ply, r.right, len(r.found), len(r.reasons),
                       self.seconds, {"tapped": [chess.square_name(s) for s in sorted(self.tapped)]})

    def back(self) -> bool:
        return False

    def open_game(self) -> dict | None:
        return {"id": self.pos.game["id"], "ply": self.pos.ply} if self.pos is not None else None


# ------------------------------------------------------------------ Where did it go wrong?

class _Spot(_Base):
    title = "Where did it go wrong?"
    area = "Analysis"

    def __init__(self, game_id: int = 0) -> None:
        super().__init__()
        self.game: sqlite3.Row | None = None
        self.direct = game_id > 0  # opened from the game's own screen or Today: back goes there
        self.boards: list[chess.Board] = []
        self.moves: list[chess.Move] = []
        self.flags: set[int] = set()
        self.at = 0
        self.found: list[spot.Found] | None = None
        self.focus: spot.Found | None = None
        self.opened = 0.0
        if self.direct:
            self._open(game_id)

    def _open(self, game_id: int) -> None:
        con = db.db()
        g = con.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
        game = chess.pgn.read_game(io.StringIO(g["pgn"])) if g is not None else None
        if g is None or game is None or not g["analyzed"] or not g["user_color"]:
            raise ValueError("That game isn't analysed.")
        board = game.board()
        self.boards, self.moves = [board.copy(stack=False)], list(game.mainline_moves())
        for m in self.moves:
            board.push(m)
            self.boards.append(board.copy(stack=False))
        self.game, self.found, self.focus = g, None, None
        kept = spot.attempt(con, g["hash"])
        going = kept is not None and kept["success"] is None
        self.flags = spot.flags(kept) if going else set()
        self.at = min(len(self.moves), kept["ply"]) if kept is not None and going else 0
        self.opened = time.monotonic()

    def _mine(self, index: int) -> bool:
        return self.game is not None and index >= 0 and \
            self.boards[index].turn == (chess.WHITE if self.game["user_color"] == "white" else chess.BLACK)

    def _label(self, index: int) -> str:
        return explain.label(self.boards[index], self.moves[index])

    def _list(self) -> dict:
        con = db.db()
        rows = []
        for g in spot.games(con):
            kept = spot.attempt(con, g["hash"])
            if kept is None:
                state = "not done yet"
            elif kept["success"] is None:
                state = "started"
            else:
                state = f"you caught {kept['score']} of {kept['total']}" if kept["total"] else "no mistakes in it"
            rows.append(_row(str(g["id"]), _name(g), f"{RESULT_TEXT.get(g['user_result'], '')} · {state}".strip(" ·"),
                             "good" if kept is not None and kept["success"] else ""))
        if not rows:
            return self._view(text=phone.spans(NO_GAMES))
        return self._view(rows=rows, text=phone.spans(
            "Step through a game of yours without the engine and flag the moves you think were mistakes. Then compare with "
            "Stockfish. Best before you've looked at the analysis."))

    def view(self) -> dict:
        if self.game is None:
            return self._list()
        back = "Back" if self.direct else "Back to the list"
        me = chess.WHITE if self.game["user_color"] == "white" else chess.BLACK
        if self.found is not None:
            return self._compared(back, me)
        last = self.at - 1
        mine = self._mine(last)
        flagged = last in self.flags
        label = "Start position" if last < 0 else self._label(last)
        flag = "Take the flag off" if flagged else f"Flag {label} as a mistake" if mine else "Flag one of your own moves"
        return self._view(
            back=back, top=_name(self.game),
            board=phone.board_view(self.boards[self.at], me, self.moves[last] if last >= 0 else None),
            nav={"label": label + (" · flagged" if flagged else ""), "back": self.at > 0, "forward": self.at < len(self.moves)},
            text=phone.spans(f"You are {explain.side(me)}. Step through and flag your own moves that you think were mistakes. "
                             "The engine stays hidden until you compare."),
            rows=[_row(str(p), self._label(p), "flagged", "warning") for p in sorted(self.flags)],
            buttons=[_button("flag", flag, primary=mine and not flagged, enabled=mine),
                     _button("compare", "Compare with Stockfish")])

    def _compared(self, back: str, me: chess.Color) -> dict:
        found = self.found or []
        caught, errors = sum(f.what == spot.CAUGHT for f in found), sum(f.what in (spot.CAUGHT, spot.MISSED) for f in found)
        if not errors:
            text = phone.spans(("good b", "No mistakes to catch."), " Stockfish found no mistake or blunder of yours here.")
        else:
            text = phone.spans(("good b" if caught else "b", f"You caught {caught} of {errors}."),
                               " Tap one to see why." if caught == errors else " Tap one to see why, and what to play instead.")
        words = {spot.CAUGHT: ("you caught it", "good"), spot.MISSED: ("you didn't flag it", "critical"),
                 spot.SMALL: ("flagged: only an inaccuracy", "warning"), spot.FINE: ("flagged, but it's fine", "")}
        rows = []
        for f in found:
            word, style = words[f.what]
            kind = f.row["user_category"] or f.row["category"] or "" if f.what in (spot.CAUGHT, spot.MISSED) else ""
            rows.append(_row(str(f.row["ply"]), self._label(f.row["ply"]) + training.JUDGEMENT_MARK.get(f.row["judgement"], ""),
                             " · ".join(x for x in (word, kind) if x), style))
        parts: dict = {"back": back, "top": _name(self.game) if self.game is not None else "", "rows": rows, "text": text}
        at, arrows = self.at, []
        if self.focus is not None:
            r = self.focus.row
            at = r["ply"]
            best = chess.Move.from_uci(r["best_uci"]) if r["best_uci"] else None
            arrows = board_svg.move_arrows(self.moves[at], best, board_svg.PLAYED_ARROW)
            parts["heading"] = self._label(at) + training.JUDGEMENT_MARK.get(r["judgement"], "")
            parts["text"] = self._why(self.focus)
        parts["board"] = phone.board_view(self.boards[at], me, self.moves[at - 1] if at > 0 else None, arrows)
        return self._view(**parts, buttons=[_button("game", "Open the game", primary=True)])

    def _why(self, f: spot.Found) -> phone.Spans:
        if f.what == spot.FINE:
            return phone.spans(f"Stockfish is fine with this one: it cost {f.row['win_drop'] or 0:.0f}% winning chances.")
        reason = reasons.mistake(db.db(), f.row)
        if reason is None:
            return phone.spans(f"Better was {f.row['best_san']}." if f.row["best_san"] else "")
        better = phone.spans("\n", ("good b", f"Better: {reason.better}. "), reason.point) if reason.better else []
        return phone.spans(reason.why) + better

    def button(self, id_: str) -> None:
        if self.game is None:
            return
        con = db.db()
        if id_ in ("nav_back", "nav_forward") and self.found is None:
            self.at = max(0, min(len(self.moves), self.at + (1 if id_ == "nav_forward" else -1)))
            if self.flags:
                spot.keep(con, self.game["hash"], self.flags, self.at)
        elif id_ == "flag" and self.found is None and self._mine(self.at - 1):
            self.flags ^= {self.at - 1}
            spot.keep(con, self.game["hash"], self.flags, self.at)
        elif id_ == "compare" and self.found is None:
            self.found = [f for f in spot.compare(con, self.game, self.flags) if f.row["ply"] < len(self.moves)]
            spot.finish(con, self.game, self.flags, self.found, round(time.monotonic() - self.opened, 1))
            self.answered += 1

    def row(self, key: str) -> None:
        if self.game is None:
            self._open(int(key))
        elif self.found is None:
            self.at = int(key) + 1
        else:
            self.focus = next((f for f in self.found if str(f.row["ply"]) == key), None)

    def _note(self) -> str:
        return f"{self.answered} game{_s(self.answered)}"

    def back(self) -> bool:
        if self.game is None or self.direct:
            return False
        self.game = None
        return True

    def open_game(self) -> dict | None:
        if self.game is None:
            return None
        return {"id": self.game["id"], "ply": self.focus.row["ply"] if self.focus is not None else -1}


# ------------------------------------------------------------------ what the phone calls

_open: _Playout | _Hanging | _Spot | None = None


def _current() -> _Playout | _Hanging | _Spot:
    if _open is None:
        raise RuntimeError("This exercise isn't open any more.")
    return _open


@phone.answer
def own_open(kind: str, game_id: int = 0) -> dict:
    """Open an exercise: 'playout', 'hanging' or 'spot'. game_id: that game's position or moves at once, else
    the list."""
    global _open
    if kind == own.PLAYOUT:
        _open = _Playout(game_id)
    elif kind == own.HANGING:
        _open = _Hanging()
    elif kind == own.SPOT:
        _open = _Spot(game_id)
    else:
        raise ValueError("There's no such exercise.")
    return _open.view()


@phone.answer
def own_button(id_: str) -> dict:
    """A button. 'done' leaves; 'game' leaves for the game (its id and ply)."""
    ex = _current()
    if id_ == "done":
        return _leave()
    if id_ == "game":
        return {**_leave(), "game": ex.open_game()}
    ex.button(id_)
    return ex.view()


@phone.answer
def own_row(key: str) -> dict:
    ex = _current()
    ex.row(key)
    return ex.view()


@phone.answer
def own_move(uci: str) -> dict:
    ex = _current()
    ex.move(uci)
    return ex.view()


@phone.answer
def own_square(name: str) -> dict:
    ex = _current()
    ex.square(name)
    return ex.view()


@phone.answer
def own_continue() -> dict:
    ex = _current()
    ex.go_on()
    return ex.view()


@phone.answer
def own_back() -> dict:
    """Android's back: from a position to its list, else off the screen."""
    ex = _current()
    return ex.view() if ex.back() else _leave()


def _leave() -> dict:
    """Off the screen: the time is logged, and the words for it go to Train."""
    global _open
    ex, _open = _open, None
    return {"closed": True, "message": ex.leave() if ex is not None else ""}


def train_rows(con: sqlite3.Connection) -> list[dict]:
    """Train's rows for the three."""
    left = playout.counts(con)
    answered, right = hanging.score(con)
    games = spot.games(con)
    done = sum(1 for g in games if (a := spot.attempt(con, g["hash"])) is not None and a["success"] is not None)
    return [
        {"kind": own.PLAYOUT, "title": _Playout.title,
         "line": (f"{left.open} winning position{_s(left.open)} that got away, to win against Stockfish" if left.open else
                  "Every winning position that got away is won now" if left.total else
                  "Winning positions that got away, against Stockfish. None yet.")},
        {"kind": own.HANGING, "title": _Hanging.title,
         "line": f"{right} of {answered} positions right so far" if answered else
                 "Spot the loose pieces in positions from your games"},
        {"kind": own.SPOT, "title": _Spot.title,
         "line": f"Find your own mistakes first · {done} of {len(games)} game{_s(len(games))} done"},
    ]
