"""Endgames: play basic endgames out against the Lichess tablebase, on screen or on the DGT Pegasus.

Every move of yours is checked: a move that turns a win into a draw (or a draw into a loss) stops the game
so you can take it back. The tablebase plays the other side with the longest resistance.
"""
from __future__ import annotations

import threading
import time

import chess
import chess.engine
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .. import analysis, db, endgames
from . import theme
from .board import BEST_ARROW, Arrow, BoardWidget
from .charts import card

REPLY_DELAY_MS = 450  # the opponent's move comes after a short pause, so you see your own move land


class _Bridge(QObject):
    done = Signal(int, object)  # token, (callback, result, error)


class EndgamesTab(QWidget):
    dataChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pos: endgames.Position | None = None
        self.game = chess.Board()
        self.state = "idle"  # idle | player | thinking | slip | over
        self.player_moves = 0
        self.clean = True
        self.slips = 0
        self.best: int | None = None  # fewest moves to mate from the start, when known
        self.offline = False
        self.engine = None
        self._engine_path: str | None = None
        self._engine_lock = threading.Lock()
        self._token = 0
        self._pending: endgames.Probe | None = None  # the probe of the position after a slip
        self._before: tuple[str, endgames.Probe] | None = None  # (fen, probe) of the position you move from
        self._note: str | None = None        # 'Faster: ...' for the move just played
        self._better: list = []              # moves that would have kept the result (after a slip)
        self._slip_html = ""
        self._slip_final = False             # the slip ended the game (stalemate...): no playing on
        self.session = [0, 0]  # attempts, successes
        self.session_start: float | None = None
        self._bridge = _Bridge(self)
        self._bridge.done.connect(self._async_done)

        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(20)
        self.board = BoardWidget(interactive=False, follow_eboard=True)
        self.board.ask_promotion = True
        self.board.moveMade.connect(self._player_move)
        root.addWidget(self.board, 3)

        side = QVBoxLayout()
        side.setSpacing(12)
        c, lay = card("Endgames")
        row = QHBoxLayout()
        self.topic = QComboBox()
        for t in endgames.TOPICS:
            self.topic.addItem(t.name, t.id)
        self.topic.currentIndexChanged.connect(self._topic_changed)
        self.position = QComboBox()
        self.position.setMinimumWidth(220)
        self.btn_start = QPushButton("Start")
        self.btn_start.setObjectName("primary")
        self.btn_start.clicked.connect(self._start_selected)
        row.addWidget(self.topic)
        row.addWidget(self.position, 1)
        row.addWidget(self.btn_start)
        lay.addLayout(row)
        self.topic_info = QLabel()
        self.topic_info.setObjectName("muted")
        self.topic_info.setWordWrap(True)
        lay.addWidget(self.topic_info)
        side.addWidget(c)

        cm, laym = card("The method")
        self.btn_method = QPushButton()
        self.btn_method.clicked.connect(lambda: self._show_method(not self.method.isVisible()))
        cm.head.addWidget(self.btn_method)
        self.method = QLabel()
        self.method.setWordWrap(True)
        self.method.setTextFormat(Qt.RichText)
        laym.addWidget(self.method)
        side.addWidget(cm)

        c2, lay2 = card()
        self.prompt = QLabel("Choose a topic and press Start.")
        self.prompt.setObjectName("h2")
        self.prompt.setWordWrap(True)
        self.lesson = QLabel()
        self.lesson.setWordWrap(True)
        self.setup = QLabel()
        self.setup.setObjectName("muted")
        self.setup.setWordWrap(True)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.RichText)
        self.feedback.setMinimumHeight(70)
        self.feedback.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        for w in (self.prompt, self.lesson, self.setup, self.feedback):
            lay2.addWidget(w)
        buttons = QHBoxLayout()
        self.btn_takeback = QPushButton("Take back")
        self.btn_takeback.clicked.connect(self._take_back)
        self.btn_playon = QPushButton("Play on")
        self.btn_playon.setToolTip("Keep playing from here (the attempt already counts as not clean).")
        self.btn_playon.clicked.connect(self._play_on)
        self.btn_hint = QPushButton("Hint")
        self.btn_hint.setToolTip("Shows the best move. The attempt then doesn't count as clean.")
        self.btn_hint.clicked.connect(self._hint)
        self.btn_giveup = QPushButton("Give up")
        self.btn_giveup.clicked.connect(self._give_up)
        self.btn_again = QPushButton("Again")
        self.btn_again.clicked.connect(self._again)
        self.btn_next = QPushButton("Next position")
        self.btn_next.clicked.connect(self._next_position)
        for b in (self.btn_takeback, self.btn_playon, self.btn_hint, self.btn_giveup, self.btn_again, self.btn_next):
            buttons.addWidget(b)
        buttons.addStretch(1)
        lay2.addLayout(buttons)
        side.addWidget(c2)

        c3, lay3 = card("Progress")
        self.progress = QLabel()
        self.progress.setWordWrap(True)
        self.progress.setTextFormat(Qt.RichText)
        lay3.addWidget(self.progress)
        srow = QHBoxLayout()
        self.session_label = QLabel()
        self.session_label.setObjectName("muted")
        self.btn_done = QPushButton("Done for today")
        self.btn_done.setToolTip("Ticks off today's Endgame task, or logs the minutes of this session.")
        self.btn_done.clicked.connect(self._done_for_today)
        srow.addWidget(self.session_label, 1)
        srow.addWidget(self.btn_done)
        lay3.addLayout(srow)
        side.addWidget(c3)

        c4, lay4 = card("How it works")
        how = QLabel(
            "The Lichess tablebase plays the other side perfectly and checks every move you make: a move that "
            "throws away a win (or a draw) stops the game, and you can take it back. Only the position is sent "
            "to Lichess. A topic is mastered after 3 clean successes in a row (no slip, hint or takeback); "
            "K+P vs K when each position is solved cleanly. Then its milestone is ticked off.<br><br>"
            "<b>With the Pegasus:</b> clear the board and put the pieces listed above on it; once fewer than "
            "13 squares differ, the lit squares show where pieces are missing or extra. Then play your moves "
            "on the board and copy the opponent's lit move. Castling: king first.")
        how.setWordWrap(True)
        how.setObjectName("muted")
        how.setTextFormat(Qt.RichText)
        lay4.addWidget(how)
        side.addWidget(c4)
        side.addStretch(1)
        holder = QWidget()
        holder.setLayout(side)
        scroll = QScrollArea()  # the method card can make the column taller than the window
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(holder)
        root.addWidget(scroll, 2)

        self._topic_changed()
        self._update_buttons()

    # ------------------------------------------------------------------ data
    def refresh(self) -> None:
        con = db.db()
        endgames.init(con)
        lines = []
        for t in endgames.TOPICS:
            done = endgames.mastered(con, t.id)
            mark = f"<span style='color:{theme.GOOD_TEXT}'>✓</span> " if done else ""
            lines.append(f"{mark}<b>{t.name}</b>: {endgames.progress_text(con, t.id)}")
        self.progress.setText("<br>".join(lines))
        a, s = self.session
        self.session_label.setText(f"This session: {s} of {a} solved" if a else "This session: nothing yet")
        self.btn_done.setEnabled(a > 0)

    def _topic_changed(self, _i=None) -> None:
        tid = self.topic.currentData()
        t = endgames.TOPIC[tid]
        self.position.clear()
        if t.random:
            self.position.addItem("A new random position each time", None)
        else:
            solved = endgames.solved_cleanly(db.db(), tid)
            for p in endgames.positions(tid):
                self.position.addItem(("✓ " if p.id in solved else "") + p.name, p.id)
        self.topic_info.setText(t.intro)
        self.method.setText(endgames.method_html(tid))
        self._show_method(not self._tried_today(tid))

    def _tried_today(self, topic: str) -> bool:
        con = db.db()
        endgames.init(con)
        return con.execute("SELECT 1 FROM endgame_attempts WHERE topic=? AND date=? LIMIT 1",
                           (topic, db.today())).fetchone() is not None

    def _show_method(self, show: bool) -> None:
        """Open before the first attempt of the topic each day, folded after that (the button opens it)."""
        self.method.setVisible(show)
        self.btn_method.setText("Hide" if show else "Show the method")

    def start_topic(self, topic: str | None = None) -> None:
        """Open a topic (default: the first one not mastered yet) and start its first open position."""
        con = db.db()
        endgames.init(con)
        topic = topic or endgames.next_topic(con)
        i = self.topic.findData(topic)
        if i >= 0:
            self.topic.setCurrentIndex(i)
        t = endgames.TOPIC[topic]
        if not t.random:
            solved = endgames.solved_cleanly(con, topic)
            for k, p in enumerate(endgames.positions(topic)):
                if p.id not in solved:
                    self.position.setCurrentIndex(k)
                    break
        self._start_selected()

    def _start_selected(self) -> None:
        tid = self.topic.currentData()
        if endgames.TOPIC[tid].random:
            self.start(endgames.random_position(tid))
        else:
            pid = self.position.currentData()
            if pid:
                self.start(endgames.POSITION[pid])

    # ------------------------------------------------------------------ an attempt
    def start(self, pos: endgames.Position) -> None:
        self._token += 1
        self.pos = pos
        self.game = chess.Board(pos.fen)
        self.player_moves = 0
        self.clean = True
        self.slips = 0
        self.best = None
        self._pending = None
        self._before = None
        self._note = None
        self._better = []
        self._slip_final = False
        if not self._tried_today(pos.topic):
            self._show_method(True)
        self._engine_path = analysis.find_engine(db.get("engine_path"))
        if self.session_start is None:
            self.session_start = time.monotonic()
        who = "White" if pos.player == chess.WHITE else "Black"
        if pos.goal == "win":
            goal = "mate the lone king" if pos.until == "mate" else "queen the pawn safely"
        else:
            goal = f"hold the draw ({endgames.HOLD_MOVES} moves)"
        self.prompt.setText(f"You play {who}: {goal}.")
        same = pos.lesson == endgames.TOPIC[pos.topic].intro  # random positions: the topic text is shown above
        self.lesson.setText(f"<b>{pos.name}.</b>" + ("" if same else f" {pos.lesson}"))
        self.setup.setText(f"Pieces: {endgames.describe_pieces(self.game)}. "
                           f"{'White' if self.game.turn == chess.WHITE else 'Black'} to move.")
        self.feedback.setText("")
        self.board.set_position(self.game, None, [], orientation=pos.player)
        if self.game.turn == pos.player:
            self._enter_player()
        else:
            self._set_state("thinking")
            self._opponent_turn(None)

    def _enter_player(self) -> None:
        """Your turn. The tablebase's view of every move from here is fetched now, so your move can be
        judged at once and compared with the best one."""
        self._set_state("player")
        board = self.game.copy()
        self._async(lambda: endgames.probe(board), lambda p, err: self._prefetched(board.fen(), p, err))

    def _prefetched(self, fen: str, p, err) -> None:
        if err is not None or p is None:
            return
        self._before = (fen, p)
        if self.player_moves == 0 and self.best is None and p.dtm and self.pos.until == "mate" \
                and self.pos.goal == "win":
            self.best = (p.dtm + 1) // 2
            if self.state == "player" and not self.feedback.text():
                self.feedback.setText(f"<span style='color:{theme.TEXT_2}'>With best play: mate in {self.best}.</span>")

    def _set_state(self, state: str) -> None:
        self.state = state
        self.board.interactive = state == "player"
        self._update_buttons()

    def _update_buttons(self) -> None:
        s = self.state
        has_pos = self.pos is not None
        self.btn_takeback.setVisible(s in ("player", "slip"))
        self.btn_takeback.setEnabled(s == "slip" or (s == "player" and self.player_moves > 0))
        self.btn_takeback.setObjectName("primary" if s == "slip" else "")
        self.btn_playon.setVisible(s == "slip" and not self._slip_final)
        self.btn_hint.setVisible(s == "player")
        self.btn_giveup.setVisible(s in ("player", "thinking", "slip"))
        self.btn_again.setVisible(s == "over")
        self.btn_next.setVisible(s == "over")
        self.btn_next.setObjectName("primary" if s == "over" else "")
        self.btn_again.setText("New position" if has_pos and endgames.TOPIC[self.pos.topic].random else "Again")
        for b in (self.btn_takeback, self.btn_next):
            b.style().unpolish(b)
            b.style().polish(b)

    def _player_move(self, move: chess.Move) -> None:
        if self.state != "player" or self.pos is None or self.game.turn != self.pos.player:
            return
        before = self.game.copy()
        pre = self._before[1] if self._before is not None and self._before[0] == before.fen() else None
        self._before = None
        self.game.push(move)
        self.player_moves += 1
        self.board.set_position(self.game, move, [])
        end = endgames.outcome(self.game, self.pos, self.player_moves, self._promoted())
        if end is not None and end[0] == "fail":  # a draw by the rules: take it back rather than lose the attempt
            self._slip(before, move, pre, why=end[1], final=True)
            return
        if end is not None:
            self._finish(*end)
            return
        info = pre.info(move) if pre is not None else None
        if info is not None and endgames.worse(info.result, self.pos.goal):
            self._slip(before, move, pre, res=info.result)
            return
        self._note = endgames.slow_note(pre, move) if pre is not None and self.pos.until == "mate" else None
        self._set_state("thinking")
        board = self.game.copy()
        self._async(lambda: endgames.probe(board), self._after_player)

    def _slip(self, before: chess.Board, move: chess.Move, pre, res: str | None = None, why: str | None = None,
              final: bool = False, after=None) -> None:
        """Your move gave away the result: stop, say why, and name the moves that would have kept it."""
        self.clean = False
        self.slips += 1
        self._pending = after
        self._slip_final = final
        self._better = []
        reason = why or endgames.slip_reason(before, move, self.pos.player)
        lost = "the win" if self.pos.goal == "win" else "the draw"
        html = f"<span style='color:{theme.SERIOUS}'><b>{before.san(move)} gives away {lost}.</b></span>"
        if reason:
            html += f" {reason}"
        if res is not None and not why:
            html += f" With best play it's now {'only a draw' if res == 'draw' else 'lost'}."
        self._slip_html = html
        self.board.set_position(self.game, move, [])
        self._set_state("slip")
        if pre is not None:
            self._show_better(pre)
        else:
            self.feedback.setText(html + " Looking up the better moves…")
            self._async(lambda: endgames.probe(before), lambda p, err: self._show_better(p) if err is None
                        else self.feedback.setText(self._slip_html + " Take it back and find a better move."))

    def _show_better(self, pre) -> None:
        if self.state != "slip":
            return
        self._better = pre.keeping(self.pos.goal) if pre is not None else []
        better = endgames.better_text(self._better)
        self.feedback.setText(self._slip_html + (f"<br><b>{better}</b> " if better else " ")
                              + "Take it back to see them on the board.")

    def _promoted(self) -> bool:
        return any(m.promotion for i, m in enumerate(self.game.move_stack)
                   if (chess.Board(self.pos.fen).turn == self.pos.player) == (i % 2 == 0))

    def _after_player(self, p, err) -> None:
        if err is not None or p is None or p.result is None:
            self._went_offline()
            self._opponent_turn(None)
            return
        self.offline = False
        res = endgames.result_for(self.pos.player, self.game, p)
        if endgames.worse(res, self.pos.goal):  # only when your turn's lookup hadn't come back yet
            before = self.game.copy()
            move = before.pop()
            self._slip(before, move, None, res=res, after=p)
            return
        text = self._still_text(res, p)
        if self._note:
            text += f"<br><span style='color:{theme.ACCENT}'>{self._note}</span>"
        self.feedback.setText(text)
        self._opponent_turn(p)

    def _still_text(self, res: str | None, p) -> str:
        if res == "win":
            if self.pos.until == "mate" and p.dtm:
                return f"<span style='color:{theme.GOOD_TEXT}'>Still winning</span>: mate in {(p.dtm + 1) // 2} " \
                       "with best play."
            return f"<span style='color:{theme.GOOD_TEXT}'>Still winning.</span>"
        if res == "draw":
            return f"<span style='color:{theme.GOOD_TEXT}'>Still a draw.</span> " \
                   f"Move {self.player_moves} of {endgames.HOLD_MOVES}."
        return ""

    def _went_offline(self) -> None:
        if not self.offline:
            self.offline = True
            self.feedback.setText(f"<span style='color:{theme.WARNING}'>The Lichess tablebase can't be reached.</span> "
                                  "Stockfish plays the other side; only the end of the game is judged.")

    def _opponent_turn(self, p) -> None:
        """Play the opponent's move: the tablebase's best (from probe p, or a new probe), else Stockfish's."""
        self._set_state("thinking")
        if p is not None and p.best is not None:
            QTimer.singleShot(REPLY_DELAY_MS, lambda t=self._token, m=p.best: t == self._token and self._reply(m))
            return
        board = self.game.copy()

        def find():
            try:
                q = endgames.probe(board)
                if q.best is not None:
                    return q.best, False
            except Exception:
                pass
            return self._engine_move(board), True

        def got(r, err):
            if err is not None or r is None:
                self.feedback.setText(f"<span style='color:{theme.CRITICAL}'>No opponent: {err}</span> "
                                      "(no tablebase connection and no engine, see Settings).")
                self._set_state("over")
                return
            move, via_engine = r
            if via_engine:
                self._went_offline()
            self._reply(move)

        self._async(find, got)

    def _engine_move(self, board: chess.Board) -> chess.Move:
        with self._engine_lock:
            if self.engine is None:
                path = self._engine_path  # looked up in the GUI thread: the database belongs to it
                if not path:
                    raise RuntimeError("no chess engine found")
                self.engine = analysis.open_engine(path)
            return self.engine.play(board, chess.engine.Limit(time=0.4)).move

    def _reply(self, move: chess.Move) -> None:
        if self.state != "thinking" or move not in self.game.legal_moves:
            return
        self.game.push(move)
        self.board.set_position(self.game, move, [])
        end = endgames.outcome(self.game, self.pos, self.player_moves, self._promoted())
        if end is not None:
            self._finish(*end)
            return
        self._enter_player()

    # ------------------------------------------------------------------ buttons
    def _take_back(self) -> None:
        arrows, text = [], "Taken back. Your move. (A takeback means this attempt isn't clean.)"
        if self.state == "slip":
            self.game.pop()
            self.player_moves -= 1
            arrows = [Arrow(m.move.from_square, m.move.to_square, BEST_ARROW) for m in self._better[:3]]
            if arrows:
                keep = "win" if self.pos.goal == "win" else "draw"
                text = f"Taken back. The green arrows show moves that keep the {keep}: " \
                       f"{endgames.better_text(self._better)[len('Better: '):]}"
            else:
                text = "Taken back. Your move."
        elif self.state == "player" and self.player_moves > 0:
            self.game.pop()
            if self.game.turn != self.pos.player:
                self.game.pop()
            self.player_moves -= 1
            self.clean = False
        else:
            return
        self._token += 1  # drop anything still on its way
        self._pending = None
        self._before = None
        last = self.game.peek() if self.game.move_stack else None
        self.board.set_position(self.game, last, arrows)
        self.feedback.setText(text)
        self._enter_player()

    def _play_on(self) -> None:
        if self.state != "slip":
            return
        p, self._pending = self._pending, None
        self.feedback.setText("Playing on. This attempt can still succeed, but not cleanly.")
        self._opponent_turn(p)

    def _hint(self) -> None:
        if self.state != "player":
            return
        self.clean = False
        board = self.game.copy()

        def find():
            try:
                q = endgames.probe(board)
                if q.best is not None:
                    return q.best
            except Exception:
                pass
            return self._engine_move(board)

        def got(move, err):
            if err is not None or move is None or self.state != "player":
                self.feedback.setText(f"No hint available: {err}")
                return
            last = self.game.peek() if self.game.move_stack else None
            self.board.set_position(self.game, last, [Arrow(move.from_square, move.to_square, BEST_ARROW)])
            self.feedback.setText(f"Hint: <b>{self.game.san(move)}</b>. (This attempt no longer counts as clean.)")

        self._async(find, got)

    def _give_up(self) -> None:
        if self.state in ("player", "thinking", "slip"):
            self._token += 1
            self._finish("fail", "Given up.")

    def _again(self) -> None:
        if self.pos is None:
            return
        if endgames.TOPIC[self.pos.topic].random:
            self.start(endgames.random_position(self.pos.topic))
        else:
            self.start(self.pos)

    def _next_position(self) -> None:
        if self.pos is None:
            self._start_selected()
            return
        con = db.db()
        if endgames.mastered(con, self.pos.topic):
            nxt = endgames.next_topic(con)
            if nxt != self.pos.topic or not endgames.TOPIC[nxt].random:
                self.start_topic(nxt)
                return
        if endgames.TOPIC[self.pos.topic].random:
            self.start(endgames.random_position(self.pos.topic))
            return
        ids = [p.id for p in endgames.positions(self.pos.topic)]
        solved = endgames.solved_cleanly(con, self.pos.topic)
        i = ids.index(self.pos.id)
        order = ids[i + 1:] + ids[:i + 1]
        nxt = next((pid for pid in order if pid not in solved), order[0])
        self.position.setCurrentIndex(ids.index(nxt))
        self.start(endgames.POSITION[nxt])

    def _done_for_today(self) -> None:
        a, s = self.session
        elapsed = (time.monotonic() - self.session_start) / 60 if self.session_start else 0
        msg = endgames.finish_session(db.db(), a, s, elapsed)
        self.session = [0, 0]
        self.session_start = None
        self.feedback.setText(msg)
        self.refresh()
        self.dataChanged.emit()

    # ------------------------------------------------------------------ the end
    def _finish(self, result: str, why: str) -> None:
        pos = self.pos
        success = result == "success"
        self._set_state("over")
        clean = success and self.clean
        moves = self.player_moves
        con = db.db()
        endgames.record(con, pos, pos.fen, success, clean, moves, self.best, why)
        self.session[0] += 1
        if success:
            self.session[1] += 1
        if success:
            colour = theme.GOOD_TEXT
            head = "Solved cleanly." if clean else "Solved, but not cleanly."
        else:
            colour = theme.SERIOUS
            head = "Not this time."
        html = f"<span style='color:{colour}'><b>{head}</b></span> {why}"
        if success and pos.until == "mate" and pos.goal == "win":
            html += f" You needed {moves} move{'s' if moves != 1 else ''}"
            html += f" (best possible: {self.best})." if self.best else "."
        if self.slips:
            html += f" Slips: {self.slips}."
        if endgames.TOPIC[pos.topic].random:
            s = endgames.streak(con, pos.topic)
            html += f"<br><span style='color:{theme.TEXT_2}'>{endgames.TOPIC[pos.topic].name}: " \
                    f"{min(s, endgames.MASTERY)} of {endgames.MASTERY} clean in a row.</span>"
        ticked = endgames.tick_milestone(con, pos.topic)
        if ticked:
            html += f"<br><span style='color:{theme.GOOD_TEXT}'><b>Milestone reached:</b> {ticked}</span>"
        elif endgames.mastered(con, pos.topic):
            html += f"<br><span style='color:{theme.GOOD_TEXT}'>{endgames.TOPIC[pos.topic].name} is mastered.</span>"
        self.feedback.setText(html)
        self._topic_changed_keep()
        self.refresh()
        self.dataChanged.emit()

    def _topic_changed_keep(self) -> None:
        """Refresh the ✓ marks in the position list without changing the selection."""
        i = self.position.currentIndex()
        self.topic.blockSignals(True)
        self._topic_changed()
        self.topic.blockSignals(False)
        if 0 <= i < self.position.count():
            self.position.setCurrentIndex(i)

    # ------------------------------------------------------------------ background work
    def _async(self, fn, callback) -> None:
        token = self._token

        def run():
            try:
                r, e = fn(), None
            except Exception as exc:  # shown to the player by the callback
                r, e = None, exc
            try:
                self._bridge.done.emit(token, (callback, r, e))
            except RuntimeError:  # the app is closing
                pass
        threading.Thread(target=run, name="endgame", daemon=True).start()

    def _async_done(self, token: int, payload) -> None:
        if token != self._token:
            return
        callback, r, e = payload
        callback(r, e)

    def shutdown(self) -> None:
        self._token += 1
        with self._engine_lock:
            if self.engine is not None:
                try:
                    self.engine.quit()
                except Exception:
                    pass
                self.engine = None
