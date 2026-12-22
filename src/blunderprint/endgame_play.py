"""One endgame attempt, played the way the desktop's Endgames tab plays it (ui/endgames_tab.py), without Qt.

The phone calls these methods one after another on its own thread, so each call returns once its lookups are done: the
tablebase (endgames.probe) judges your move, and when the tablebase has no answer Stockfish plays the other side. A
move of yours is judged at once; the opponent's reply waits for opponent(), so the phone can show your move first.
Every word comes from endgames.py, so the desktop and the phone say the same thing.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Protocol

import chess
import chess.engine

from . import board_svg, db, endgames
from .phone import Spans

ENGINE_TIME = 0.4  # s for Stockfish's move when the tablebase has none


class Player(Protocol):
    """What the attempt needs from Stockfish: its move in a position (phone.engine() and chess's engines have it)."""

    def play(self, board: chess.Board, limit: chess.engine.Limit) -> chess.engine.PlayResult: ...


Engine = Callable[[], Player]


def _probe(board: chess.Board) -> endgames.Probe | None:
    """The tablebase's view of a position, or None when it can't be reached (the desktop ignores that error here)."""
    try:
        return endgames.probe(board)
    except Exception:
        return None


def _best_or_none(board: chess.Board) -> chess.Move | None:
    try:
        return endgames.probe(board).best
    except Exception:
        return None


def first_position(con: sqlite3.Connection, topic: str) -> endgames.Position:
    """The first position to play in a topic: a random one, or the first not solved cleanly yet (the desktop's rule)."""
    if endgames.TOPIC[topic].random:
        return endgames.random_position(topic)
    solved = endgames.solved_cleanly(con, topic)
    open_ones = [p for p in endgames.positions(topic) if p.id not in solved]
    return open_ones[0] if open_ones else endgames.positions(topic)[0]


def following_position(con: sqlite3.Connection, pos: endgames.Position) -> endgames.Position:
    """The next position after `pos` (the desktop's Next position): the next topic when this one is mastered."""
    if endgames.mastered(con, pos.topic):
        nxt = endgames.next_topic(con)
        if nxt != pos.topic or not endgames.TOPIC[nxt].random:
            return first_position(con, nxt)
    if endgames.TOPIC[pos.topic].random:
        return endgames.random_position(pos.topic)
    ids = [p.id for p in endgames.positions(pos.topic)]
    solved = endgames.solved_cleanly(con, pos.topic)
    i = ids.index(pos.id)
    order = ids[i + 1:] + ids[:i + 1]
    nxt_id = next((pid for pid in order if pid not in solved), order[0])
    return endgames.POSITION[nxt_id]


class Attempt:
    """One attempt at a position. state: 'player' (your move), 'thinking' (the opponent's reply to come), 'slip' (your
    move gave the result away), 'over' (the attempt is finished). on_finish(success) is called once per attempt."""

    def __init__(self, engine: Engine, on_finish: Callable[[bool], None] | None = None) -> None:
        self._engine = engine
        self._on_finish = on_finish
        self.pos: endgames.Position | None = None
        self.board = chess.Board()
        self.state = "idle"
        self.player_moves = 0
        self.clean = True
        self.slips = 0
        self.best: int | None = None  # fewest moves to mate from the start, when known
        self.offline = False
        self.arrows: list[board_svg.Arrow] = []
        self.setup: Spans = []
        self.feedback: Spans = []
        self._slip_spans: Spans = []
        self._slip_final = False  # the slip ended the game (stalemate...): no playing on
        self._pending: endgames.Probe | None = None  # the tablebase's view of the position the opponent moves from
        self._before: tuple[str, endgames.Probe] | None = None  # (fen, probe) of the position you move from
        self._note: str | None = None  # 'Faster: ...' for the move just played
        self._better: list[endgames.MoveInfo] = []  # the moves that would have kept the result, after a slip

    # ------------------------------------------------------------------ what the screen shows
    @property
    def lastmove(self) -> chess.Move | None:
        return self.board.peek() if self.board.move_stack else None

    @property
    def prompt(self) -> Spans:
        return endgames.prompt_text(self._pos())

    @property
    def lesson(self) -> Spans:
        return endgames.lesson_spans(self._pos())

    @property
    def buttons(self) -> dict[str, bool | str]:
        s = self.state
        return {
            "takeback": s == "slip" or (s == "player" and self.player_moves > 0),
            "takeback_primary": s == "slip",
            "playon": s == "slip" and not self._slip_final,
            "hint": s == "player",
            "giveup": s in ("player", "thinking", "slip"),
            "again": endgames.again_label(self._pos()) if s == "over" else "",
            "next": s == "over",
        }

    # ------------------------------------------------------------------ the attempt
    def start(self, pos: endgames.Position) -> None:
        """Set the position up. When the opponent moves first, the state is 'thinking' until opponent() is called."""
        self.pos = pos
        self.board = chess.Board(pos.fen)
        self.player_moves = 0
        self.clean = True
        self.slips = 0
        self.best = None
        self.offline = False
        self.arrows = []
        self.feedback = []
        self._slip_spans = []
        self._slip_final = False
        self._pending = None
        self._before = None
        self._note = None
        self._better = []
        self.setup = endgames.setup_text(self.board)
        if self.board.turn == pos.player:
            self._enter_player()
        else:
            self.state = "thinking"

    def again(self) -> None:
        """Another go: the same position, or a new random one for the random topics."""
        pos = self._pos()
        self.start(endgames.random_position(pos.topic) if endgames.TOPIC[pos.topic].random else pos)

    def next_position(self) -> None:
        self.start(following_position(db.db(), self._pos()))

    def move(self, uci: str) -> bool:
        """Your move, judged at once. Returns False when it isn't a legal move now. The opponent's reply is not played
        here: the state is 'thinking' after a move that kept the result, and opponent() plays it."""
        pos = self._pos()
        if self.state != "player":
            return False
        try:
            played = chess.Move.from_uci(uci)
        except ValueError:
            return False
        if played not in self.board.legal_moves:
            return False
        before = self.board.copy()
        pre = self._before[1] if self._before is not None and self._before[0] == before.fen() else None
        self._before = None
        self.board.push(played)
        self.player_moves += 1
        self.arrows = []
        end = endgames.outcome(self.board, pos, self.player_moves, self._promoted())
        if end is not None and end[0] == "fail":  # a draw by the rules: take it back rather than lose the attempt
            self._slip_made(before, played, pre, why=end[1], final=True)
        elif end is not None:
            self._finish(*end)
        else:
            info = pre.info(played) if pre is not None else None
            if info is not None and endgames.worse(info.result, pos.goal):
                self._slip_made(before, played, pre, res=info.result)
            else:
                self._note = endgames.slow_note(pre, played) if pre is not None and pos.until == "mate" else None
                self.state = "thinking"
                self._after_player(_probe(self.board.copy()))
        return True

    def opponent(self) -> None:
        """The opponent's reply: the tablebase's best move, else Stockfish's. The phone calls this after its pause."""
        if self.state != "thinking" or self.pos is None:
            return
        p, self._pending = self._pending, None
        if p is not None and p.best is not None:
            self._reply(p.best)
            return
        board = self.board.copy()
        move = _best_or_none(board)
        if move is None:
            try:
                move = self._engine_move(board)
            except Exception as exc:  # shown to the player: no opponent, the attempt stops here
                self.feedback = endgames.no_opponent_spans(exc)
                self.state = "over"
                return
            self._went_offline()
        self._reply(move)

    def take_back(self) -> None:
        """Take back your last move (after a slip, or any move of yours). Taking back makes the attempt not clean."""
        pos = self._pos()
        if self.state == "slip":
            self.board.pop()
            self.player_moves -= 1
            self.arrows = [board_svg.Arrow(m.move.from_square, m.move.to_square, board_svg.BEST_ARROW)
                           for m in self._better[:3]]
            self.feedback = endgames.takeback_slip_spans(self._better, pos.goal)
        elif self.state == "player" and self.player_moves > 0:
            self.board.pop()
            if self.board.turn != pos.player:
                self.board.pop()
            self.player_moves -= 1
            self.clean = False
            self.arrows = []
            self.feedback = endgames.takeback_played_spans()
        else:
            return
        self._pending = None
        self._before = None
        self._enter_player()

    def play_on(self) -> None:
        """After a slip: keep playing from there. The attempt can still succeed, but not cleanly."""
        if self.state != "slip":
            return
        self.feedback = endgames.playon_spans()
        self.state = "thinking"

    def hint(self) -> None:
        """The best move, drawn in green. The attempt doesn't count as clean after a hint."""
        if self.state != "player":
            return
        self.clean = False
        board = self.board.copy()
        move = _best_or_none(board)
        if move is None:
            try:
                move = self._engine_move(board)
            except Exception as exc:
                self.feedback = endgames.no_hint_spans(exc)
                return
        self.arrows = [board_svg.Arrow(move.from_square, move.to_square, board_svg.BEST_ARROW)]
        self.feedback = endgames.hint_spans(board.san(move))

    def give_up(self) -> None:
        if self.state in ("player", "thinking", "slip") and self.pos is not None:
            self._finish("fail", endgames.GIVEN_UP)

    # ------------------------------------------------------------------ internals
    def _pos(self) -> endgames.Position:
        if self.pos is None:
            raise RuntimeError("No position to play yet.")
        return self.pos

    def _enter_player(self) -> None:
        """Your turn. The tablebase's view of every move from here is fetched now, so your move can be judged at once."""
        self.state = "player"
        board = self.board.copy()
        p = _probe(board)
        if p is None:
            self._before = None
            return
        self._before = (board.fen(), p)
        pos = self._pos()
        if self.player_moves == 0 and self.best is None and p.dtm and pos.until == "mate" and pos.goal == "win":
            self.best = (p.dtm + 1) // 2
            if not self.feedback:
                self.feedback = endgames.best_play_spans(self.best)

    def _after_player(self, p: endgames.Probe | None) -> None:
        """The tablebase's view after your move: still winning or drawing, or a slip found only now."""
        pos = self._pos()
        if p is None or p.result is None:
            self._went_offline()
            self._pending = None
            return
        self.offline = False
        res = endgames.result_for(pos.player, self.board, p)
        if endgames.worse(res, pos.goal):  # only when your turn's lookup hadn't come back yet
            before = self.board.copy()
            played = before.pop()
            self._slip_made(before, played, None, res=res, after=p)
            return
        text = endgames.still_spans(res, p, pos, self.player_moves)
        if self._note:
            text = text + [["", "\n"], ["accent", self._note]]
        self.feedback = text
        self._pending = p

    def _slip_made(self, before: chess.Board, played: chess.Move, pre: endgames.Probe | None,
                   res: str | None = None, why: str | None = None, final: bool = False,
                   after: endgames.Probe | None = None) -> None:
        """Your move gave the result away: stop, say why, and name the moves that would have kept it."""
        self.clean = False
        self.slips += 1
        self._pending = after
        self._slip_final = final
        self._better = []
        pos = self._pos()
        reason = why or endgames.slip_reason(before, played, pos.player)
        self._slip_spans = endgames.slip_spans(before.san(played), pos.goal, reason, None if why else res)
        self.state = "slip"
        if pre is None:
            try:
                pre = endgames.probe(before)
            except Exception:
                self.feedback = self._slip_spans + endgames.no_lookup_spans()
                return
        self._show_better(pre)

    def _show_better(self, pre: endgames.Probe | None) -> None:
        self._better = pre.keeping(self._pos().goal) if pre is not None else []
        self.feedback = self._slip_spans + endgames.better_spans(self._better)

    def _went_offline(self) -> None:
        if not self.offline:
            self.offline = True
            self.feedback = endgames.offline_spans()

    def _engine_move(self, board: chess.Board) -> chess.Move:
        move = self._engine().play(board, chess.engine.Limit(time=ENGINE_TIME)).move
        if move is None:
            raise RuntimeError("Stockfish has no move here.")
        return move

    def _reply(self, move: chess.Move) -> None:
        if self.state != "thinking" or move not in self.board.legal_moves:
            return
        self.board.push(move)
        self.arrows = []
        end = endgames.outcome(self.board, self._pos(), self.player_moves, self._promoted())
        if end is not None:
            self._finish(*end)
            return
        self._enter_player()

    def _promoted(self) -> bool:
        pos = self._pos()
        first_is_player = chess.Board(pos.fen).turn == pos.player
        return any(m.promotion for i, m in enumerate(self.board.move_stack) if first_is_player == (i % 2 == 0))

    def _finish(self, result: str, why: str) -> None:
        """The end of the attempt: recorded in the database, and counted for the session."""
        pos = self._pos()
        success = result == "success"
        self.state = "over"
        clean = success and self.clean
        con = db.db()
        endgames.record(con, pos, pos.fen, success, clean, self.player_moves, self.best, why)
        streak = endgames.streak(con, pos.topic) if endgames.TOPIC[pos.topic].random else None
        ticked = endgames.tick_milestone(con, pos.topic)
        self.feedback = endgames.finish_spans(pos, success, clean, why, self.player_moves, self.best, self.slips,
                                              streak, ticked, endgames.mastered(con, pos.topic))
        if self._on_finish is not None:
            self._on_finish(success)
