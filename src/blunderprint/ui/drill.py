"""Drill: your own mistakes and the Lichess puzzles you missed, repeated on a spaced schedule
(1, 3, 7, 14, 30, 60 days)."""
from __future__ import annotations

import chess
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import analysis, coach, db, explain, human, lichess, plan, puzzles
from . import theme
from .board import BEST_ARROW, PLAYED_ARROW, Arrow, BoardWidget
from .charts import card
from .puzzle_player import PuzzlePlayer

PUZZLE_FILTER = "Missed Lichess puzzles"


class DrillTab(QWidget):
    openGame = Signal(int, int)
    dataChanged = Signal()
    askCoach = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = None
        self.maia: human.Maia | None = None
        self.level: int | None = None  # the Maia level of the solutions; None: Stockfish's first choice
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
        self.feedback.setTextFormat(Qt.TextFormat.RichText)
        self.feedback.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.feedback.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # The reasons can be long: they scroll inside the card, which takes the column's free height
        feedback_area = QScrollArea()
        feedback_area.setWidgetResizable(True)
        feedback_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        feedback_area.setMinimumHeight(90)
        feedback_area.setWidget(self.feedback)
        lay2.addWidget(self.prompt)
        lay2.addWidget(self.context)
        lay2.addWidget(feedback_area, 1)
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
        self.btn_coach = QPushButton("Ask the coach why")
        self.btn_coach.setToolTip("Opens a coach chat about this position: your move against Stockfish's.")
        self.btn_coach.clicked.connect(lambda: self.askCoach.emit(self._coach_question))
        self.btn_coach.hide()
        self._coach_question = ""
        for b in (self.btn_solution, self.btn_next, self.btn_game, self.btn_coach):
            buttons.addWidget(b)
        buttons.addStretch(1)
        lay2.addLayout(buttons)
        side.addWidget(c2, 1)

        c3, lay3 = card("How it works")
        self.how = QLabel()
        self.how.setWordWrap(True)
        self.how.setObjectName("muted")
        lay3.addWidget(self.how)
        side.addWidget(c3)
        root.addLayout(side, 2)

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
            q = """SELECT d.*, m.fen_before, m.san, m.uci, m.best_uci, m.best_san, m.best_line, m.reply_line,
                          m.eval_before, m.eval_after, m.judgement, COALESCE(m.user_category, m.category) AS cat, m.color,
                          g.date, g.opponent, g.white, g.black
                   FROM drill d JOIN moves m ON m.game_id = d.game_id AND m.ply = d.ply
                   JOIN games g ON g.id = d.game_id
                   WHERE g.user_color IS NOT NULL"""
            if self.level is not None:
                q += f" AND NOT {human.SET_ASIDE}"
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
        solution += ("Every answer says why, in chess terms: what your move attacks or leaves hanging, what the "
                     "opponent answers, and what that line wins or loses. ")
        self.how.setText("Every mistake and blunder from your analysed games becomes a card. " + solution
                         + "Every Lichess puzzle you miss in the Puzzles tab becomes a card too: solve the whole line "
                           "again. Solved cards come back after 1, 3, 7, 14, 30 and 60 days. Missed cards come back "
                           "tomorrow.")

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
        own = con.execute(f"SELECT COUNT(*) FROM drill d WHERE due <= ?{hide}", (db.today(),)).fetchone()[0]
        missed = puzzles.due_count(con)
        total = (con.execute(f"SELECT COUNT(*) FROM drill d WHERE 1{hide}").fetchone()[0]
                 + con.execute("SELECT COUNT(*) FROM puzzle_drill").fetchone()[0])
        due = f"{own + missed} due today" + (f" ({own} own mistakes, {missed} missed puzzles)" if missed else "")
        aside = human.set_aside_count(con) if self.level is not None else 0
        aside_text = f" · {aside} set aside (only an engine finds the fix)" if aside else ""
        self.counter.setText(f"{due} · {total} cards in total{aside_text} · this session: "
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
        self.btn_coach.hide()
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
        self.prompt.setText(f"{who} to move. Find a good move, better than the game's.")
        opp = c["opponent"] or f"{c['white']} – {c['black']}"
        self.context.setText(f"From your game vs {opp} ({c['date']}), move {c['ply'] // 2 + 1}. "
                             f"In the game you played {c['san']} ({c['judgement']}). Category: {c['cat']}.")
        if c.get("human_error"):
            self.feedback.setText(f"<span style='color:{theme.TEXT_2}'>{c['human_error']}</span>")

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
                                  f"{self._position(c, board)}{why}{hint}<br>Try again, or press Show solution.")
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
                    f"<br><b>Why {a.best_san}:</b> {solution}<br><b>In the game, {c['san']}:</b> {game}<br>")
            self._offer_coach(board, c["san"], a, game_move=True)
        else:
            html = (f"Solution: <b>{sol_san}</b>{who}. Line: {sol_line}<br>"
                    f"In the game, {c['san']} allowed: {c['reply_line'] or '–'}<br>")
        self._finish(False, html + "This card comes back tomorrow." + self._engine_note(c), None, None)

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
        if self.maia is not None:
            self.maia.quit()
            self.maia = None
