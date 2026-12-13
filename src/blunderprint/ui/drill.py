"""Drill: your own mistakes and the Lichess puzzles you missed, repeated on a spaced schedule
(1, 3, 7, 14, 30, 60 days)."""
from __future__ import annotations

import chess
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import analysis, db, lichess, plan, puzzles
from . import theme
from .board import BEST_ARROW, PLAYED_ARROW, Arrow, BoardWidget
from .charts import card
from .puzzle_player import PuzzlePlayer

PUZZLE_FILTER = "Missed Lichess puzzles"


class DrillTab(QWidget):
    openGame = Signal(int, int)
    dataChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = None
        self.cards: list[dict] = []
        self.current: dict | None = None
        self.answered = False
        self._missed = False
        self.session = [0, 0]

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
        self.feedback.setTextFormat(Qt.RichText)
        self.feedback.setMinimumHeight(90)
        self.feedback.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay2.addWidget(self.prompt)
        lay2.addWidget(self.context)
        lay2.addWidget(self.feedback)
        buttons = QHBoxLayout()
        self.btn_solution = QPushButton("Show solution")
        self.btn_solution.clicked.connect(self._give_up)
        self.btn_next = QPushButton("Skip")
        self.btn_next.clicked.connect(self._next)
        # Enter goes to the next card once this one is answered (only then, so it never skips a card)
        self._next_keys = []
        for key in (Qt.Key_Return, Qt.Key_Enter):
            sc = QShortcut(QKeySequence(key), self, context=Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(self._next)
            sc.setEnabled(False)
            self._next_keys.append(sc)
        self.btn_game = QPushButton("Open the game")
        self.btn_game.clicked.connect(self._open_source)
        for b in (self.btn_solution, self.btn_next, self.btn_game):
            buttons.addWidget(b)
        buttons.addStretch(1)
        lay2.addLayout(buttons)
        side.addWidget(c2)

        c3, lay3 = card("How it works")
        how = QLabel("Every mistake and blunder from your analysed games becomes a card. Find a move that's as "
                     "good as the engine's: same evaluation, or within a few percent of winning chances. "
                     "Every Lichess puzzle you miss in the Puzzles tab becomes a card too: solve the whole line again. "
                     "Solved cards come back after 1, 3, 7, 14, 30 and 60 days. Missed cards come back tomorrow.")
        how.setWordWrap(True)
        how.setObjectName("muted")
        lay3.addWidget(how)
        side.addWidget(c3)
        side.addStretch(1)
        root.addLayout(side, 2)

    # ------------------------------------------------------------------ cards
    def refresh(self, advance: bool = False) -> None:
        """Reload the cards. An answered card stays on screen until Next card (or a filter change, advance=True):
        the app refreshes this tab by itself after every answer, and that must not skip past the solution."""
        con = db.db()
        filt = self.category.currentText() if self.category.currentIndex() > 0 else None
        cards: list[dict] = []
        if filt != PUZZLE_FILTER:
            q = """SELECT d.*, m.fen_before, m.san, m.uci, m.best_uci, m.best_san, m.best_line, m.reply_line,
                          m.eval_before, m.judgement, COALESCE(m.user_category, m.category) AS cat, m.color,
                          g.date, g.opponent, g.white, g.black
                   FROM drill d JOIN moves m ON m.game_id = d.game_id AND m.ply = d.ply
                   JOIN games g ON g.id = d.game_id
                   WHERE g.user_color IS NOT NULL"""
            params: list = []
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
        self.cards = cards
        self._update_counter()
        cur = self.current
        key = cur["key"] if cur is not None else None
        in_list = any(c["key"] == key for c in self.cards)
        if cur is None or (not self.answered and not in_list):
            self._show(self.cards[0] if self.cards else None)
        elif self.answered and advance:  # the next card, not the one just answered unless it's the only one left
            rest = [c for c in self.cards if c["key"] != key]
            self._show((rest or self.cards or [None])[0])

    def _update_counter(self) -> None:
        con = db.db()
        own = con.execute("SELECT COUNT(*) FROM drill WHERE due <= ?", (db.today(),)).fetchone()[0]
        missed = puzzles.due_count(con)
        total = (con.execute("SELECT COUNT(*) FROM drill").fetchone()[0]
                 + con.execute("SELECT COUNT(*) FROM puzzle_drill").fetchone()[0])
        due = f"{own + missed} due today" + (f" ({own} own mistakes, {missed} missed puzzles)" if missed else "")
        self.counter.setText(f"{due} · {total} cards in total · this session: "
                             f"{self.session[0]} of {self.session[1]} solved")

    def _set_answered(self, answered: bool) -> None:
        """Before an answer the button skips the card; after it, the result stays until Next card or Enter."""
        self.answered = answered
        self.btn_solution.setEnabled(not answered)
        self.btn_next.setText("Next card (Enter)" if answered else "Skip")
        self.btn_next.setToolTip("" if answered else "A skipped card counts as missed and comes back tomorrow.")
        self.btn_next.setObjectName("primary" if answered else "")
        self.btn_next.style().unpolish(self.btn_next)
        self.btn_next.style().polish(self.btn_next)
        for sc in self._next_keys:
            sc.setEnabled(answered)
        if answered:
            self.btn_next.setFocus()

    def _show(self, c) -> None:
        self.player.stop()
        self.current = c
        self._set_answered(False)
        self._missed = False
        self.feedback.setText("")
        if c is None:
            self.board.interactive = False
            self.board.set_position(chess.Board())
            self.prompt.setText("No cards due. Well done.")
            self.context.setText("Analyse more games or play puzzles to get new cards, or tick "
                                 "'Include cards that aren't due'.")
            for b in (self.btn_solution, self.btn_next, self.btn_game):
                b.setEnabled(False)
            return
        for b in (self.btn_solution, self.btn_next, self.btn_game):
            b.setEnabled(True)
        if c["kind"] == "puzzle":
            self.btn_game.setText("Open on Lichess")
            self.player.load(c)
            self.prompt.setText(f"{self.player.to_move} to move. Solve the whole line.")
            seen = f"{c['attempts']} time{'s' if c['attempts'] != 1 else ''} in the Drill" if c["attempts"] else \
                "first time in the Drill"
            self.context.setText(f"A Lichess puzzle you missed (puzzle rating {c['rating'] or '?'}), {seen}.")
            return
        self.btn_game.setText("Open the game")
        board = chess.Board(c["fen_before"])
        self.board.ask_promotion = False
        self.board.interactive = True
        self.board.set_position(board, None, [], orientation=board.turn)
        who = "White" if board.turn == chess.WHITE else "Black"
        self.prompt.setText(f"{who} to move. Find a better move than the game.")
        opp = c["opponent"] or f"{c['white']} – {c['black']}"
        self.context.setText(f"From your game vs {opp} ({c['date']}), move {c['ply'] // 2 + 1}. "
                             f"In the game you played {c['san']} ({c['judgement']}). Category: {c['cat']}.")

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

    def _attempt(self, move: chess.Move) -> None:
        c = self.current
        if c is None or self.answered:
            return
        if c["kind"] == "puzzle":
            self.player.handle(move)
            return
        board = chess.Board(c["fen_before"])
        san = board.san(move)
        QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
        try:
            ok, drop, line = analysis.check_attempt(self._engine(), c["fen_before"], move, c["best_uci"],
                                                    c["eval_before"])
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            self.feedback.setText(f"Couldn't check the move: {exc}")
            return
        QApplication.restoreOverrideCursor()
        after = board.copy()
        after.push(move)
        if ok:
            self._finish(True, f"<span style='color:{theme.GOOD_TEXT}'><b>Correct: {san}</b></span>"
                         + ("" if move.uci() == c["best_uci"] else f" is as good as the engine's {c['best_san']}.")
                         + f"<br>Engine line: {c['best_line']}", after, move)
        else:
            if move.uci() == c["uci"]:
                why = "That's the move from the game."
            else:
                why = f"It costs {drop:.0f}% winning chances."
            if line:
                why += f" Opponent's best answer: {line}"
            self.feedback.setText(f"<span style='color:{theme.SERIOUS}'><b>{san} isn't it.</b></span> {why}<br>"
                                  "Try again, or press Show solution.")
            self.board.set_position(after, move, [])
            self.board.interactive = False
            QTimer.singleShot(1600, self._reset_position)
            self._missed = True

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
        best = chess.Move.from_uci(c["best_uci"]) if c["best_uci"] else None
        played = chess.Move.from_uci(c["uci"])
        arrows = [Arrow(played.from_square, played.to_square, PLAYED_ARROW)]
        if best:
            arrows.append(Arrow(best.from_square, best.to_square, BEST_ARROW))
        self.board.set_position(board, None, arrows)
        self._finish(False, f"Solution: <b>{c['best_san']}</b>. Engine line: {c['best_line']}<br>"
                     f"In the game, {c['san']} allowed: {c['reply_line'] or '–'}<br>"
                     "This card comes back tomorrow.", None, None)

    def _puzzle_finished(self, clean: bool) -> None:
        c = self.current
        if c is None or c["kind"] != "puzzle" or self.answered:
            return
        due = puzzles.schedule(db.db(), c["puzzle_id"], clean)
        shown = self.feedback.text() if "Solution:" in self.feedback.text() else ""
        themes = ", ".join(lichess.theme_name(t) for t in (c["themes"] or "").split()
                           if t not in ("short", "long", "veryLong", "oneMove"))
        if clean:
            html = (f"<span style='color:{theme.GOOD_TEXT}'><b>Solved.</b></span>"
                    f"<br><span style='color:{theme.TEXT_2}'>Next review: {due}.</span>")
        else:
            html = (f"<span style='color:{theme.SERIOUS}'><b>Not this time.</b></span> "
                    + (f"{shown}<br>" if shown else "") + "This card comes back tomorrow.")
        if themes:
            html += f"<br><span style='color:{theme.TEXT_2}'>Themes: {themes}</span>"
        self.session[1] += 1
        if clean:
            self.session[0] += 1
        self._set_answered(True)
        self.feedback.setText(html)
        self._update_counter()
        self.dataChanged.emit()

    def _finish(self, success: bool, html: str, board_after, move) -> None:
        c = self.current
        success = success and not getattr(self, "_missed", False)
        self._missed = False
        due = analysis.schedule(db.db(), c["game_id"], c["ply"], success)
        self._set_answered(True)
        self.board.interactive = False
        if board_after is not None:
            self.board.set_position(board_after, move, [])
        self.session[1] += 1
        if success:
            self.session[0] += 1
            html += f"<br><span style='color:{theme.TEXT_2}'>Next review: {due}.</span>"
        elif board_after is not None:
            html += f"<br><span style='color:{theme.TEXT_2}'>Found it on the second try, so it comes back tomorrow.</span>"
        self.feedback.setText(html)
        self._update_counter()
        self.dataChanged.emit()

    def _next(self) -> None:
        c = self.current
        skipped = c is not None and not self.answered
        if skipped:  # skipping counts as not solved
            if c["kind"] == "puzzle":
                self.player.stop()
                puzzles.schedule(db.db(), c["puzzle_id"], False)
            else:
                analysis.schedule(db.db(), c["game_id"], c["ply"], False)
            self.session[1] += 1
        self.answered = True
        self.refresh(advance=True)
        if skipped:
            self.dataChanged.emit()

    def shutdown(self) -> None:
        if self.engine is not None:
            try:
                self.engine.quit()
            except Exception:
                pass
            self.engine = None
