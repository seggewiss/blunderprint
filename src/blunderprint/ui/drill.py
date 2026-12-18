"""Drill: your own mistakes and the Lichess puzzles you missed, on an adaptive review schedule (srs.py).

One try, no hints. Before your move the panel says only whose turn it is and the last move. Then the card locks with
one of three outcomes: solved (Good), sound but not the best (Hard: it gives nothing away, but lets the chance go) or
a mistake (Again); a missed puzzle, or Skip, is Again. The locked card shows the move it wanted with a green arrow,
why it works and its line to play through (← →), what your move costs, and the card's category. Next card and Export
PGN (to look at the position in Fritz or another chess program) follow.
"""
from __future__ import annotations

import datetime as dt
import html
import time
from collections.abc import Callable

import chess
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import analysis, db, explain, export, human, plan, puzzles, scope, srs
from . import theme
from .board import INFO_ARROW, PLAYED_ARROW, SOUND_ARROW, BoardWidget
from .charts import card
from .export_dialog import export_position
from .puzzle_player import PuzzlePlayer
from .solution import move_arrows
from .turn_line import SIDE_WIDTH, ResultBox, TurnLine, judgement_html, last_move_text, outcome_color

PUZZLE_FILTER = "Missed Lichess puzzles"
EXPORT_TIP = ("Copy or save the position as PGN, with your move and the solution, for Fritz or another chess program "
              "(Ctrl C copies it)")
TRY_ARROW = {analysis.SOLVED: INFO_ARROW, analysis.SOUND: SOUND_ARROW}  # else red


def _days(n: int) -> str:
    return "tomorrow" if n == 1 else f"in {n} days"


def _date(iso: str | None) -> str:
    """'16 Dec 2026'."""
    try:
        d = dt.date.fromisoformat(iso or "")
    except ValueError:
        return iso or ""
    return f"{d.day} {d:%b %Y}"


class DrillTab(QWidget):
    dataChanged = Signal()
    undoable = Signal(str, object)   # toast text ('' for none), a function that takes the action back
    notice = Signal(str, str)        # toast text, and a saved file the toast offers to open ('' for none)
    sessionEnded = Signal(bool)      # a training session ended: True when all its cards were done
    focusRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = None
        self.maia: human.Maia | None = None
        self.level: int | None = None  # the Maia level of the solutions; None: Stockfish's first choice
        self.cards: list[dict] = []
        self.current: dict | None = None
        self.answered = False  # the card is locked: one try made
        self._outcome = "missed"  # analysis.SOLVED / SOUND / MISTAKE_OUTCOME, or a puzzle's 'solved' / 'missed'
        self._start: chess.Board | None = None  # the position the card asks about
        self._tried: list[chess.Move] = []      # your move (a puzzle: the line you played), for Export PGN
        self._try_text = ""                     # what your move cost, for Export PGN
        self._sol: tuple[list[chess.Move], str, int] = ([], "", 0)  # the move's line, its reason, where it branches
        self._shown_at = time.monotonic()
        self._held_back = 0  # due cards over today's limit
        self.session = [0, 0]
        self.train: dict | None = None  # a training session: title, limit, done, solved, started

        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(24)
        self.board = BoardWidget(interactive=True, follow_eboard=True)
        self.board.moveMade.connect(self._attempt)
        root.addWidget(self.board, 1)
        self.player = PuzzlePlayer(self.board, self)
        self.player.feedback.connect(self._say)
        self.player.turn.connect(self._puzzle_turn)
        self.player.finished.connect(self._puzzle_finished)

        side_box = QWidget()
        side_box.setFixedWidth(SIDE_WIDTH)
        side = QVBoxLayout(side_box)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(12)
        self.session_bar = QFrame()
        self.session_bar.setObjectName("accentCard")
        sb = QHBoxLayout(self.session_bar)
        sb.setContentsMargins(14, 8, 8, 8)
        self.session_label = QLabel()
        self.session_label.setStyleSheet("font-weight: 600;")
        self.session_label.setWordWrap(True)
        self.focus_btn = QPushButton()
        self.focus_btn.setObjectName("flat")
        self.focus_btn.clicked.connect(self.focusRequested.emit)
        self.set_focus(False)
        leave = QPushButton("Leave (Esc)")
        leave.setObjectName("ghost")
        leave.clicked.connect(self.leave_session)
        sb.addWidget(self.session_label, 1)
        sb.addWidget(self.focus_btn)
        sb.addWidget(leave)
        self.session_bar.hide()
        side.addWidget(self.session_bar)

        c, lay = card()  # compact: the title and the count on one line, the filters on the next
        lay.setContentsMargins(16, 12, 16, 12)
        head = QHBoxLayout()
        head.setSpacing(10)
        title = QLabel("Drill")
        title.setObjectName("h2")
        self.counter = QLabel()
        self.counter.setObjectName("muted")
        self.counter.setWordWrap(True)
        head.addWidget(title, 0, Qt.AlignmentFlag.AlignBaseline)
        head.addWidget(self.counter, 1, Qt.AlignmentFlag.AlignBaseline)
        lay.addLayout(head)
        self.category = QComboBox()
        self.category.addItem("All cards")
        self.category.addItems(plan.CATEGORIES)
        self.category.addItem(PUZZLE_FILTER)
        # as wide as 'All cards', not as the longest category: the checkbox fits beside it
        self.category.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.category.setMinimumContentsLength(10)
        self.category.currentIndexChanged.connect(lambda _i: self.refresh(advance=True))
        self.all_cards = QCheckBox("Include cards that aren't due")
        self.all_cards.toggled.connect(lambda _on: self.refresh(advance=True))
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.category)
        row.addWidget(self.all_cards, 1)
        lay.addLayout(row)
        self.filter_card = c
        side.addWidget(c)

        c2, lay2 = card()
        lay2.setContentsMargins(14, 16, 14, 12)
        lay2.setSpacing(12)
        self.prompt = QLabel()  # only when there's no card: 'No cards due. Well done.'
        self.prompt.setObjectName("h2")
        self.prompt.setWordWrap(True)
        self.context = QLabel()
        self.context.setObjectName("muted")
        self.context.setWordWrap(True)
        self.turn = TurnLine()
        self.result = ResultBox(self.board)
        self.result.hide()
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setStyleSheet(f"color: {theme.TEXT_2};")
        self.feedback.hide()
        for w in (self.prompt, self.context, self.turn, self.result, self.feedback):
            lay2.addWidget(w)
        lay2.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.btn_next = QPushButton("Skip")
        self.btn_next.clicked.connect(self._next)
        self.btn_export = QPushButton("Export PGN…")
        self.btn_export.setToolTip(EXPORT_TIP)
        self.btn_export.setStyleSheet("padding: 6px 12px;")
        self.btn_export.clicked.connect(self.export_pgn)
        self.skip_note = QLabel("One move. A wrong one ends the card, and so does Skip.")
        self.skip_note.setObjectName("muted")
        self.skip_note.setWordWrap(True)
        self.btn_wrong = QPushButton("Wrong card? ▾")
        self.btn_wrong.setObjectName("flat")
        self.btn_wrong.setStyleSheet("padding: 2px 2px;")
        self.btn_wrong.setToolTip("Not a human move, the wrong category, or suspend the card")
        self.btn_wrong.clicked.connect(self._wrong_menu)
        buttons.addWidget(self.btn_next)
        buttons.addWidget(self.btn_export)
        buttons.addWidget(self.skip_note, 1)
        buttons.addWidget(self.btn_wrong, 0, Qt.AlignmentFlag.AlignVCenter)
        lay2.addLayout(buttons)
        side.addWidget(c2, 1)

        legend = QHBoxLayout()
        keys = QLabel("Space next · ← → line · F flip · ? keys")
        keys.setObjectName("muted")
        how_btn = QPushButton("How the drill works")
        how_btn.setObjectName("flat")
        legend.addWidget(keys, 1)
        legend.addWidget(how_btn)
        side.addLayout(legend)
        self.how = QLabel()
        self.how.setWordWrap(True)
        self.how.setObjectName("muted")
        self.how.hide()
        how_btn.clicked.connect(lambda: self.how.setVisible(not self.how.isVisible()))
        side.addWidget(self.how)
        root.addWidget(side_box)

        # Keys work while the drill is on screen; Enter, Space and Ctrl C only once a card is locked (never skip one)
        self._next_keys = []
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            sc = QShortcut(QKeySequence(key), self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(self._next)
            sc.setEnabled(False)
            self._next_keys.append(sc)
        space = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        space.activated.connect(self._next)
        space.setEnabled(False)
        self._next_keys.append(space)
        QShortcut(QKeySequence(Qt.Key.Key_F), self).activated.connect(self.board.flip)
        self._line_keys = []  # ← →: the move's line, once the card is locked
        for key, delta in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, 1)):
            sc = QShortcut(QKeySequence(key), self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(lambda d=delta: self.result.solution.step(d))
            sc.setEnabled(False)
            self._line_keys.append(sc)
        self._copy_key = QShortcut(QKeySequence(QKeySequence.StandardKey.Copy), self)
        self._copy_key.activated.connect(self.copy_pgn)
        self._copy_key.setEnabled(False)
        self._esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc.activated.connect(self.leave_session)
        self._esc.setEnabled(False)

    # ------------------------------------------------------------------ sessions
    def start_session(self, limit: int, title: str) -> None:
        """A training session: `limit` cards, then sessionEnded(True)."""
        self.train = {"title": title, "limit": limit, "done": 0, "solved": 0, "started": time.monotonic()}
        self.category.setCurrentIndex(0)
        self.all_cards.setChecked(False)
        self._esc.setEnabled(True)
        self.session_bar.show()
        self.filter_card.hide()
        self.answered = True  # start at the first due card
        self.current = None
        self.refresh(advance=True)
        self._session_text()

    def _session_text(self) -> None:
        t = self.train
        if t is None:
            return
        n = min(t["limit"], t["done"] + (0 if self.answered else 1))
        left = max(0, round((t["limit"] - t["done"]) * 0.75))
        self.session_label.setText(f"{t['title']} · card {max(1, n)} of {t['limit']}"
                                   + (f" · about {left} min left" if left else ""))

    def _end_session(self, finished: bool) -> None:
        t, self.train = self.train, None
        self._esc.setEnabled(False)
        self.session_bar.hide()
        self.filter_card.show()
        if t is not None and t["done"]:
            srs.log_session(db.db(), t["done"], t["solved"], (time.monotonic() - t["started"]) / 60, t["title"])
            self.dataChanged.emit()
        self.sessionEnded.emit(finished)

    def leave_session(self) -> None:
        if self.train is not None:
            self._end_session(False)

    def set_focus(self, on: bool) -> None:
        """The session bar's button follows focus mode: it turns it on, or brings the menu back."""
        self.focus_btn.setText("Show the menu" if on else "Focus mode")
        self.focus_btn.setToolTip(("Bring back the menu" if on else "Hide the menu") + " (Ctrl .)")

    def filter_category(self, category: str) -> None:
        i = self.category.findText(category)
        if i >= 0:
            self.answered = True
            self.category.setCurrentIndex(i)
            self.refresh(advance=True)

    # ------------------------------------------------------------------ cards
    def refresh(self, advance: bool = False) -> None:
        """Reload the cards. A locked card stays on screen until Next card (or a filter change, advance=True): the
        app refreshes this tab by itself after every answer, and that must not skip past the result."""
        con = db.db()
        self.level = human.level_for(con)
        if self.level is not None:
            human.forget_other_levels(con, self.level)
        self._how_text()
        filt = self.category.currentText() if self.category.currentIndex() > 0 else None
        cards: list[dict] = []
        if filt != PUZZLE_FILTER:
            cond, params = scope.where(con)  # cards of games that don't count are paused
            q = f"""SELECT d.*, m.fen_before, m.san, m.uci, m.best_uci, m.best_san, m.best_line, m.reply_line,
                          m.eval_before, m.eval_after, m.judgement, COALESCE(m.user_category, m.category) AS cat,
                          m.category AS auto_cat, m.user_category, m.color, p.eval_before AS prev_eval,
                          g.date, g.opponent, g.white, g.black, g.time_class
                   FROM drill d JOIN moves m ON m.game_id = d.game_id AND m.ply = d.ply
                   LEFT JOIN moves p ON p.game_id = d.game_id AND p.ply = d.ply - 1
                   JOIN games g ON g.id = d.game_id
                   WHERE {cond} AND d.suspended IS NULL"""
            if self.level is not None:
                q += f" AND NOT {human.SET_ASIDE}"
            if not self.all_cards.isChecked():
                q += " AND d.due <= ?"
                params.append(db.today())
            if filt:
                q += " AND COALESCE(m.user_category, m.category) = ?"
                params.append(filt)
            q += " ORDER BY d.due, d.interval, g.date DESC"
            for r in con.execute(q, params):
                d = dict(r)
                d["kind"], d["key"] = "game", ("game", r["game_id"], r["ply"])
                cards.append(d)
        if filt in (None, PUZZLE_FILTER):
            for r in puzzles.due_cards(con, self.all_cards.isChecked()):
                d = dict(r)
                d["kind"], d["key"] = "puzzle", ("puzzle", r["puzzle_id"])
                cards.append(d)
        cards.sort(key=lambda c: (c["due"] or "", c["interval"] or 0))  # stable: keeps the games' order
        self._held_back = 0
        left = srs.left_today(con)
        if left is not None and not self.all_cards.isChecked():  # an answered card is no longer due: not counted
            self._held_back = max(0, len(cards) - left)
            cards = cards[:left]
        self.cards = cards
        self._update_counter()
        cur = self.current
        key = cur["key"] if cur is not None else None
        in_list = any(c["key"] == key for c in self.cards)
        if cur is None or (not self.answered and not in_list):
            self._show(self._first_ready(self.cards))
        elif self.answered and advance:  # the next card, not the one just answered unless it's the only one left
            rest = [c for c in self.cards if c["key"] != key]
            self._show(self._first_ready(rest) or self._first_ready(self.cards))

    def _how_text(self) -> None:
        if self.level is not None:
            solution = (f"The move a card wants is the best move a player of about {self.level} would find: Maia, a "
                        "network trained on millions of human games, says which moves those players look at (plus "
                        "every check and capture), and Stockfish says which of them is best. Cards where only an "
                        "engine finds the fix are set aside. ")
        else:
            solution = "The move a card wants is Stockfish's first choice. "
        self.how.setText(
            "Every mistake and blunder from your analysed games becomes a card, and so does every Lichess puzzle you "
            "miss. The card shows only whose turn it is and the last move. " + solution
            + "You get one move, no hints. Solved (Good): the move, or one about as good that loses nothing the move "
              "keeps. Sound, not the best (Hard): your move gives nothing away, but lets the chance go, so the card "
              "comes back until you find it. Mistake (Again): your move loses material, or leaves you clearly worse "
              "than before the chance came. A puzzle has one line: the first wrong move misses it, and Skip counts "
              "as missed. Then the card locks and shows the move with a green arrow, why it works, and its line to "
              f"play through with ← →. A card comes back when your chance of still knowing it drops to "
              f"{round(srs.retention() * 100)} %: mistakes tomorrow, the others later.")

    def _first_ready(self, cards: list[dict]) -> dict | None:
        """The first of these cards that has a solution a human finds (working it out if needed)."""
        for c in cards:
            if self._ready(c):
                return c
        return None

    def _ready(self, c: dict) -> bool:
        """Find the card's human-best move (stored in c['human']). False: only an engine finds the fix, so the card
        is set aside and leaves the list."""
        c["human"] = None
        if c["kind"] != "game" or self.level is None:
            return True
        con = db.db()
        row = human.stored(con, c["game_id"], c["ply"], self.level)
        if row is None:
            QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
            try:
                if self.maia is None or self.maia.level != self.level:
                    if self.maia is not None:
                        self.maia.quit()
                    self.maia = None
                    self.maia = human.Maia(self.level)
                human.prepare(con, self._engine(), self.maia, c["game_id"], c["ply"])
            except Exception as exc:  # no engine or lc0 trouble: the card falls back to Stockfish's first choice
                c["human_error"] = f"Couldn't work out which move a human would find ({exc}), so Stockfish's counts."
                return True
            finally:
                QApplication.restoreOverrideCursor()
            row = human.stored(con, c["game_id"], c["ply"], self.level)
        if row is not None and row["uci"] is None:
            self.cards = [x for x in self.cards if x["key"] != c["key"]]
            self._update_counter()
            return False
        c["human"] = dict(row) if row is not None else None
        return True

    def _update_counter(self) -> None:
        con = db.db()
        hide = f" AND NOT {human.SET_ASIDE}" if self.level is not None else ""
        own = con.execute(f"SELECT COUNT(*) FROM drill d WHERE due <= ? AND suspended IS NULL{hide}",
                          (db.today(),)).fetchone()[0]
        missed = puzzles.due_count(con)
        due = f"{own + missed} due today" + (f" ({own} own mistakes, {missed} missed puzzles)" if missed else "")
        limit = srs.daily_limit(con)
        done = srs.reviewed_on(con)
        today = f" · {done} of today's {limit} done" if limit else f" · {done} done today"
        aside = human.set_aside_count(con) if self.level is not None else 0
        aside_text = f" · {aside} set aside (only an engine finds the fix)" if aside else ""
        self.counter.setText(f"{due}{today}{aside_text}")

    def _set_answered(self, answered: bool) -> None:
        """Before the move the button skips the card; once it's locked, Next card (Space) and Export PGN…"""
        self.answered = answered
        card_on = self.current is not None
        last = self.train is not None and self.train["done"] >= self.train["limit"]
        self.btn_next.setText(("Finish (Space)" if last else "Next card (Space)") if answered else "Skip")
        self.btn_next.setToolTip("" if answered else "A skipped card counts as missed and comes back tomorrow.")
        self.btn_next.setObjectName("primary" if answered else "")
        self.btn_next.setMinimumHeight(44 if answered else 0)
        self.btn_next.style().unpolish(self.btn_next)
        self.btn_next.style().polish(self.btn_next)
        self.btn_export.setVisible(answered and card_on)
        self.btn_export.setMinimumHeight(44 if answered else 0)
        self.skip_note.setVisible(not answered and card_on)
        self.btn_wrong.setVisible(card_on)
        for sc in self._next_keys:
            sc.setEnabled(answered)
        for sc in self._line_keys:
            sc.setEnabled(answered and card_on)
        self._copy_key.setEnabled(answered and card_on)
        if answered:
            self.btn_next.setFocus()
        self._session_text()

    def _say(self, text: str) -> None:
        self.feedback.setText(text)
        self.feedback.setVisible(bool(text))

    @staticmethod
    def _game_pgn(game_id: int) -> str | None:
        row = db.db().execute("SELECT pgn FROM games WHERE id=?", (game_id,)).fetchone()
        return row[0] if row else None

    def _show(self, c) -> None:
        self.player.stop()
        self.current = c
        self._outcome = "missed"
        self._start = None
        self._tried = []
        self._try_text = ""
        self._sol = ([], "", 0)
        self._shown_at = time.monotonic()
        self.board.marks = {}
        self.result.hide()
        self._say("")
        self._set_answered(False)
        if c is None:
            self.turn.hide()
            self.prompt.show()
            self.context.show()
            self.board.interactive = False
            self.board.set_position(chess.Board())
            if self._held_back:
                limit = srs.daily_limit()
                self.prompt.setText(f"That's today's {limit} cards. Well done.")
                self.context.setText(f"The other {self._held_back} come back over the next days, so no day gets more "
                                     "than your limit (Settings › Training).")
            else:
                self.prompt.setText("No cards due. Well done.")
                self.context.setText("Analyse more games or play puzzles to get new cards, or tick "
                                     "'Include cards that aren't due'.")
            self.btn_next.setEnabled(self.train is not None)
            if self.train is not None:
                self.btn_next.setText("Finish (Space)")
                for sc in self._next_keys:
                    sc.setEnabled(True)
            return
        self.prompt.hide()
        self.context.hide()
        self.turn.show()
        self.btn_next.setEnabled(True)
        is_game = c["kind"] == "game"
        if not is_game:
            self.player.load(c)
            if self.player.waiting and self.player.solver is not None:
                self.turn.set_waiting(not self.player.solver.player)
            return
        board = human.card_board(self._game_pgn(c["game_id"]), c["ply"], c["fen_before"])
        self._start = board
        self.board.ask_promotion = False
        self.board.interactive = True
        self.board.set_position(board, board.peek() if board.move_stack else None, [], orientation=board.turn)
        self.turn.set_turn(board.turn, last_move_text(board))
        if c.get("human_error"):
            self._say(c["human_error"])

    def _puzzle_turn(self) -> None:
        """A missed puzzle: your move, after the opponent's first move or answer."""
        c, s = self.current, self.player.solver
        if c is None or c["kind"] != "puzzle" or self.answered or s is None:
            return
        self.turn.set_turn(s.board.turn, last_move_text(s.board))

    def _solution(self, c: dict) -> tuple[str | None, str, str]:
        """The card's solution: (uci, SAN, line), the human-best move when there is one."""
        h = c.get("human")
        if h and h["uci"]:
            return h["uci"], h["san"], h["line"]
        return c["best_uci"], c["best_san"], c["best_line"]

    @staticmethod
    def _before(c: dict, board: chess.Board) -> int | None:
        """The position's score before the move, for the player (from the game's analysis)."""
        return analysis.pov(c["eval_before"], board.turn) if c.get("eval_before") is not None else None

    @staticmethod
    def _prev(c: dict, board: chess.Board) -> int | None:
        """The score before the opponent's last move, for the player: what you had before the chance came."""
        return analysis.pov(c["prev_eval"], board.turn) if c.get("prev_eval") is not None else None

    def _engine(self):
        if self.engine is None:
            path = analysis.find_engine(db.get("engine_path"))
            if not path:
                raise RuntimeError("No chess engine found (see Settings).")
            self.engine = analysis.open_engine(path)
        return self.engine

    # ------------------------------------------------------------------ the one try
    def _attempt(self, move: chess.Move) -> None:
        c = self.current
        if c is None or self.answered:
            return
        if c["kind"] == "puzzle":
            self.player.handle(move)
            return
        board = chess.Board(c["fen_before"])
        target, _sol_san, _sol_line = self._solution(c)
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        try:
            a = analysis.check_attempt(self._engine(), c["fen_before"], move, c["uci"],
                                       target_uci=target if c.get("human") else None,
                                       before_cp=self._before(c, board), prev_cp=self._prev(c, board))
        except Exception as exc:  # not the player's fault: the move doesn't count, and they can make it again
            self._say(f"Couldn't check the move: {exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._tried = [move]
        best = a.best_pv[0] if a.best_pv else None
        if a.outcome == analysis.SOLVED and (best is None or best == move):
            note = "That's the move. Step through its line below." if best is not None else ""
        else:
            note = a.try_text
        self._try_text = a.try_text
        self._lock(c, a.outcome, export.move_label(board, move), note)
        if best is None:  # no line to show: your move stays on the board
            after = board.copy()
            after.push(move)
            self.board.set_position(after, move, [])
            return
        start = self._start if self._start is not None and self._start.fen() == board.fen() else board
        self._sol = (a.best_pv, a.move_text, 0)
        yours = a.played_pv if a.outcome == analysis.MISTAKE_OUTCOME and move != best else None
        self.result.solution.show_line(start, f"The move: {export.move_label(board, best)}", a.move_text, a.best_pv,
                                       move_arrows(move, best, TRY_ARROW.get(a.outcome, PLAYED_ARROW)), yours,
                                       at=1 if move == best else 0)

    def _puzzle_finished(self, clean: bool) -> None:
        c, s = self.current, self.player.solver
        if c is None or c["kind"] != "puzzle" or self.answered or s is None:
            return
        self._start = self.player.start()
        self._tried = self.player.tried()
        wrong = self.player.wrong
        if not clean and wrong is not None:
            label = export.move_label(s.board, wrong)
        elif self._tried:
            label = export.move_label(self._start, self._tried[0])
        else:
            label = ""
        self._lock(c, "solved" if clean else "missed", label,
                   "" if clean else "A puzzle has one line: any other move counts as a miss.")
        if not clean and not s.done:  # the solution from where you went wrong
            line = s.moves[s.i:]
            reason = explain.puzzle_reason(s.board, line)
            self._sol = (line, reason, len(self._tried) - (1 if wrong is not None else 0))
            self.result.solution.show_line(s.board, f"The solution: {export.move_label(s.board, line[0])}", reason,
                                           line, move_arrows(wrong, line[0], PLAYED_ARROW))

    def _seconds(self) -> float:
        return round(time.monotonic() - self._shown_at, 1)

    def _lock(self, c: dict, outcome: str, move: str, note: str) -> None:
        """The one try is made: count it (outcome: analysis.SOLVED / SOUND / MISTAKE_OUTCOME, or a puzzle's
        'solved' / 'missed'), and lock the card with how it was counted and its category."""
        con = db.db()
        grade = srs.grade_for(outcome)
        if c["kind"] == "puzzle":
            r = puzzles.repeat(con, c["puzzle_id"], grade, seconds=self._seconds())
        else:
            r = srs.review(con, "game", (c["game_id"], c["ply"]), grade, seconds=self._seconds())
        solved = outcome == analysis.SOLVED
        self._outcome = outcome
        self.board.interactive = False
        self.session[1] += 1
        self.session[0] += int(solved)
        if self.train is not None:
            self.train["done"] += 1
            self.train["solved"] += int(solved)
        self.turn.hide()
        self._say("")
        self.result.show_result(outcome, move, note)
        self._category(c)
        tail = ", until you find the move" if outcome == analysis.SOUND else ""
        self.result.set_grade(f"Counted as <b style='color:{outcome_color(outcome)}'>{srs.GRADE_NAMES[r.grade]}</b>"
                              f" · back {_days(r.interval)}{tail}")
        self.result.show()
        self._set_answered(True)
        self._update_counter()
        self.dataChanged.emit()

    def _category(self, c: dict) -> None:
        """What the locked card shows: the category, where the card is from, and your game move."""
        if c["kind"] == "puzzle":
            n = (c["attempts"] or 0) + 1
            seen = "first time in the Drill" if n == 1 else f"{n} times in the Drill"
            rating = f"Puzzle rating {c['rating']}" if c["rating"] else ""
            self.result.set_category(puzzles.category(c["themes"]), " · ".join(x for x in (rating, seen) if x))
            return
        opp = c["opponent"] or f"{c['white']} – {c['black']}"
        detail = " · ".join(x for x in (f"vs {opp}", _date(c["date"]), c.get("time_class") or "") if x)
        try:
            played = export.move_label(chess.Board(c["fen_before"]), chess.Move.from_uci(c["uci"]))
        except (ValueError, AssertionError):
            played = c["san"] or ""
        j = (c["judgement"] or "").lower()
        if analysis.let_go(c["cat"], chess.Board(c["fen_before"]).turn, c.get("eval_before"), c.get("eval_after"),
                           c.get("prev_eval")):
            too = self._outcome == analysis.SOUND and self._tried and self._tried[0].uci() != c["uci"]
            let_go = export.LET_GO.replace("sound,", "sound too,") if too else export.LET_GO
            line = f"In the game you played <b>{html.escape(played)}</b>: {let_go}"
        else:
            line = (f"In the game you played <b>{html.escape(played)}{theme.JUDGEMENT_MARK.get(j, '')}</b> "
                    f"{judgement_html(j)}")
        self.result.set_category(c["cat"] or "", detail, line)

    # ------------------------------------------------------------------ Export PGN
    def _pgn(self) -> tuple[str, str]:
        """The locked card as PGN, and a file name for it; nothing before the card locks."""
        c = self.current
        if c is None or not self.answered or self._start is None:
            return "", ""
        con = db.db()
        line, reason, at = self._sol
        if c["kind"] == "puzzle":
            return (export.puzzle_pgn(self._start, self._tried, self._outcome, c["puzzle_id"], c["url"], c["rating"],
                                      puzzles.category(c["themes"]), solution=line, solution_at=at,
                                      solution_text=reason),
                    export.puzzle_file_name(c["puzzle_id"]))
        return (export.game_card_pgn(con, c["game_id"], c["ply"], self._tried, self._outcome, self._try_text,
                                     line, reason),
                export.game_card_file_name(con, c["game_id"], c["ply"]))

    def export_pgn(self) -> None:
        text, name = self._pgn()
        path = export_position(self, text, name) if text else None
        if path is not None:
            self.notice.emit(f"Saved {path.name}", str(path))

    def copy_pgn(self) -> None:
        text, _name = self._pgn()
        if text:
            QGuiApplication.clipboard().setText(text)
            self.notice.emit("Copied the position as PGN. Paste it into Fritz with Ctrl V.", "")

    # ------------------------------------------------------------------ card feedback
    def _wrong_actions(self) -> list[tuple[str, str, Callable[[], None]]]:
        """What 'Wrong card?' offers for the card on screen: (text, tooltip, action). The category only once the card
        is locked: before your move the menu would give it away."""
        c = self.current
        if c is None:
            return []
        out: list[tuple[str, str, Callable[[], None]]] = []
        if c["kind"] == "game" and self.level is not None:
            out.append(("Not a human move", "Takes the card out: the solution is a move players at your level "
                        "wouldn't find. Settings › Training brings it back.", lambda: self._take_out("not human")))
        if c["kind"] == "game" and self.answered:
            out.append(("Wrong category…", "Choose the right kind of mistake. Your focus and statistics follow it.",
                        self._category_menu))
        out.append(("Suspend card", "Takes the card out of the drill. Settings › Training brings it back.",
                    lambda: self._take_out("suspended")))
        return out

    def _wrong_menu(self) -> None:
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        for text, tip, action in self._wrong_actions():
            item = menu.addAction(text)
            item.setToolTip(tip)
            item.triggered.connect(lambda _checked=False, f=action: f())
        menu.exec(self.btn_wrong.mapToGlobal(self.btn_wrong.rect().bottomLeft()))

    def _take_out(self, reason: str) -> None:
        """'Not a human move' or 'Suspend card': the card leaves the drill (with Undo)."""
        c = self.current
        if c is None:
            return
        kind, key = ("game", (c["game_id"], c["ply"])) if c["kind"] == "game" else ("puzzle", c["puzzle_id"])
        srs.suspend(db.db(), kind, key, reason)

        def undo() -> None:
            srs.suspend(db.db(), kind, key, None)
            self.answered = True
            self.current = None
            self.refresh()
        what = "not a human move" if reason == "not human" else "suspended"
        self.undoable.emit(f"Card taken out: {what}.", undo)
        self.answered = True
        self.refresh(advance=True)
        self.dataChanged.emit()

    def _category_menu(self) -> None:
        c = self.current
        if c is None or c["kind"] != "game":
            return
        menu = QMenu(self)
        for cat in plan.CATEGORIES:
            a = menu.addAction(cat)
            a.setCheckable(True)
            a.setChecked(cat == c["cat"])
            a.setToolTip(plan.CATEGORY_HELP.get(cat, ""))
        chosen = menu.exec(QCursor.pos())
        if chosen is None or chosen.text() == c["cat"]:
            return
        self._set_category(c, chosen.text())

    def _set_category(self, c: dict, cat: str) -> None:
        con = db.db()
        before = c["user_category"]
        con.execute("UPDATE moves SET user_category=? WHERE game_id=? AND ply=?",
                    (None if cat == c["auto_cat"] else cat, c["game_id"], c["ply"]))
        con.commit()
        old = c["cat"]
        c["cat"], c["user_category"] = cat, (None if cat == c["auto_cat"] else cat)
        if self.answered and self.current is c:
            self._category(c)

        def undo() -> None:
            db.db().execute("UPDATE moves SET user_category=? WHERE game_id=? AND ply=?",
                            (before, c["game_id"], c["ply"]))
            db.db().commit()
            c["cat"], c["user_category"] = old, before
            if self.answered and self.current is c:
                self._category(c)
            self.dataChanged.emit()
        self.undoable.emit(f"Category changed to '{cat}'.", undo)
        self.dataChanged.emit()

    # ------------------------------------------------------------------ next
    def _next(self) -> None:
        c = self.current
        if self.train is not None and (c is None or (self.answered and self.train["done"] >= self.train["limit"])):
            self._end_session(True)
            return
        skipped = c is not None and not self.answered
        if c is not None and skipped:  # Skip counts as missed
            con = db.db()
            if c["kind"] == "puzzle":
                self.player.stop()
                puzzles.repeat(con, c["puzzle_id"], srs.AGAIN, seconds=self._seconds())
            else:
                srs.review(con, "game", (c["game_id"], c["ply"]), srs.AGAIN, seconds=self._seconds())
            self.session[1] += 1
            if self.train is not None:
                self.train["done"] += 1
            self.notice.emit("Skipped: counted as missed, back tomorrow.", "")
        self.answered = True
        self.refresh(advance=True)
        if skipped:
            self.dataChanged.emit()
        if self.train is not None and self.current is None:
            self._end_session(True)

    def shutdown(self) -> None:
        if self.engine is not None:
            try:
                self.engine.quit()
            except Exception:
                pass
            self.engine = None
        if self.maia is not None:
            self.maia.quit()
            self.maia = None
