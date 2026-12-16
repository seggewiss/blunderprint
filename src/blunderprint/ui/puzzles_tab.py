"""Puzzles: Lichess puzzles by theme, played in the app. With a connected account they count on Lichess."""
from __future__ import annotations

import datetime as dt
import html
import time

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget

from .. import db, lichess, puzzles
from . import theme
from .board import BoardWidget
from .charts import card
from .puzzle_player import PuzzlePlayer
from .workers import run_call

LOW_WATER = 3          # fetch more when fewer puzzles than this are waiting
RATING_REFRESH_H = 6   # hours between reading the Lichess puzzle rating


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


class PuzzlesTab(QWidget):
    dataChanged = Signal()
    openSettings = Signal()
    sessionClosed = Signal(object)  # the puzzles.Session that just ended

    def __init__(self, parent=None):
        super().__init__(parent)
        self.session: puzzles.Session | None = None
        self.last_session: puzzles.Session | None = None
        self.queue: list[tuple[dict, str]] = []  # (puzzle, theme it was fetched for)
        self.current: tuple[dict, str] | None = None
        self.answered = False
        self._fetching = False
        self._fetch_gen = 0
        self._sending = False
        self._send_again = False
        self._current_attempt: int | None = None
        self._note = ""

        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(20)
        self.board = BoardWidget(interactive=False, follow_eboard=True)
        root.addWidget(self.board, 3)
        self.player = PuzzlePlayer(self.board, self)
        self.board.moveMade.connect(self.player.handle)
        self.player.feedback.connect(self._feedback)
        self.player.finished.connect(self._finished)

        side = QVBoxLayout()
        side.setSpacing(12)
        c, lay = card("Lichess puzzles")
        self.account = QLabel()
        self.account.setWordWrap(True)
        self.account.setTextFormat(Qt.RichText)
        self.account.setObjectName("muted")
        self.account.linkActivated.connect(lambda _l: self.openSettings.emit())
        lay.addWidget(self.account)
        self.theme_box = QComboBox()
        self.theme_box.setMaxVisibleItems(24)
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
        self.btn_end = QPushButton("End session")
        self.btn_end.clicked.connect(self.end_session)
        row.addWidget(self.btn_start)
        row.addWidget(self.btn_end)
        row.addStretch(1)
        lay.addLayout(row)
        side.addWidget(c)

        c2, lay2 = card()
        self.progress = QLabel("Choose a theme and press Start puzzles.")
        self.progress.setObjectName("h2")
        self.progress.setWordWrap(True)
        self.context = QLabel()
        self.context.setObjectName("muted")
        self.context.setWordWrap(True)
        self.prompt = QLabel()
        self.prompt.setWordWrap(True)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.RichText)
        self.feedback.setMinimumHeight(90)
        self.feedback.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        for w in (self.progress, self.context, self.prompt, self.feedback):
            lay2.addWidget(w)
        buttons = QHBoxLayout()
        self.btn_solution = QPushButton("Show solution")
        self.btn_solution.clicked.connect(self.player.show_solution)
        self.btn_next = QPushButton("Next puzzle (Enter)")
        self.btn_next.clicked.connect(self._next_clicked)
        self.btn_lichess = QPushButton("Open on Lichess")
        self.btn_lichess.clicked.connect(self._open_lichess)
        for b in (self.btn_solution, self.btn_next, self.btn_lichess):
            buttons.addWidget(b)
        buttons.addStretch(1)
        lay2.addLayout(buttons)
        self._next_keys = []
        for key in (Qt.Key_Return, Qt.Key_Enter):
            sc = QShortcut(QKeySequence(key), self, context=Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(self._next_clicked)
            sc.setEnabled(False)
            self._next_keys.append(sc)
        side.addWidget(c2)

        c3, lay3 = card("Last 30 days")
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.RichText)
        lay3.addWidget(self.summary)
        side.addWidget(c3)
        side.addStretch(1)
        root.addLayout(side, 2)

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
        playing = self.current is not None and not self.answered
        self.btn_solution.setEnabled(playing)
        self.btn_next.setEnabled(self.answered or (self.session is None and self.last_session is not None))
        self.btn_next.setObjectName("primary" if self.btn_next.isEnabled() else "")
        self.btn_next.style().unpolish(self.btn_next)
        self.btn_next.style().polish(self.btn_next)
        self.btn_lichess.setEnabled(self.current is not None and self.answered)
        self.btn_end.setEnabled(self.session is not None)
        for sc in self._next_keys:
            sc.setEnabled(self.btn_next.isEnabled())
        if self.btn_next.isEnabled():
            self.btn_next.setFocus()

    # ------------------------------------------------------------------ refresh
    def refresh(self) -> None:
        con = db.db()
        themes, why = puzzles.focus_themes(con)
        self.theme_box.setItemText(0, "This week's focus: " + ", ".join(lichess.theme_name(t) for t in themes))
        self.theme_box.setItemData(0, why, Qt.ToolTipRole)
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
        self.feedback.setText("")
        self.prompt.setText("")
        self.progress.setText("Loading puzzles from Lichess…")
        self._context()
        self._buttons()
        self._fetch()

    def _context(self) -> None:
        s = self.session
        if s is None:
            self.context.setText("")
            return
        names = ", ".join(lichess.theme_name(t) for t in s.themes)
        self.context.setText(f"{s.title}: {s.count} puzzles · {names} ({s.why}) · "
                             f"{self.difficulty.currentText().lower()}")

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
            else:
                self.progress.setText("No new puzzles")
                self.feedback.setText("Lichess sent only puzzles you've already played here. Choose another theme "
                                      "or difficulty and press Start puzzles.")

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
            self.progress.setText("Couldn't load puzzles")
            self.feedback.setText(f"<span style='color:{theme.SERIOUS}'>{_esc(msg)}</span><br>"
                                  "Press Start puzzles to try again.")

    def _next_clicked(self) -> None:
        if not self.btn_next.isEnabled():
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
        if not self.queue:
            self.current = None
            self.answered = False
            self.progress.setText("Loading puzzles from Lichess…")
            self.feedback.setText("")
            self._buttons()
            self._fetch()
            return
        self.current = self.queue.pop(0)
        self.answered = False
        self._current_attempt = None
        p, t = self.current
        self.player.load(p)
        self.progress.setText(f"Puzzle {len(s.done) + 1} of {s.count} · {lichess.theme_name(t)}")
        self.prompt.setText(f"{self.player.to_move} to move. Find the best move"
                            + (" after your opponent's move." if p["setup"] else "."))
        self.feedback.setText("")
        self._buttons()
        if len(self.queue) < LOW_WATER and s.count - len(s.done) - 1 > len(self.queue):
            self._fetch()

    def _feedback(self, text: str) -> None:
        self.feedback.setText(text)

    def _finished(self, clean: bool) -> None:
        s, cur = self.session, self.current
        if s is None or cur is None:
            return
        p, t = cur
        con = db.db()
        rated = lichess.connected(con) and self.rated.isChecked()
        self._current_attempt = puzzles.record(con, p["id"], t, clean, rated, self.player.seconds)
        s.done.append((p["id"], t, clean))
        self.answered = True
        themes = ", ".join(lichess.theme_name(x) for x in (p["themes"] or "").split()
                           if x not in ("short", "long", "veryLong", "oneMove"))
        if clean:
            head = f"<span style='color:{theme.GOOD_TEXT}'><b>Solved.</b></span>"
        else:
            head = (f"<span style='color:{theme.SERIOUS}'><b>Missed.</b></span> "
                    + (f"{self.feedback.text()}<br>" if "Solution:" in self.feedback.text() else "")
                    + "It comes back in the Drill tomorrow.")
        self._note = (f"{head}<br><span style='color:{theme.TEXT_2}'>Puzzle rating {p['rating'] or '?'}"
                      + (f" · {_esc(themes)}" if themes else "") + "</span>")
        self.feedback.setText(self._note + ("<br>Sending the result to Lichess…" if rated else ""))
        solved = sum(1 for d in s.done if d[2])
        self.progress.setText(f"Puzzle {len(s.done)} of {s.count} · {solved} solved so far")
        if len(s.done) >= s.count:
            self.btn_next.setText("Finish session (Enter)")
        else:
            self.btn_next.setText("Next puzzle (Enter)")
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
        self.progress.setText("Session done" if n >= s.count else "Session ended")
        if n:
            diffs = [r[0] for r in con.execute(
                f"SELECT rating_diff FROM puzzle_attempts WHERE rating_diff IS NOT NULL AND puzzle_id IN "
                f"({','.join('?' * n)}) AND source='new'", [d[0] for d in s.done])]
            change = f" Lichess rating {sum(diffs):+d}." if diffs else ""
            self.feedback.setText(f"<b>{n} puzzles, {solved} solved.</b>{change} {_esc(logged)}<br>"
                                  "Press Enter for the same again, or choose another theme above.")
        else:
            self.feedback.setText("")
        self.prompt.setText("")
        self.btn_next.setText(f"{s.count} more (Enter)")
        self._buttons()
        self.dataChanged.emit()

    def end_session(self) -> None:
        if self.session is not None:
            self._close_session()

    def _open_lichess(self) -> None:
        if self.current:
            QDesktopServices.openUrl(QUrl(self.current[0]["url"]))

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
                self.feedback.setText(self._note + f"<br>Lichess puzzle rating {row['rating_after']}"
                                      + (f" ({diff:+d})" if diff is not None else "") + ".")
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
            self.feedback.setText(self._note + f"<br><span style='color:{theme.SERIOUS}'>Not sent to Lichess: "
                                  f"{_esc(msg)}{note}</span>")
        self._account_text()

    def shutdown(self) -> None:
        """Log a session that's still running when the app closes."""
        if self.session is not None and self.session.done:
            self._close_session(quiet=True)
