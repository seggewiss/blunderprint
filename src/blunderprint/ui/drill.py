"""Drill: your own mistakes and the Lichess puzzles you missed, on an adaptive review schedule (srs.py).

Every answer is graded by itself: right first try Good, right after a hint Hard, wrong or shown the answer Again.
'Too easy' and 'Felt hard' change the grade. Up to three hints lead to the answer: the threat, the piece, the square.
"""
from __future__ import annotations

import re
import time

import chess
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import analysis, coach, db, explain, human, lichess, plan, puzzles, scope, srs
from . import theme
from .board import BEST_ARROW, INFO_ARROW, PLAYED_ARROW, Arrow, BoardWidget
from .charts import card
from .puzzle_player import PuzzlePlayer

PUZZLE_FILTER = "Missed Lichess puzzles"
MAX_HINTS = 3
PIECE_NAMES = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook",
               chess.QUEEN: "queen", chess.KING: "king"}


def _first_san(line: str | None) -> str:
    """The first move of a line written as '9... exd5 10. Bxd5'."""
    for tok in (line or "").split():
        tok = re.sub(r"^\d+\.(\.\.)?", "", tok)
        if tok:
            return tok
    return ""


def _days(n: int) -> str:
    return "tomorrow" if n == 1 else f"in {n} days"


class DrillTab(QWidget):
    openGame = Signal(int, int)
    dataChanged = Signal()
    askCoach = Signal(str)
    undoable = Signal(str, object)   # toast text ('' for none), a function that takes the action back
    sessionEnded = Signal(bool)      # a training session ended: True when all its cards were done
    focusRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = None
        self.maia: human.Maia | None = None
        self.level: int | None = None  # the Maia level of the solutions; None: Stockfish's first choice
        self.cards: list[dict] = []
        self.current: dict | None = None
        self.answered = False
        self._missed = False
        self._hints = 0
        self._shown_at = time.monotonic()
        self._last: tuple[dict, str, int] | None = None  # (card, kind, review id) of the last answer
        self._held_back = 0  # due cards over today's limit
        self.session = [0, 0]
        self.train: dict | None = None  # a training session: title, limit, done, solved, started

        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(20)
        self.board = BoardWidget(interactive=True, follow_eboard=True)
        self.board.moveMade.connect(self._attempt)
        root.addWidget(self.board, 3)
        self.player = PuzzlePlayer(self.board, self)
        self.player.feedback.connect(lambda text: self.feedback.setText(text))
        self.player.finished.connect(self._puzzle_finished)

        side = QVBoxLayout()
        side.setSpacing(12)
        self.session_bar = QFrame()
        self.session_bar.setObjectName("accentCard")
        sb = QHBoxLayout(self.session_bar)
        sb.setContentsMargins(14, 8, 8, 8)
        self.session_label = QLabel()
        self.session_label.setStyleSheet("font-weight: 600;")
        focus_btn = QPushButton("Focus mode")
        focus_btn.setObjectName("flat")
        focus_btn.setToolTip("Hide the menu (Ctrl .)")
        focus_btn.clicked.connect(self.focusRequested.emit)
        leave = QPushButton("Leave (Esc)")
        leave.setObjectName("ghost")
        leave.clicked.connect(self.leave_session)
        sb.addWidget(self.session_label, 1)
        sb.addWidget(focus_btn)
        sb.addWidget(leave)
        self.session_bar.hide()
        side.addWidget(self.session_bar)

        c, lay = card("Drill")
        self.counter = QLabel()
        self.counter.setObjectName("muted")
        self.counter.setWordWrap(True)
        lay.addWidget(self.counter)
        row = QHBoxLayout()
        self.category = QComboBox()
        self.category.addItem("All cards")
        self.category.addItems(plan.CATEGORIES)
        self.category.addItem(PUZZLE_FILTER)
        self.category.currentIndexChanged.connect(lambda _i: self.refresh(advance=True))
        self.all_cards = QCheckBox("Include cards that aren't due")
        self.all_cards.toggled.connect(lambda _on: self.refresh(advance=True))
        row.addWidget(self.category)
        row.addWidget(self.all_cards)
        row.addStretch(1)
        lay.addLayout(row)
        self.filter_card = c
        side.addWidget(c)

        c2, lay2 = card()
        self.prompt = QLabel()
        self.prompt.setObjectName("h2")
        self.prompt.setWordWrap(True)
        self.context = QLabel()
        self.context.setObjectName("muted")
        self.context.setWordWrap(True)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.TextFormat.RichText)
        self.feedback.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.feedback.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # The reasons can be long: they scroll inside the card, which takes the column's free height
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 4, 0)
        bl.setSpacing(10)
        bl.addWidget(self.feedback)
        self.maia_box = QWidget()
        self.maia_grid = QGridLayout(self.maia_box)
        self.maia_grid.setContentsMargins(0, 4, 0, 0)
        self.maia_grid.setHorizontalSpacing(10)
        self.maia_grid.setVerticalSpacing(4)
        self.maia_box.hide()
        bl.addWidget(self.maia_box)
        bl.addStretch(1)
        feedback_area = QScrollArea()
        feedback_area.setWidgetResizable(True)
        feedback_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        feedback_area.setMinimumHeight(90)
        feedback_area.setWidget(body)
        lay2.addWidget(self.prompt)
        lay2.addWidget(self.context)
        lay2.addWidget(feedback_area, 1)

        self.grade_row = QWidget()
        gr = QHBoxLayout(self.grade_row)
        gr.setContentsMargins(0, 0, 0, 0)
        self.grade_label = QLabel()
        self.grade_label.setWordWrap(True)
        self.btn_easy = QPushButton("Too easy")
        self.btn_easy.setObjectName("ghost")
        self.btn_easy.setToolTip("Count it as Easy: it comes back later.")
        self.btn_easy.clicked.connect(lambda: self.regrade(srs.EASY))
        self.btn_hard = QPushButton("Felt hard")
        self.btn_hard.setObjectName("ghost")
        self.btn_hard.setToolTip("Count it as Hard: it comes back sooner.")
        self.btn_hard.clicked.connect(lambda: self.regrade(srs.HARD))
        gr.addWidget(self.grade_label, 1)
        gr.addWidget(self.btn_easy)
        gr.addWidget(self.btn_hard)
        self.grade_row.hide()
        lay2.addWidget(self.grade_row)

        buttons = QHBoxLayout()
        self.btn_hint = QPushButton("Hint (H)")
        self.btn_hint.setToolTip("Up to three hints: the threat, the piece, the square. A card solved after a hint "
                                 "counts as Hard and comes back sooner.")
        self.btn_hint.clicked.connect(self.hint)
        self.btn_solution = QPushButton("Show solution")
        self.btn_solution.clicked.connect(self._give_up)
        self.btn_next = QPushButton("Skip")
        self.btn_next.clicked.connect(self._next)
        self.btn_game = QPushButton("Open the game (G)")
        self.btn_game.clicked.connect(self._open_source)
        self.btn_coach = QPushButton("Ask the coach why")
        self.btn_coach.setToolTip("Opens the coach beside the drill with this position: your move against the "
                                  "solution.")
        self.btn_coach.clicked.connect(lambda: self.askCoach.emit(self._coach_question))
        self.btn_coach.hide()
        self._coach_question = ""
        for b in (self.btn_hint, self.btn_solution, self.btn_next, self.btn_game, self.btn_coach):
            buttons.addWidget(b)
        buttons.addStretch(1)
        lay2.addLayout(buttons)

        self.report_row = QWidget()
        rr = QHBoxLayout(self.report_row)
        rr.setContentsMargins(0, 4, 0, 0)
        rr.setSpacing(4)
        wrong = QLabel("Something wrong with this card?")
        wrong.setObjectName("muted")
        rr.addWidget(wrong)
        self.btn_not_human = QPushButton("Not a human move")
        self.btn_not_human.setToolTip("Takes the card out: the solution is a move players at your level wouldn't "
                                      "find. Settings › Training brings it back.")
        self.btn_not_human.clicked.connect(lambda: self._take_out("not human"))
        self.btn_category = QPushButton("Wrong category")
        self.btn_category.setToolTip("Choose the right kind of mistake. Your focus and statistics follow it.")
        self.btn_category.clicked.connect(self._category_menu)
        self.btn_suspend = QPushButton("Suspend card")
        self.btn_suspend.setToolTip("Takes the card out of the drill. Settings › Training brings it back.")
        self.btn_suspend.clicked.connect(lambda: self._take_out("suspended"))
        for b in (self.btn_not_human, self.btn_category, self.btn_suspend):
            b.setObjectName("flat")
            rr.addWidget(b)
        rr.addStretch(1)
        lay2.addWidget(self.report_row)
        side.addWidget(c2, 1)

        legend = QHBoxLayout()
        keys = QLabel("Space next · H hint · F flip · G game · Z undo answer · ? all shortcuts")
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
        root.addLayout(side, 2)

        # Keys work while the drill is on screen; Enter and Space only once a card is answered (never skips one)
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
        for key, fn in ((Qt.Key.Key_H, self.hint), (Qt.Key.Key_F, self.board.flip), (Qt.Key.Key_G, self._open_source),
                        (Qt.Key.Key_Z, self.undo_answer)):
            QShortcut(QKeySequence(key), self).activated.connect(fn)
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

    def filter_category(self, category: str) -> None:
        i = self.category.findText(category)
        if i >= 0:
            self.answered = True
            self.category.setCurrentIndex(i)
            self.refresh(advance=True)

    # ------------------------------------------------------------------ cards
    def refresh(self, advance: bool = False) -> None:
        """Reload the cards. An answered card stays on screen until Next card (or a filter change, advance=True):
        the app refreshes this tab by itself after every answer, and that must not skip past the solution."""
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
                          m.category AS auto_cat, m.user_category, m.color,
                          g.date, g.opponent, g.white, g.black, g.time_class
                   FROM drill d JOIN moves m ON m.game_id = d.game_id AND m.ply = d.ply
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
            solution = (f"The solution is the best move a player of about {self.level} would find: Maia, a network "
                        "trained on millions of human games, says which moves those players look at (plus every "
                        "check and capture), and Stockfish says which of them is best. Any move about as good "
                        "counts: anything that isn't a mistake, doesn't miss a mate or a tactic, and isn't the "
                        "game move. Cards where only an engine finds the fix are set aside. ")
        else:
            solution = ("Find a good move: anything that isn't a mistake, doesn't miss a mate or a tactic, and isn't "
                        "the game move counts. If Stockfish has something better, it tells you what. ")
        self.how.setText("Every mistake and blunder from your analysed games becomes a card, and so does every Lichess "
                         "puzzle you miss. " + solution
                         + f"Each answer is graded by itself: right first try counts as Good, right after a hint as "
                           f"Hard, wrong or shown the answer as Again ('Too easy' and 'Felt hard' change it). A card "
                           f"comes back when your chance of still knowing it drops to "
                           f"{round(srs.retention() * 100)} %: hard cards sooner, easy ones later. Missed cards come "
                           f"back tomorrow.")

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
        """Before an answer the button skips the card; after it, the result stays until Next card (Space)."""
        self.answered = answered
        self.btn_solution.setEnabled(not answered)
        self.btn_hint.setEnabled(not answered and self.current is not None and self.current["kind"] == "game"
                                 and self._hints < MAX_HINTS)
        # once answered they have nothing left to do; hidden, the row stays as wide and the board keeps its size
        self.btn_solution.setVisible(not answered)
        self.btn_hint.setVisible(not answered)
        last = self.train is not None and self.train["done"] >= self.train["limit"]
        self.btn_next.setText(("Finish (Space)" if last else "Next card (Space)") if answered else "Skip")
        self.btn_next.setToolTip("" if answered else "A skipped card counts as Again and comes back tomorrow.")
        self.btn_next.setObjectName("primary" if answered else "")
        self.btn_next.style().unpolish(self.btn_next)
        self.btn_next.style().polish(self.btn_next)
        for sc in self._next_keys:
            sc.setEnabled(answered)
        if answered:
            self.btn_next.setFocus()
        self._session_text()

    def _show(self, c) -> None:
        self.player.stop()
        self.current = c
        self._missed = False
        self._hints = 0
        self._shown_at = time.monotonic()
        self._set_answered(False)
        self.feedback.setText("")
        self.btn_coach.hide()
        self.grade_row.hide()
        self.maia_box.hide()
        self.board.marks = {}
        if c is None:
            self.board.interactive = False
            self.board.set_position(chess.Board())
            self.report_row.hide()
            if self._held_back:
                limit = srs.daily_limit()
                self.prompt.setText(f"That's today's {limit} cards. Well done.")
                self.context.setText(f"The other {self._held_back} come back over the next days, so no day gets more "
                                     "than your limit (Settings › Training).")
            else:
                self.prompt.setText("No cards due. Well done.")
                self.context.setText("Analyse more games or play puzzles to get new cards, or tick "
                                     "'Include cards that aren't due'.")
            for b in (self.btn_solution, self.btn_next, self.btn_game, self.btn_hint):
                b.setEnabled(False)
            if self.train is not None:
                self.btn_next.setEnabled(True)
                self.btn_next.setText("Finish (Space)")
                for sc in self._next_keys:
                    sc.setEnabled(True)
            return
        self.report_row.show()
        for b in (self.btn_solution, self.btn_next, self.btn_game):
            b.setEnabled(True)
        is_game = c["kind"] == "game"
        self.btn_not_human.setVisible(is_game and self.level is not None)
        self.btn_category.setVisible(is_game)
        if not is_game:
            self.btn_game.setText("Open on Lichess (G)")
            self.player.load(c)
            self.prompt.setText(f"{self.player.to_move} to move. Solve the whole line.")
            seen = f"{c['attempts']} time{'s' if c['attempts'] != 1 else ''} in the Drill" if c["attempts"] else \
                "first time in the Drill"
            self.context.setText(f"A Lichess puzzle you missed (puzzle rating {c['rating'] or '?'}), {seen}.")
            return
        self.btn_game.setText("Open the game (G)")
        board = chess.Board(c["fen_before"])
        self.board.ask_promotion = False
        self.board.interactive = True
        self.board.set_position(board, None, [], orientation=board.turn)
        who = "White" if board.turn == chess.WHITE else "Black"
        level = c["human"]["level"] if c.get("human") else None
        self.prompt.setText(f"{who} to move. What does a {level} player play here?" if level else
                            f"{who} to move. Find a better move than the game's.")
        self._context_text(c)
        if c.get("human_error"):
            self.feedback.setText(f"<span style='color:{theme.TEXT_2}'>{c['human_error']}</span>")

    def _context_text(self, c: dict) -> None:
        opp = c["opponent"] or f"{c['white']} – {c['black']}"
        when = " · ".join(x for x in (c["date"], c.get("time_class") or "") if x)
        move = f"{c['ply'] // 2 + 1}{'.' if c['ply'] % 2 == 0 else '...'}{c['san']}"
        self.context.setText(f"{c['cat']} vs {opp} · {when}. In the game you played {move} ({c['judgement']}).")

    def _solution(self, c: dict) -> tuple[str | None, str, str]:
        """The card's solution: (uci, SAN, line), the human-best move when there is one."""
        h = c.get("human")
        if h and h["uci"]:
            return h["uci"], h["san"], h["line"]
        return c["best_uci"], c["best_san"], c["best_line"]

    def _engine_note(self, c: dict, played_uci: str | None = None) -> str:
        """A line on Stockfish's own first choice when it's a move the level's players wouldn't look at."""
        h = c.get("human")
        if not h or not h["uci"] or not c["best_uci"] or c["best_uci"] in (h["uci"], played_uci):
            return ""
        considered = {item.split(":")[0] for item in (h["considered"] or "").split(",")}
        if c["best_uci"] in considered:
            return ""
        return (f"<br><span style='color:{theme.TEXT_2}'>Stockfish's own first choice is {c['best_san']}, a move few "
                f"players of about {h['level']} would look at. You don't need to find moves like that here.</span>")

    def _show_maia(self, c: dict) -> None:
        """What players at the card's level play here (Maia's estimate), after the answer."""
        h = c.get("human")
        while self.maia_grid.count():
            item = self.maia_grid.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.deleteLater()
        if not h or not h["considered"]:
            self.maia_box.hide()
            return
        board = chess.Board(c["fen_before"])
        sol = h["uci"]
        head = QLabel(f"What players at {h['level']} play here")
        head.setStyleSheet("font-weight: 600;")
        self.maia_grid.addWidget(head, 0, 0, 1, 3)
        row = 1
        for item in h["considered"].split(",")[:4]:
            uci, _, p = item.partition(":")
            try:
                move = chess.Move.from_uci(uci)
                san = board.san(move)
                pct = float(p)
            except ValueError:
                continue
            mark = " (the solution)" if uci == sol else " (your game move)" if uci == c["uci"] else ""
            name = QLabel(f"{san}{mark}")
            if uci == sol:
                name.setStyleSheet(f"color: {theme.GOOD_TEXT}; font-weight: 600;")
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(round(pct))
            bar.setFixedHeight(6)
            bar.setTextVisible(False)
            val = QLabel(f"{pct:.0f} %")
            val.setObjectName("muted")
            self.maia_grid.addWidget(name, row, 0)
            self.maia_grid.addWidget(bar, row, 1)
            self.maia_grid.addWidget(val, row, 2)
            row += 1
        note = QLabel("Maia's estimate from millions of human games.")
        note.setObjectName("muted")
        self.maia_grid.addWidget(note, row, 0, 1, 3)
        self.maia_grid.setColumnStretch(1, 1)
        self.maia_box.setVisible(row > 1)

    @staticmethod
    def _before(c: dict, board: chess.Board) -> int | None:
        """The position's score before the move, for the player (from the game's analysis)."""
        return analysis.pov(c["eval_before"], board.turn) if c.get("eval_before") is not None else None

    def _position(self, c: dict, board: chess.Board, san: str | None = None, cp: int | None = None,
                  best: bool = False, game: bool = True) -> str:
        """How things stood before the move, what the player's move did to that, and what the game move did:
        a 'Correct' answer in a lost position is still the best there is."""
        before = self._before(c, board)
        if before is None:
            return ""
        text = explain.before_move(board, before)
        if san is not None and cp is not None:
            change = analysis.win_pct(cp) - analysis.win_pct(before)
            same = explain.standing(cp) == explain.standing(before)
            if abs(change) < (analysis.INACCURACY if same else 2):  # noise across a boundary still 'keeps it'
                text += f" {san} keeps it there ({analysis.score_text(cp)})"
                text += ", about the best this position allows." if best else "."
            else:
                text += f" {san} {'improves it to' if change > 0 else 'makes it'} {analysis.score_text(cp)}."
        if game and c.get("eval_after") is not None and san != c["san"]:
            game_cp = analysis.pov(c["eval_after"], board.turn)
            text += f" In the game, {c['san']} made it {analysis.score_text(game_cp)}."
        return f"<br><b>The position:</b> {text}"

    def _open_source(self) -> None:
        c = self.current
        if c is None:
            return
        if c["kind"] == "puzzle":
            QDesktopServices.openUrl(QUrl(c["url"]))
        else:
            self.openGame.emit(c["game_id"], c["ply"])

    def _engine(self):
        if self.engine is None:
            path = analysis.find_engine(db.get("engine_path"))
            if not path:
                raise RuntimeError("No chess engine found (see Settings).")
            self.engine = analysis.open_engine(path)
        return self.engine

    # ------------------------------------------------------------------ hints
    def hint(self) -> None:
        """The next of three hints: the threat, the piece, the square."""
        c = self.current
        if c is None or self.answered or c["kind"] != "game" or self._hints >= MAX_HINTS:
            return
        board = chess.Board(c["fen_before"])
        uci, _san, _line = self._solution(c)
        if not uci:
            return
        move = chess.Move.from_uci(uci)
        self._hints += 1
        piece = board.piece_at(move.from_square)
        piece_name = PIECE_NAMES[piece.piece_type] if piece else "piece"
        threat = _first_san(c["reply_line"])
        lines = []
        if threat:
            lines.append(f"In the game, {c['san']} allowed {threat}. What does your move have to do about that, "
                         "or what's even stronger?")
        else:
            lines.append(f"This card is a '{c['cat']}'. {plan.CATEGORY_HELP.get(c['cat'], '')}".strip())
        if self._hints >= 2:
            lines.append(f"Move your {piece_name} on {chess.square_name(move.from_square)}.")
        if self._hints >= 3:
            lines.append(f"It goes to {chess.square_name(move.to_square)}.")
        marks = {}
        if self._hints >= 2:
            marks[move.from_square] = "#338ced80"
        if self._hints >= 3:
            marks[move.to_square] = "#338ced55"
        self.board.marks = marks
        self.board.set_position(board, None, [Arrow(move.from_square, move.to_square, INFO_ARROW)]
                                if self._hints >= 3 else [])
        self.feedback.setText("".join(f"<b>Hint {i + 1} of {MAX_HINTS}:</b> {t}<br>" for i, t in enumerate(lines))
                              + f"<span style='color:{theme.TEXT_2}'>Solved after a hint, the card counts as Hard and "
                                "comes back sooner.</span>")
        self.btn_hint.setEnabled(self._hints < MAX_HINTS)

    # ------------------------------------------------------------------ answers
    def _attempt(self, move: chess.Move) -> None:
        c = self.current
        if c is None or self.answered:
            return
        if c["kind"] == "puzzle":
            self.player.handle(move)
            return
        board = chess.Board(c["fen_before"])
        san = board.san(move)
        target, _sol_san, _sol_line = self._solution(c)
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        try:
            a = analysis.check_attempt(self._engine(), c["fen_before"], move, c["uci"],
                                       target_uci=target if c.get("human") else None,
                                       before_cp=self._before(c, board))
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            self.feedback.setText(f"Couldn't check the move: {exc}")
            return
        QApplication.restoreOverrideCursor()
        after = board.copy()
        after.push(move)
        why = f"<br><b>Why {san}:</b> {a.why}" if a.why else ""
        if a.ok and a.verdict == "best":
            same = move.uci() == (board.parse_san(a.best_san).uci() if a.best_san else "")
            whose = "the solution" if a.human else "Stockfish's"
            self._finish(True, f"<span style='color:{theme.GOOD_TEXT}'><b>Correct: {san}</b></span>"
                         + ("" if same else f" is as good as {whose} {a.best_san}.")
                         + self._position(c, board, san, a.cp_played, best=True) + why
                         + self._engine_note(c, move.uci()), after, move)
        elif a.ok:
            better = (f"Better still: <b>{a.best_san}</b>, a move players of about {c['human']['level']} find"
                      if a.human else f"Stockfish prefers <b>{a.best_san}</b>")
            self._finish(True, f"<span style='color:{theme.GOOD_TEXT}'><b>Good move: {san} counts.</b></span> "
                         f"{better}." + self._position(c, board, san, a.cp_played)
                         + (f"<br><b>Why {a.best_san} is better:</b> {a.why}" if a.why else "")
                         + self._engine_note(c, move.uci()), after, move)
        else:
            lead = "That's the move from the game. " if a.verdict == "game move" else ""
            hint = f"<br><b>Hint:</b> {a.hint}" if a.hint else ""
            self.feedback.setText(f"<span style='color:{theme.SERIOUS}'><b>{san} isn't it.</b></span> {lead}"
                                  f"{self._position(c, board)}{why}{hint}<br>Try again, press H for a hint, or "
                                  "Show solution.")
            arrows = []
            if len(a.played_pv) > 1 and after.is_legal(a.played_pv[1]):  # the opponent's answer
                arrows.append(Arrow(a.played_pv[1].from_square, a.played_pv[1].to_square, PLAYED_ARROW))
            self.board.set_position(after, move, arrows)
            self.board.interactive = False
            QTimer.singleShot(3000, self._reset_position)
            self._missed = True
        self._offer_coach(board, san, a)

    def _offer_coach(self, board: chess.Board, san: str, a: analysis.Attempt, game_move: bool = False) -> None:
        """A button that asks the AI coach to talk the position through (only when a coach is set up). The question
        carries the engine's lines and what the app read off the board, so the coach explains real chess."""
        if not coach.has_credentials():
            return
        solution = (f"the best move a player of about {self.level} would find is {a.best_san}" if a.human
                    else f"Stockfish's best move is {a.best_san}")
        mine = "In the game I played" if game_move else "I tried"
        before = self._before(self.current, board) if self.current is not None else None
        context = (f"Before the move the eval was {analysis.score_text(before)} for me, and "
                   f"{explain.balance(board, board.turn)}. " if before is not None else "")
        self._coach_question = (
            f"Drill position (FEN {board.fen()}), {'White' if board.turn == chess.WHITE else 'Black'} to move. "
            f"{context}"
            f"{mine} {san}; {solution}. Line after {a.best_san}: {board.variation_san(a.best_pv[:10])} "
            f"(eval {analysis.score_text(a.cp_best)} for me). Line after {san}: {board.variation_san(a.played_pv[:10])} "
            f"(eval {analysis.score_text(a.cp_played)}). What the app read off the board: {a.why} "
            f"In plain words for a club player: what is going on in this position, why is {a.best_san} better than "
            f"{san}, and what should I look for next time to find it myself?")
        self.btn_coach.show()

    def _reset_position(self) -> None:
        if self.current is not None and not self.answered and self.current["kind"] == "game":
            board = chess.Board(self.current["fen_before"])
            self.board.interactive = True
            self.board.set_position(board, None, [])

    def _give_up(self) -> None:
        c = self.current
        if c is None or self.answered:
            return
        if c["kind"] == "puzzle":
            self.player.show_solution()  # ends in _puzzle_finished(False)
            return
        board = chess.Board(c["fen_before"])
        sol_uci, sol_san, sol_line = self._solution(c)
        best = chess.Move.from_uci(sol_uci) if sol_uci else None
        played = chess.Move.from_uci(c["uci"])
        arrows = [Arrow(played.from_square, played.to_square, PLAYED_ARROW)]
        if best:
            arrows.append(Arrow(best.from_square, best.to_square, BEST_ARROW))
        self.board.marks = {}
        self.board.set_position(board, None, arrows)
        who = f" (the best move a player of about {c['human']['level']} would find)" if c.get("human") else ""
        # One search for both moves, so both can be explained in chess terms
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        before = self._before(c, board)
        try:
            a = analysis.check_attempt(self._engine(), c["fen_before"], played, c["uci"], target_uci=sol_uci,
                                       before_cp=before)
        except Exception:
            a = None
        finally:
            QApplication.restoreOverrideCursor()
        if a is not None:
            solution = explain.why_move(board, a.best_pv, a.cp_best, before)
            game = explain.why_miss(board, played, a.played_pv, a.cp_played, best=a.best_pv[0] if a.best_pv else None,
                                    before=before)
            html = (f"Solution: <b>{a.best_san}</b>{who}.{self._position(c, board, a.best_san, a.cp_best, best=True, game=False)}"
                    f"<br><b>Why {a.best_san}:</b> {solution}<br><b>In the game, {c['san']}:</b> {game}")
            self._offer_coach(board, c["san"], a, game_move=True)
        else:
            html = (f"Solution: <b>{sol_san}</b>{who}. Line: {sol_line}<br>"
                    f"In the game, {c['san']} allowed: {c['reply_line'] or '–'}")
        self._finish(False, html + self._engine_note(c), None, None)

    def _seconds(self) -> float:
        return round(time.monotonic() - self._shown_at, 1)

    def _puzzle_finished(self, clean: bool) -> None:
        c = self.current
        if c is None or c["kind"] != "puzzle" or self.answered:
            return
        grade = srs.GOOD if clean else srs.AGAIN
        r = puzzles.repeat(db.db(), c["puzzle_id"], grade, seconds=self._seconds())
        shown = self.feedback.text() if "Solution:" in self.feedback.text() else ""
        themes = ", ".join(lichess.theme_name(t) for t in (c["themes"] or "").split()
                           if t not in ("short", "long", "veryLong", "oneMove"))
        if clean:
            html = f"<span style='color:{theme.GOOD_TEXT}'><b>Solved.</b></span>"
        else:
            html = f"<span style='color:{theme.SERIOUS}'><b>Not this time.</b></span> " + shown
        if themes:
            html += f"<br><span style='color:{theme.TEXT_2}'>Themes: {themes}</span>"
        self._answered(c, "puzzle", r, clean, html)

    def _finish(self, solved: bool, html: str, board_after, move) -> None:
        """A game card is answered: solved (the player found a move that counts) or the solution was shown."""
        c = self.current
        if c is None:
            return
        grade = srs.grade_for(first_try=not self._missed, hints=self._hints, gave_up=not solved)
        r = srs.review(db.db(), "game", (c["game_id"], c["ply"]), grade, hints=self._hints, seconds=self._seconds())
        self.board.interactive = False
        self.board.marks = {}
        if board_after is not None:
            self.board.set_position(board_after, move, [])
        if solved and self._missed:
            html += f"<br><span style='color:{theme.TEXT_2}'>Found on the second try.</span>"
        self._answered(c, "game", r, solved and not self._missed, html)
        self._show_maia(c)

    def _answered(self, c: dict, kind: str, r: srs.Review, right: bool, html: str) -> None:
        self._last = (c, kind, r.id)
        self.session[1] += 1
        if right:
            self.session[0] += 1
        if self.train is not None:
            self.train["done"] += 1
            self.train["solved"] += int(right)
        self._set_answered(True)
        self.feedback.setText(html)
        self._grade_text(r)
        self._update_counter()
        self.undoable.emit("", self.undo_answer)
        self.dataChanged.emit()

    def _grade_text(self, r: srs.Review) -> None:
        name = srs.GRADE_NAMES[r.grade]
        color = {srs.AGAIN: theme.SERIOUS, srs.HARD: theme.WARNING}.get(r.grade, theme.GOOD_TEXT)
        self.grade_label.setText(f"Counted as <b style='color:{color}'>{name}</b> · back {_days(r.interval)}.")
        self.btn_easy.setVisible(r.grade != srs.EASY and r.grade != srs.AGAIN)
        self.btn_hard.setVisible(r.grade != srs.HARD and r.grade != srs.AGAIN)
        self.grade_row.show()

    def regrade(self, grade: int) -> None:
        """'Too easy' or 'Felt hard': the last answer, scheduled with the player's grade."""
        if self._last is None or not self.answered:
            return
        c, kind, review_id = self._last
        r = srs.regrade(db.db(), review_id, grade)
        if r is None:
            return
        self._last = (c, kind, r.id)
        self._grade_text(r)
        self.dataChanged.emit()

    def undo_answer(self) -> None:
        """Take back the last answer: the card is scheduled as before and shown again."""
        if self._last is None:
            return
        c, kind, review_id = self._last
        self._last = None
        con = db.db()
        if kind == "puzzle":
            puzzles.undo_repeat(con, review_id)
        else:
            srs.undo(con, review_id)
        self.session[1] = max(0, self.session[1] - 1)
        if self.train is not None:
            self.train["done"] = max(0, self.train["done"] - 1)
        if kind == "game":
            self._ready(c)
        if all(x["key"] != c["key"] for x in self.cards):
            self.cards.insert(0, c)
        self._show(c)
        self.feedback.setText(f"<span style='color:{theme.TEXT_2}'>Your answer was taken back. Try again.</span>")
        self._update_counter()
        self.dataChanged.emit()

    # ------------------------------------------------------------------ card feedback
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
        self._context_text(c)

        def undo() -> None:
            db.db().execute("UPDATE moves SET user_category=? WHERE game_id=? AND ply=?",
                            (before, c["game_id"], c["ply"]))
            db.db().commit()
            c["cat"], c["user_category"] = old, before
            if self.current is c:
                self._context_text(c)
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
        if c is not None and skipped:  # skipping counts as not solved
            con = db.db()
            if c["kind"] == "puzzle":
                self.player.stop()
                r = puzzles.repeat(con, c["puzzle_id"], srs.AGAIN, seconds=self._seconds())
            else:
                r = srs.review(con, "game", (c["game_id"], c["ply"]), srs.AGAIN, hints=self._hints,
                               seconds=self._seconds())
            self._last = (c, c["kind"], r.id)
            self.session[1] += 1
            if self.train is not None:
                self.train["done"] += 1
            self.undoable.emit("Skipped: back tomorrow.", self.undo_answer)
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
