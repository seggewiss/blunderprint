"""Puzzles: Lichess puzzles by theme, played in the app. With a connected account they count on Lichess.

While you play, the panel says only whose turn it is and the last move: no theme. One try: the first wrong move ends
the puzzle, and so does Skip. Then it locks with its theme and, after a miss, the solution: a green arrow, its point
and the puzzle's line to play through (← →). Next puzzle and Export PGN follow."""
from __future__ import annotations

import datetime as dt
import html
import time

import chess
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import db, explain, export, lichess, puzzles
from . import theme
from .board import PLAYED_ARROW, BoardWidget
from .charts import card
from .export_dialog import export_position
from .puzzle_player import PuzzlePlayer
from .solution import move_arrows
from .turn_line import SIDE_WIDTH, ResultBox, TurnLine, last_move_text
from .workers import run_call

LOW_WATER = 3          # fetch more when fewer puzzles than this are waiting
RATING_REFRESH_H = 6   # hours between reading the Lichess puzzle rating
EXPORT_TIP = ("Copy or save the position as PGN, with your moves and the solution, for Fritz or another chess program "
              "(Ctrl C copies it)")


def _download(themes: list[str], difficulty: str, per_theme: int, tok: str):
    """Worker thread: one request per theme, one at a time."""
    out, glicko = [], None
    for t in themes:
        got, g = lichess.fetch(t, difficulty, per_theme, tok)
        out.append((t, got))
        glicko = g or glicko
    return out, glicko


def _upload(groups: list[tuple[str, list]], tok: str):
    """Worker thread: send results per theme. groups: [(angle, [(attempt id, puzzle id, win), ...])]"""
    results = []
    for angle, items in groups:
        diffs, glicko = lichess.submit(angle, [(pid, win) for _aid, pid, win in items], tok)
        results.append(([aid for aid, _pid, _win in items], diffs, glicko))
    return results


def _esc(text) -> str:
    return html.escape(str(text or ""))


def _signed(n: int) -> str:
    """'+12' or '−7', with a real minus sign."""
    return f"{n:+d}".replace("-", "−")


class PuzzlesTab(QWidget):
    dataChanged = Signal()
    openSettings = Signal()
    sessionClosed = Signal(object)  # the puzzles.Session that just ended
    notice = Signal(str, str)       # toast text, and a saved file the toast offers to open ('' for none)
    focusRequested = Signal()       # the session bar's Focus mode / Show the menu

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session: puzzles.Session | None = None
        self.last_session: puzzles.Session | None = None
        self.queue: list[tuple[dict, str]] = []  # (puzzle, theme it was fetched for)
        self.current: tuple[dict, str] | None = None
        self.answered = False  # the puzzle is locked: solved or missed
        self._fetching = False
        self._fetch_gen = 0
        self._sending = False
        self._send_again = False
        self._current_attempt: int | None = None
        self._rating_text = ""  # 'Puzzle rating 1450', beside the theme on the locked puzzle
        self._outcome = "missed"  # 'solved', 'missed' or 'skipped'
        self._start: chess.Board | None = None
        self._tried: list[chess.Move] = []
        self._sol: tuple[list[chess.Move], str, int] = ([], "", 0)  # the solution, its reason, where it branches

        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(24)
        self.board = BoardWidget(interactive=False, follow_eboard=True)
        root.addWidget(self.board, 1)
        self.player = PuzzlePlayer(self.board, self)
        self.board.moveMade.connect(self.player.handle)
        self.player.feedback.connect(self._say)
        self.player.turn.connect(self._turn)
        self.player.finished.connect(self._finished)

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
        self.btn_end = QPushButton("End session")
        self.btn_end.setObjectName("ghost")
        self.btn_end.clicked.connect(self.end_session)
        sb.addWidget(self.session_label, 1)
        sb.addWidget(self.focus_btn)
        sb.addWidget(self.btn_end)
        self.session_bar.hide()
        side.addWidget(self.session_bar)

        c, lay = card("Lichess puzzles")
        self.setup_card = c
        self.account = QLabel()
        self.account.setWordWrap(True)
        self.account.setTextFormat(Qt.TextFormat.RichText)
        self.account.setObjectName("muted")
        self.account.linkActivated.connect(lambda _l: self.openSettings.emit())
        lay.addWidget(self.account)
        self.theme_box = QComboBox()
        self.theme_box.setMaxVisibleItems(24)
        self.theme_box.setMinimumContentsLength(16)
        self.theme_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        lay.addWidget(self.theme_box)
        row = QHBoxLayout()
        self.difficulty = QComboBox()
        self.difficulty.addItems([d.capitalize() for d in lichess.DIFFICULTIES])
        self.difficulty.setToolTip("Relative to your Lichess puzzle rating (to 1500 when you aren't connected).")
        self.difficulty.currentIndexChanged.connect(
            lambda i: db.put("puzzle_difficulty", lichess.DIFFICULTIES[i]))
        self.count = QSpinBox()
        self.count.setRange(1, 100)
        self.count.setValue(10)
        self.count.setSuffix(" puzzles")
        self.rated = QCheckBox("Rated")
        self.rated.setToolTip("Rated puzzles count on your Lichess puzzle rating.")
        self.rated.toggled.connect(lambda on: (db.put("puzzle_rated", "1" if on else "0"), self._account_text()))
        row.addWidget(self.difficulty)
        row.addWidget(self.count)
        row.addWidget(self.rated)
        row.addStretch(1)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.btn_start = QPushButton("Start puzzles")
        self.btn_start.setObjectName("primary")
        self.btn_start.clicked.connect(self.start_from_controls)
        row.addWidget(self.btn_start)
        row.addStretch(1)
        lay.addLayout(row)
        side.addWidget(c)

        c2, lay2 = card()
        lay2.setContentsMargins(20, 20, 20, 18)
        lay2.setSpacing(16)
        self.progress = QLabel("Choose a theme and press Start puzzles.")
        self.progress.setObjectName("h2")
        self.progress.setWordWrap(True)
        self.turn = TurnLine()
        self.turn.hide()
        self.result = ResultBox(self.board, steps_below=True)
        self.result.hide()
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.TextFormat.RichText)
        self.feedback.hide()
        for w in (self.progress, self.turn, self.result, self.feedback):
            lay2.addWidget(w)
        lay2.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.btn_skip = QPushButton("Skip")
        self.btn_skip.setToolTip("A skipped puzzle counts as missed, on Lichess too when it's rated.")
        self.btn_skip.clicked.connect(self.skip)
        self.skip_note = QLabel("One wrong move ends the puzzle, and so does Skip.")
        self.skip_note.setObjectName("muted")
        self.skip_note.setWordWrap(True)
        self.btn_next = QPushButton("Next puzzle (Enter)")
        self.btn_next.setObjectName("primary")
        self.btn_next.setMinimumHeight(44)
        self.btn_next.clicked.connect(self._next_clicked)
        self.btn_export = QPushButton("Export PGN…")
        self.btn_export.setToolTip(EXPORT_TIP)
        self.btn_export.setMinimumHeight(44)
        self.btn_export.clicked.connect(self.export_pgn)
        buttons.addWidget(self.btn_skip)
        buttons.addWidget(self.btn_next)
        buttons.addWidget(self.btn_export)
        buttons.addWidget(self.skip_note, 1)
        lay2.addLayout(buttons)
        self._next_keys = []
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            sc = QShortcut(QKeySequence(key), self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(self._next_clicked)
            sc.setEnabled(False)
            self._next_keys.append(sc)
        self._line_keys = []  # ← →: the solution's line, once the puzzle is locked
        for key, delta in ((Qt.Key.Key_Left, -1), (Qt.Key.Key_Right, 1)):
            sc = QShortcut(QKeySequence(key), self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(lambda d=delta: self.result.solution.step(d))
            sc.setEnabled(False)
            self._line_keys.append(sc)
        self._copy_key = QShortcut(QKeySequence(QKeySequence.StandardKey.Copy), self)
        self._copy_key.activated.connect(self.copy_pgn)
        self._copy_key.setEnabled(False)
        side.addWidget(c2)

        c3, lay3 = card("Last 30 days")
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.RichText)
        lay3.addWidget(self.summary)
        side.addWidget(c3)
        side.addStretch(1)
        root.addWidget(side_box)

        self._fill_themes()
        self._load_controls()
        self._buttons()

    # ------------------------------------------------------------------ controls
    def _fill_themes(self) -> None:
        box = self.theme_box
        box.clear()
        box.addItem("This week's focus", None)
        group = None
        for g, key, name in lichess.THEMES:
            if g != group:
                group = g
                box.addItem(f"— {g} —", "")
                box.model().item(box.count() - 1).setEnabled(False)
            box.addItem(name, key)

    def _load_controls(self) -> None:
        diff = db.get("puzzle_difficulty") or "normal"
        self.difficulty.blockSignals(True)
        self.difficulty.setCurrentIndex(lichess.DIFFICULTIES.index(diff) if diff in lichess.DIFFICULTIES else 2)
        self.difficulty.blockSignals(False)
        self.rated.blockSignals(True)
        self.rated.setChecked(db.get("puzzle_rated") != "0")
        self.rated.blockSignals(False)

    def _buttons(self) -> None:
        """Skip while you play; once the puzzle locks, Next puzzle (Enter) and Export PGN…. The setup card folds into
        the session bar while there's a puzzle to play."""
        s = self.session
        playing = s is not None and self.current is not None and not self.answered
        locked = self.current is not None and self.answered
        can_next = self.answered or (s is None and self.last_session is not None)
        self.btn_skip.setVisible(playing)
        self.skip_note.setVisible(playing)
        self.btn_next.setVisible(can_next)
        self.btn_export.setVisible(locked)
        self.btn_end.setEnabled(s is not None)
        nothing_to_play = self.current is None and not self.answered and not self._fetching
        self.session_bar.setVisible(s is not None)
        self.setup_card.setVisible(s is None or nothing_to_play)
        for sc in self._next_keys:
            sc.setEnabled(can_next)
        for sc in self._line_keys:
            sc.setEnabled(locked)
        self._copy_key.setEnabled(locked)
        if can_next:
            self.btn_next.setFocus()
        self._session_text()

    def _session_text(self) -> None:
        s = self.session
        if s is None:
            return
        solved = sum(1 for d in s.done if d[2])
        if self.answered:
            self.session_label.setText(f"{s.title} · {len(s.done)} of {s.count} done · {solved} solved")
        else:
            n = min(len(s.done) + 1, s.count)
            self.session_label.setText(f"{s.title} · puzzle {n} of {s.count} · {solved} solved")

    def _heading(self, text: str, small: bool = False) -> None:
        """'Puzzle 3 of 10' small and muted; messages such as 'Session done' as a heading."""
        self.progress.setText(text)
        self.progress.setObjectName("muted" if small else "h2")
        self.progress.style().unpolish(self.progress)
        self.progress.style().polish(self.progress)

    def _say(self, text: str) -> None:
        self.feedback.setText(text)
        self.feedback.setVisible(bool(text))

    def _clear_board_panel(self) -> None:
        self.turn.hide()
        self.result.hide()
        self._say("")

    # ------------------------------------------------------------------ refresh
    def refresh(self) -> None:
        con = db.db()
        themes, why = puzzles.focus_themes(con)
        self.theme_box.setItemText(0, "This week's focus: " + ", ".join(lichess.theme_name(t) for t in themes))
        self.theme_box.setItemData(0, why, Qt.ItemDataRole.ToolTipRole)
        self._account_text()
        self._summary()
        self._maybe_read_rating()

    def _account_text(self, extra: str = "") -> None:
        con = db.db()
        on = lichess.connected(con)
        self.rated.blockSignals(True)  # unrated while not connected; the stored choice comes back with the account
        self.rated.setChecked(on and db.get("puzzle_rated", con) != "0")
        self.rated.blockSignals(False)
        if on:
            name = lichess.account_name(con) or "your account"
            rating = db.get("lichess_puzzle_rating", con)
            text = f"Connected to Lichess as <b>{_esc(name)}</b>"
            if rating:
                text += f" · puzzle rating <b>{_esc(rating)}</b>"
            text += (". Rated puzzles count on Lichess." if self.rated.isChecked()
                     else ". Rated is off: results stay in this app.")
            self.rated.setEnabled(True)
        else:
            text = ("Not connected: results stay in this app. <a href='settings' style='color:#6aabf1'>Connect your "
                    "Lichess account</a> so they count on your Lichess puzzle rating.")
            self.rated.setEnabled(False)
        if extra:
            text += f"<br><span style='color:{theme.SERIOUS}'>{_esc(extra)}</span>"
        self.account.setText(text)

    def _maybe_read_rating(self) -> None:
        con = db.db()
        if not lichess.connected(con):
            return
        last = db.get("lichess_checked", con)
        try:
            fresh = last and dt.datetime.now() - dt.datetime.fromisoformat(last) < dt.timedelta(hours=RATING_REFRESH_H)
        except ValueError:
            fresh = False
        if fresh and db.get("lichess_puzzle_rating", con):
            return
        db.put("lichess_checked", dt.datetime.now().isoformat(timespec="seconds"), con)
        run_call(self, lichess.account, lichess.token(con), on_done=self._got_account, on_failed=self._account_failed)

    def _got_account(self, acc: dict) -> None:
        rating = lichess.puzzle_rating(acc)
        if rating:
            db.put("lichess_puzzle_rating", str(int(rating)))
        self._account_text()

    def _account_failed(self, msg: str, kind: str) -> None:
        if kind == "auth":
            lichess.forget()
            self.dataChanged.emit()
        self._account_text(msg if kind == "auth" else "")

    def _summary(self) -> None:
        con = db.db()
        s = puzzles.summary(con, 30)
        due = puzzles.due_count(con)
        if not s["n"]:
            text = "No puzzles played in the app yet."
        else:
            text = (f"<b>{s['n']}</b> puzzles on {s['days_played']} day{'s' if s['days_played'] != 1 else ''}, "
                    f"<b>{round(100 * s['solved'] / s['n'])}%</b> solved"
                    + (f", {s['avg_seconds']} s each on average" if s["avg_seconds"] else "")
                    + (f", average puzzle rating {s['avg_rating']}" if s["avg_rating"] else "") + ".")
            if s["rating_first"] and s["rating_last"]:
                diff = s["rating_last"] - s["rating_first"]
                text += f" Lichess rating {s['rating_first']} → {s['rating_last']} ({diff:+d})."
            rows = [(t, n, w) for t, (n, w) in s["themes"] if n >= 2][:8]
            if rows:
                text += "<br><br>" + "<br>".join(
                    f"{_esc(lichess.theme_name(t))}: {w} of {n} "
                    f"<span style='color:{theme.GOOD_TEXT if w / n >= 0.7 else theme.SERIOUS if w / n < 0.5 else theme.TEXT_2}'>"
                    f"({round(100 * w / n)}%)</span>" for t, n, w in rows)
        if due:
            text += f"<br><br>{due} missed puzzle{'s' if due != 1 else ''} due in the Drill."
        self.summary.setText(text)

    # ------------------------------------------------------------------ sessions
    def start_from_controls(self) -> None:
        key = self.theme_box.currentData()
        if key is None:
            themes, why = puzzles.focus_themes(db.db())
        else:
            themes, why = [key or "mix"], "chosen here"
        self.start_session(puzzles.Session(themes=themes, count=self.count.value(), why=why))

    def start_session(self, session: puzzles.Session) -> None:
        if self.session is not None and self.session.done:
            self._close_session(quiet=True)
        self.session = session
        self.last_session = session
        session.started = time.monotonic()
        self.count.setValue(session.count)
        if session.themes == puzzles.focus_themes(db.db())[0]:  # show where the session's themes come from
            self.theme_box.setCurrentIndex(0)
        elif len(session.themes) == 1 and self.theme_box.findData(session.themes[0]) >= 0:
            self.theme_box.setCurrentIndex(self.theme_box.findData(session.themes[0]))
        self.queue.clear()
        self.current = None
        self.answered = False
        self.player.stop()
        self._fetch_gen += 1
        self._fetching = False
        self._clear_board_panel()
        self._heading("Loading puzzles from Lichess…")
        self._fetch()
        self._buttons()

    def _fetch(self) -> None:
        s = self.session
        if s is None or self._fetching:
            return
        self._fetching = True
        con = db.db()
        remaining = max(1, s.count - len(s.done) - len(self.queue))
        per = puzzles.per_theme_batch(remaining, len(s.themes))
        gen = self._fetch_gen
        run_call(self, _download, list(s.themes), lichess.DIFFICULTIES[self.difficulty.currentIndex()], per,
                 lichess.token(con),
                 on_done=lambda res: self._fetched(res, gen),
                 on_failed=lambda msg, kind: self._fetch_failed(msg, kind, gen))

    def _fetched(self, result, gen: int) -> None:
        if gen != self._fetch_gen:
            return  # from a session that was replaced
        self._fetching = False
        per_theme, glicko = result
        con = db.db()
        if glicko and glicko.get("rating") and lichess.connected(con):
            db.put("lichess_puzzle_rating", str(int(glicko["rating"])), con)
            self._account_text()
        have = puzzles.seen_ids(con) | {p["id"] for p, _t in self.queue}
        if self.current:
            have.add(self.current[0]["id"])
        lists = []
        for t, got in per_theme:
            fresh = []
            for p in got:
                if p["id"] in have:
                    continue
                have.add(p["id"])
                puzzles.store(con, p)
                fresh.append((p, t))
            lists.append(fresh)
        added = 0
        while any(lists):  # take turns between the themes
            for lst in lists:
                if lst:
                    self.queue.append(lst.pop(0))
                    added += 1
        if self.current is None and not self.answered:
            if added:
                self._next_puzzle()
                return
            self._heading("No new puzzles")
            self._say("Lichess sent only puzzles you've already played here. Choose another theme or difficulty and "
                      "press Start puzzles.")
        self._buttons()

    def _fetch_failed(self, msg: str, kind: str, gen: int) -> None:
        if gen != self._fetch_gen:
            return
        self._fetching = False
        if kind == "auth":
            lichess.forget()
            self._account_text(msg)
            self.dataChanged.emit()
            self._fetch()  # carry on without the account
            return
        if self.current is None and not self.answered:
            self._heading("Couldn't load puzzles")
            self._say(f"<span style='color:{theme.SERIOUS}'>{_esc(msg)}</span><br>Press Start puzzles to try again.")
        self._buttons()

    def _next_clicked(self) -> None:
        if not self.btn_next.isVisible() or not self.btn_next.isEnabled():
            return
        if self.session is None:
            if self.last_session is not None:  # after a finished session: the same again
                last = self.last_session
                self.start_session(puzzles.Session(themes=list(last.themes), count=last.count, why=last.why))
            return
        self._next_puzzle()

    def _next_puzzle(self) -> None:
        s = self.session
        if s is None:
            return
        if len(s.done) >= s.count:
            self._close_session()
            return
        self._clear_board_panel()
        self._start, self._tried, self._outcome, self._sol = None, [], "missed", ([], "", 0)
        if not self.queue:
            self.current = None
            self.answered = False
            self.player.stop()
            self._heading("Loading puzzles from Lichess…")
            self._fetch()
            self._buttons()
            return
        self.current = self.queue.pop(0)
        self.answered = False
        self._current_attempt = None
        p, _t = self.current
        self._heading(f"Puzzle {len(s.done) + 1} of {s.count}", small=True)
        self.turn.show()
        self.player.load(p)
        if self.player.waiting and self.player.solver is not None:
            self.turn.set_waiting(not self.player.solver.player)
        self._buttons()
        if len(self.queue) < LOW_WATER and s.count - len(s.done) - 1 > len(self.queue):
            self._fetch()

    def _turn(self) -> None:
        """Your move: after the opponent's first move, or after its answer to a right move."""
        s = self.player.solver
        if self.current is None or self.answered or s is None:
            return
        self.turn.set_turn(s.board.turn, last_move_text(s.board))

    # ------------------------------------------------------------------ the one try
    def _record(self, clean: bool) -> bool:
        """Log the result (a miss goes to the Drill). True when it's rated, so it goes to Lichess."""
        s, cur = self.session, self.current
        if s is None or cur is None:
            return False
        p, t = cur
        con = db.db()
        rated = lichess.connected(con) and self.rated.isChecked()
        self._current_attempt = puzzles.record(con, p["id"], t, clean, rated, self.player.seconds)
        s.done.append((p["id"], t, clean))
        return rated

    def _finished(self, clean: bool) -> None:
        s, cur, solver = self.session, self.current, self.player.solver
        if s is None or cur is None or self.answered or solver is None:
            return
        self._lock("solved" if clean else "missed", self._record(clean))

    def skip(self) -> None:
        """Skip counts as missed (on Lichess too when it's rated). The puzzle locks and shows the solution."""
        s, cur, solver = self.session, self.current, self.player.solver
        if s is None or cur is None or self.answered:
            return
        self.player.stop()
        if solver is not None and not solver.done and solver.board.turn != solver.player:
            # the opponent's move still to come (the first one, or an answer): play it, so the solution starts at yours
            move = solver.reply()
            self.board.set_position(solver.board, move, [])
        self._lock("skipped", self._record(False))

    def _lock(self, outcome: str, rated: bool) -> None:
        """The puzzle is over (outcome: 'solved', 'missed' or 'skipped'): lock it with its theme, and after a miss
        the solution from where you went wrong."""
        s, cur, solver = self.session, self.current, self.player.solver
        if s is None or cur is None:
            return
        p, t = cur
        self.answered = True
        self._outcome = outcome
        self._start = self.player.start()
        self._tried = self.player.tried()
        wrong = self.player.wrong
        if outcome == "missed" and solver is not None and wrong is not None:
            move = export.move_label(solver.board, wrong)
        elif outcome == "solved" and self._tried:
            move = export.move_label(self._start, self._tried[0])
        else:
            move = ""
        self.turn.hide()
        self._say("")
        note = {"missed": "Lichess counts any other move as a miss. It comes back in the Drill tomorrow.",
                "skipped": "Counted as missed. It comes back in the Drill tomorrow."}.get(outcome, "")
        self.result.show_result(outcome, move, note)
        if outcome != "solved" and solver is not None and not solver.done:
            line = solver.moves[solver.i:]
            reason = explain.puzzle_reason(solver.board, line)
            self._sol = (line, reason, len(self._tried) - (1 if wrong is not None else 0))
            self.result.solution.show_line(solver.board, f"The solution: {export.move_label(solver.board, line[0])}",
                                           reason, line, move_arrows(wrong, line[0], PLAYED_ARROW))
        self._rating_text = f"Puzzle rating {p['rating'] or '?'}"
        self.result.set_category(puzzles.category(p["themes"], t),
                                 self._rating_text + (" · sending to Lichess…" if rated else ""))
        self.result.set_grade("")
        self.result.show()
        self._heading(f"Puzzle {len(s.done)} of {s.count}", small=True)
        self.btn_next.setText("Finish session (Enter)" if len(s.done) >= s.count else "Next puzzle (Enter)")
        self._buttons()
        if rated:
            self._send()
        self._summary()
        self.dataChanged.emit()

    def _close_session(self, quiet: bool = False) -> None:
        s = self.session
        if s is None:
            return
        con = db.db()
        minutes = (time.monotonic() - s.started) / 60 if s.started else 0
        logged = puzzles.finish_session(con, s, minutes)
        n, solved = len(s.done), sum(1 for d in s.done if d[2])
        self.session = None
        self.player.stop()
        self._fetch_gen += 1
        self._fetching = False
        self.queue.clear()
        self.sessionClosed.emit(s)
        if quiet:
            return
        self.current = None
        self.answered = False
        self._clear_board_panel()
        self._heading("Session done" if n >= s.count else "Session ended")
        if n:
            diffs = [r[0] for r in con.execute(
                f"SELECT rating_diff FROM puzzle_attempts WHERE rating_diff IS NOT NULL AND puzzle_id IN "
                f"({','.join('?' * n)}) AND source='new'", [d[0] for d in s.done])]
            change = f" Lichess rating {sum(diffs):+d}." if diffs else ""
            self._say(f"<b>{n} puzzles, {solved} solved.</b>{change} {_esc(logged)}<br>"
                      "Press Enter for the same again, or choose another theme above.")
        self.btn_next.setText(f"{s.count} more (Enter)")
        self._buttons()
        self.dataChanged.emit()

    def end_session(self) -> None:
        if self.session is not None:
            self._close_session()

    def set_focus(self, on: bool) -> None:
        """The session bar's button follows focus mode: it turns it on, or brings the menu back."""
        self.focus_btn.setText("Show the menu" if on else "Focus mode")
        self.focus_btn.setToolTip(("Bring back the menu" if on else "Hide the menu") + " (Ctrl .)")

    # ------------------------------------------------------------------ Export PGN
    def _pgn(self) -> tuple[str, str]:
        """The locked puzzle as PGN, and a file name for it; nothing before it locks."""
        if self.current is None or not self.answered or self._start is None:
            return "", ""
        p, t = self.current
        line, reason, at = self._sol
        text = export.puzzle_pgn(self._start, self._tried, self._outcome, p["id"], p.get("url"), p.get("rating"),
                                 puzzles.category(p.get("themes"), t), solution=line, solution_at=at,
                                 solution_text=reason)
        return text, export.puzzle_file_name(p["id"])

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

    # ------------------------------------------------------------------ results to Lichess
    def _send(self) -> None:
        if self._sending:
            self._send_again = True
            return
        con = db.db()
        rows = puzzles.unsent(con)
        tok = lichess.token(con)
        if not rows or not tok:
            return
        groups: dict[str, list] = {}
        for r in rows:
            groups.setdefault(r["angle"] or "mix", []).append((r["id"], r["puzzle_id"], bool(r["win"])))
        self._sending = True
        self._send_again = False
        run_call(self, _upload, list(groups.items()), tok, on_done=self._sent, on_failed=self._send_failed)

    def _sent(self, results) -> None:
        self._sending = False
        con = db.db()
        for ids, diffs, glicko in results:
            rating = int(glicko["rating"]) if glicko and glicko.get("rating") else None
            puzzles.mark_sent(con, ids, diffs, rating)
        if self._current_attempt is not None and self.answered:
            row = con.execute("SELECT rating_diff, rating_after FROM puzzle_attempts WHERE id=?",
                              (self._current_attempt,)).fetchone()
            if row and row["rating_after"]:
                diff = row["rating_diff"]
                self.result.set_detail(f"{self._rating_text} · sent to Lichess: your rating {row['rating_after']}"
                                       + (f" ({_signed(diff)})" if diff is not None else ""))
        self._account_text()
        self._summary()
        if self._send_again:
            self._send()

    def _send_failed(self, msg: str, kind: str) -> None:
        self._sending = False
        con = db.db()
        if kind == "refused":
            puzzles.mark_local(con, [r["id"] for r in puzzles.unsent(con)])
        elif kind == "auth":
            lichess.forget(con)
            self.dataChanged.emit()
        note = "" if kind == "refused" else " It will be sent with the next result."
        if self.answered and self._current_attempt is not None:
            self.result.set_detail(f"{self._rating_text} · not sent to Lichess: {msg}{note}")
        self._account_text()

    def shutdown(self) -> None:
        """Log a session that's still running when the app closes."""
        if self.session is not None and self.session.done:
            self._close_session(quiet=True)
