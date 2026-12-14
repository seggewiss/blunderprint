"""Coach: the AI weekly review (with one-click plan changes) and a chat with the coach."""
from __future__ import annotations

import json
import time

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import coach, db, plan
from . import theme
from .charts import card

LINK = "#6aabf1"
VERDICT_STYLE = {
    "buy now": f"background: #24456b; color: {theme.TEXT};",
    "later": f"background: {theme.SURFACE_2}; color: {theme.TEXT_2};",
    "already owned": f"background: #173a22; color: {theme.GOOD_TEXT};",
}


class CoachWorker(QThread):
    """Runs one coach call off the GUI thread and streams its progress."""
    thinking = Signal(str)
    text = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, job, parent=None):
        super().__init__(parent)
        self._job = job
        self._stop = False
        self.started_at = time.time()

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        try:
            result = self._job(self.thinking.emit, self.text.emit, lambda: self._stop)
        except coach.Cancelled:
            return
        except coach.Refused as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(coach.friendly_error(exc))
        else:
            self.done.emit(result)


class ChatInput(QPlainTextEdit):
    submit = Signal()

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.modifiers() & Qt.ShiftModifier:
            self.submit.emit()
            return
        super().keyPressEvent(e)


def _label(text: str, muted: bool = False, rich: bool = False, markdown: bool = False) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
    if muted:
        lab.setObjectName("muted")
    if markdown:
        lab.setTextFormat(Qt.MarkdownText)
    elif rich:
        lab.setTextFormat(Qt.RichText)
    else:
        lab.setTextFormat(Qt.PlainText)
    return lab


def _heading(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet(f"color: {theme.TEXT_2}; font-weight: 600; font-size: 9pt; letter-spacing: 1px; "
                      "margin-top: 10px;")
    return lab


def _esc(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _colour_links(view: QTextBrowser) -> None:
    """Markdown links come out in the default dark blue; make them readable on the dark theme."""
    doc = view.document()
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            fmt = frag.charFormat()
            if fmt.isAnchor():
                cur = QTextCursor(doc)
                cur.setPosition(frag.position())
                cur.setPosition(frag.position() + frag.length(), QTextCursor.MoveMode.KeepAnchor)
                fmt.setForeground(QColor(LINK))
                cur.setCharFormat(fmt)
            it += 1
        block = block.next()


def _md(s: str) -> str:
    """Plain text that Markdown shows as written, on one line."""
    s = " ".join((s or "").split())
    for ch in "\\`*_[]<>#|":
        s = s.replace(ch, "\\" + ch)
    return s


class CoachTab(QWidget):
    dataChanged = Signal()
    reviewWritten = Signal(str)
    openSettings = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(16)

        # ------------------------------------------------------------ review (left)
        self.review_card, rl = card("Weekly review", "Your coach reads your analysed games, plan and training log, "
                                                     "then tells you what to change. Powered by Claude.")
        self.review_meta = QLabel()
        self.review_meta.setObjectName("muted")
        self.review_card.head.addWidget(self.review_meta)
        self.review_btn = QPushButton("Write a new review")
        self.review_btn.setObjectName("primary")
        self.review_btn.clicked.connect(lambda: self.run_review())
        self.review_card.head.addWidget(self.review_btn)
        self.review_busy = QProgressBar()
        self.review_busy.setRange(0, 0)
        self.review_busy.hide()
        rl.addWidget(self.review_busy)
        self.review_status = _label("", muted=True)
        self.review_status.hide()
        rl.addWidget(self.review_status)
        self.review_scroll = QScrollArea()
        self.review_scroll.setWidgetResizable(True)
        self.review_scroll.setFrameShape(QFrame.NoFrame)
        rl.addWidget(self.review_scroll, 1)
        root.addWidget(self.review_card, 3)

        # ------------------------------------------------------------ chat (right)
        self.chat_card, cl = card("Ask your coach")
        self.chat_cost = QLabel()
        self.chat_cost.setObjectName("muted")
        self.chat_card.head.addWidget(self.chat_cost)
        new_btn = QPushButton("New conversation")
        new_btn.clicked.connect(self._new_chat)
        self.chat_card.head.addWidget(new_btn)
        self.transcript = QTextBrowser()
        self.transcript.setOpenLinks(False)  # Apply links change the plan; web links open in the browser
        self.transcript.anchorClicked.connect(self._link_clicked)
        cl.addWidget(self.transcript, 1)
        self.suggest_box = QVBoxLayout()
        self.suggest_box.setSpacing(4)
        for q in coach.SUGGESTIONS:
            b = QPushButton(q)
            b.setObjectName("flat")
            b.setStyleSheet("text-align: left;")
            b.clicked.connect(lambda _c=False, q=q: self.send(q))
            self.suggest_box.addWidget(b)
        cl.addLayout(self.suggest_box)
        self.chat_status = _label("", muted=True)
        self.chat_status.hide()
        cl.addWidget(self.chat_status)
        row = QHBoxLayout()
        self.input = ChatInput()
        self.input.setPlaceholderText("Ask about your games, your plan or what to buy… (Enter sends, Shift+Enter new line)")
        self.input.setFixedHeight(70)
        self.input.submit.connect(self.send)
        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("primary")
        self.send_btn.clicked.connect(lambda: self.send())
        row.addWidget(self.input, 1)
        row.addWidget(self.send_btn, 0, Qt.AlignBottom)
        cl.addLayout(row)
        self.chat_note = _label("", muted=True)
        cl.addWidget(self.chat_note)
        root.addWidget(self.chat_card, 2)

        self.review_worker: CoachWorker | None = None
        self.chat_worker: CoachWorker | None = None
        self._review_id: int | None = None
        self._review: dict | None = None
        self._thinking = ""
        self._chars = 0
        self.chat_id: int | None = None
        self.chat_snapshot: str | None = None
        self.messages: list[dict] = []
        self.pending: str | None = None
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render_chat)
        self._loaded_chat = False

    # ------------------------------------------------------------------ refresh
    def refresh(self) -> None:
        con = db.db()
        if self.review_worker is None or not self.review_worker.isRunning():
            row, rv = coach.latest_review(con)
            self._review_id, self._review = (row["id"], rv) if row else (None, None)
            self._render_review(row)
        if not self._loaded_chat:
            self._loaded_chat = True
            row = coach.latest_chat(con)
            if row is not None:
                self.chat_id, self.chat_snapshot = row["id"], row["snapshot"]
                self.messages = json.loads(row["messages"])
        self._render_chat()

    def busy(self) -> bool:
        return any(w is not None and w.isRunning() for w in (self.review_worker, self.chat_worker))

    def shutdown(self) -> None:
        for w in (self.review_worker, self.chat_worker):
            if w is not None and w.isRunning():
                w.stop()
                w.wait(3000)

    def _need_key(self, auto: bool) -> bool:
        if coach.has_credentials():
            return False
        if not auto:
            msg = ("The coach connects through Claude Code, which isn't installed on this PC yet. Settings > AI coach "
                   "shows how to install it, or lets you use an API key instead." if coach.backend() == "cli" else
                   "The coach needs an Anthropic API key. Add it in Settings > AI coach.")
            box = QMessageBox(QMessageBox.Information, "AI coach", msg, parent=self)
            go = box.addButton("Open Settings", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
            box.exec()
            if box.clickedButton() is go:
                self.openSettings.emit()
        return True

    # ------------------------------------------------------------------ review
    def run_review(self, auto: bool = False) -> bool:
        if self.review_worker is not None and self.review_worker.isRunning():
            return False
        if self._need_key(auto):
            return False
        con = db.db()
        snap = coach.snapshot(con)
        games = coach.analysed_count(con)
        worker = CoachWorker(lambda th, tx, stop: coach.write_review(snap, th, tx, stop), self)
        worker.thinking.connect(self._review_thinking)
        worker.text.connect(self._review_text)
        worker.done.connect(lambda result: self._review_done(result, games, time.time() - worker.started_at))
        worker.failed.connect(self._review_failed)
        self.review_worker = worker
        self._thinking, self._chars = "", 0
        self.review_btn.setEnabled(False)
        self.review_busy.show()
        self.review_status.setTextFormat(Qt.PlainText)
        self.review_status.setText("Your coach is reading your data…")
        self.review_status.show()
        worker.start()
        return True

    def _review_thinking(self, delta: str) -> None:
        self._thinking = (self._thinking + delta)[-600:]
        tail = " ".join(self._thinking.split())[-220:]
        self.review_status.setText(f"Thinking: …{tail}")

    def _review_text(self, delta: str) -> None:
        self._chars += len(delta)
        self.review_status.setText(f"Writing the review… ({self._chars} characters)")

    def _review_done(self, result, games: int, seconds: float) -> None:
        review, cost, model = result
        con = db.db()
        review["plan_changes"] = [ch for ch in review.get("plan_changes", []) if not coach.is_noop(con, ch)]
        for ch in review["plan_changes"]:  # describe against the plan as it is now, before any change
            ch["summary"] = coach.describe_change(con, ch)
        self._review_id = coach.save_review(con, review, cost, model, games)
        self._review = review
        self.review_btn.setEnabled(True)
        self.review_busy.hide()
        self.review_status.setText(f"Written in {seconds:.0f} s" + (f" for about ${cost:.2f}." if cost else "."))
        row, _rv = coach.latest_review(con)
        self._render_review(row)
        self.reviewWritten.emit(review.get("headline", ""))

    def _review_failed(self, msg: str) -> None:
        self.review_btn.setEnabled(True)
        self.review_busy.hide()
        self.review_status.setText(f"<span style='color:{theme.SERIOUS}'>{_esc(msg)}</span>")
        self.review_status.setTextFormat(Qt.RichText)
        self.review_status.show()

    def _render_review(self, row) -> None:
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(6)
        self.review_scroll.setWidget(host)  # deletes the previous review widgets
        rv = self._review
        if rv is None:
            self.review_meta.setText("")
            if coach.analysed_count(db.db()) >= 3:
                text = "No review yet. Press <b>Write a new review</b>."
            else:
                text = "No review yet. Import and analyse at least 3 games first, then press <b>Write a new review</b>."
            if coach.backend() == "cli":
                text += " It takes a minute or two and counts toward your Claude plan's usage."
            else:
                text += " It takes about a minute and costs roughly $0.10-0.30 in API usage."
            if not coach.has_credentials():
                text += "<br><br>First set up the coach in <a href='settings' style='color:#6aabf1'>Settings</a>."
            lab = _label(text, rich=True)
            lab.setTextInteractionFlags(Qt.TextBrowserInteraction)
            lab.linkActivated.connect(lambda _l: self.openSettings.emit())
            lay.addWidget(lab)
            lay.addStretch(1)
            return

        applied = set(json.loads(row["applied"] or "[]")) if row is not None else set()
        when = row["created"][:16].replace("T", " ") if row is not None else ""
        cost = (row["cost"] or 0) if row is not None else 0
        self.review_meta.setText(f"{when} · ${cost:.2f}" if cost else when)

        head = _label(rv.get("headline", ""))
        head.setObjectName("h2")
        lay.addWidget(head)
        lay.addWidget(_label(rv.get("assessment", ""), markdown=True))

        if rv.get("weaknesses"):
            lay.addWidget(_heading("WHAT COSTS YOU THE MOST POINTS"))
            for i, w in enumerate(rv["weaknesses"], 1):
                lay.addWidget(_label(f"<b>{i}. {_esc(w.get('title', ''))}</b><br>"
                                     f"<span style='color:{theme.TEXT_2}'>{_esc(w.get('evidence', ''))}</span><br>"
                                     f"{_esc(w.get('fix', ''))}", rich=True))

        lay.addWidget(_heading("THIS WEEK"))
        focus = _label(f"{_esc(rv.get('focus_this_week', ''))}<br><br><b>Puzzle theme:</b> "
                       f"{_esc(rv.get('puzzle_theme', ''))}", rich=True)
        focus.setStyleSheet("background: #1b2b40; border: 1px solid #24456b; border-radius: 8px; padding: 10px 12px;")
        lay.addWidget(focus)

        changes = rv.get("plan_changes") or []
        if changes:
            top = QHBoxLayout()
            top.addWidget(_heading("SUGGESTED PLAN CHANGES"))
            top.addStretch(1)
            if len(applied) < len(changes):
                all_btn = QPushButton("Apply all")
                all_btn.clicked.connect(self._apply_all)
                top.addWidget(all_btn)
            lay.addLayout(top)
            con = db.db()
            for i, ch in enumerate(changes):
                r = QHBoxLayout()
                text = (f"<b>{_esc(ch.get('summary') or coach.describe_change(con, ch))}</b><br>"
                        f"<span style='color:{theme.TEXT_2}'>{_esc(ch.get('reason', ''))}</span>")
                if ch.get("action") in ("add", "change") and ch.get("detail"):
                    text += f"<br><span style='color:{theme.TEXT_2}'>What exactly: {_esc(ch['detail'])}</span>"
                r.addWidget(_label(text, rich=True), 1)
                btn = QPushButton("Applied" if i in applied else "Apply")
                btn.setEnabled(i not in applied)
                btn.setFixedWidth(90)
                btn.clicked.connect(lambda _c=False, i=i: self._apply(i))
                r.addWidget(btn, 0, Qt.AlignTop)
                lay.addLayout(r)

        phase_now = int(db.get("phase") or 1)
        rec = rv.get("recommended_phase") or phase_now
        lay.addWidget(_heading("TRAINING PHASE"))
        if rec != phase_now and rec in plan.PHASES:
            r = QHBoxLayout()
            r.addWidget(_label(f"Move to <b>Phase {rec}: {plan.PHASES[rec][0]}</b>. {_esc(rv.get('phase_reason', ''))}",
                               rich=True), 1)
            b = QPushButton(f"Switch to Phase {rec}")
            b.clicked.connect(lambda _c=False, rec=rec: self._switch_phase(rec))
            r.addWidget(b, 0, Qt.AlignTop)
            lay.addLayout(r)
        else:
            lay.addWidget(_label(f"Stay in Phase {phase_now}: {plan.PHASES.get(phase_now, ('',))[0]}. "
                                 f"{rv.get('phase_reason', '')}"))

        if rv.get("resources"):
            lay.addWidget(_heading("BOOKS, COURSES AND OTHER RESOURCES"))
            for res in rv["resources"]:
                r = QHBoxLayout()
                pill = QLabel(res.get("verdict", ""))
                pill.setStyleSheet(VERDICT_STYLE.get(res.get("verdict"), "") +
                                   "border-radius: 9px; padding: 2px 8px; font-size: 9pt;")
                pill.setFixedWidth(104)
                pill.setAlignment(Qt.AlignCenter)
                r.addWidget(pill, 0, Qt.AlignTop)
                text = f"<b>{_esc(res.get('name', ''))}</b> ({_esc(res.get('kind', ''))})<br>{_esc(res.get('why', ''))}"
                if res.get("when"):
                    text += f"<br><span style='color:{theme.TEXT_2}'>{_esc(res['when'])}</span>"
                r.addWidget(_label(text, rich=True), 1)
                lay.addLayout(r)

        if rv.get("club_and_coach"):
            lay.addWidget(_heading("CLUB AND HUMAN COACH"))
            lay.addWidget(_label(rv["club_and_coach"]))
        if rv.get("data_gaps"):
            lay.addWidget(_heading("WHAT WOULD MAKE THIS REVIEW BETTER"))
            lay.addWidget(_label(rv["data_gaps"], muted=True))
        due = coach.review_due(db.db())
        nxt = f"Next review suggested in {rv.get('next_review_days', 7)} days."
        lay.addWidget(_label(f"{nxt} {due}" if due else nxt, muted=True))
        lay.addStretch(1)

    def _apply(self, index: int, quiet: bool = False) -> bool:
        if self._review is None or self._review_id is None:
            return False
        ch = self._review["plan_changes"][index]
        con = db.db()
        try:
            coach.apply_change(con, ch)
        except ValueError as exc:
            if not quiet:
                QMessageBox.warning(self, "Plan change", f"Couldn't apply this change: {exc}")
            return False
        coach.mark_applied(con, self._review_id, index)
        self.dataChanged.emit()
        if not quiet:
            self.refresh()
        return True

    def _apply_all(self) -> None:
        row = db.db().execute("SELECT applied FROM coach_reviews WHERE id=?", (self._review_id,)).fetchone()
        applied = set(json.loads(row["applied"] or "[]"))
        failed = [i + 1 for i in range(len(self._review["plan_changes"]))
                  if i not in applied and not self._apply(i, quiet=True)]
        self.refresh()
        if failed:
            QMessageBox.warning(self, "Plan changes", "Couldn't apply change(s) " + ", ".join(map(str, failed)) +
                                ". The task may have been edited or deleted since the review.")

    def _switch_phase(self, n: int) -> None:
        db.put("phase", str(n))
        self.dataChanged.emit()
        self.refresh()

    # ------------------------------------------------------------------ chat
    def _new_chat(self) -> None:
        if self.chat_worker is not None and self.chat_worker.isRunning():
            return
        self.chat_id, self.chat_snapshot, self.messages = None, None, []
        self.chat_status.hide()
        self._render_chat()

    def ask_in_new_chat(self, text: str) -> None:
        """A question from another tab: a fresh conversation, so the coach sees the data as it is now."""
        if self.chat_worker is not None and self.chat_worker.isRunning():
            QMessageBox.information(self, "AI coach", "The coach is still answering. Try again when it's done.")
            return
        self._new_chat()
        self.send(text)

    def send(self, text: str | None = None) -> None:
        if self.chat_worker is not None and self.chat_worker.isRunning():
            return
        q = (text or self.input.toPlainText()).strip()
        if not q or self._need_key(False):
            return
        con = db.db()
        if self.chat_id is None:
            self.chat_id = coach.new_chat(con)
            self.chat_snapshot = con.execute("SELECT snapshot FROM coach_chats WHERE id=?",
                                             (self.chat_id,)).fetchone()[0]
        self.input.clear()
        self.messages.append({"role": "user", "content": q})
        history, snap = coach.with_current_plan(con, self.messages), self.chat_snapshot
        worker = CoachWorker(lambda th, tx, stop: coach.chat_reply(snap, history, th, tx, stop), self)
        worker.thinking.connect(self._chat_thinking)
        worker.text.connect(self._chat_text)
        worker.done.connect(self._chat_done)
        worker.failed.connect(lambda msg, q=q: self._chat_failed(msg, q))
        self.chat_worker = worker
        self.pending, self._thinking = "", ""
        self.send_btn.setEnabled(False)
        self.chat_status.setText("Thinking…")
        self.chat_status.setTextFormat(Qt.PlainText)
        self.chat_status.show()
        self._render_chat()
        worker.start()

    def _chat_thinking(self, delta: str) -> None:
        self._thinking = (self._thinking + delta)[-400:]
        self.chat_status.setText("Thinking: …" + " ".join(self._thinking.split())[-160:])

    def _chat_text(self, delta: str) -> None:
        self.pending = (self.pending or "") + delta
        self.chat_status.setText("Writing…")
        if not self._render_timer.isActive():
            self._render_timer.start(120)

    def _chat_done(self, result: dict) -> None:
        self.pending = None
        con = db.db()
        message = {"role": "assistant", "content": result["content"]}
        changes = [ch for ch in coach.plan_changes_in(result["text"]) if not coach.is_noop(con, ch)]
        if changes:
            for ch in changes:  # described against the plan as it is now, before any change
                ch["summary"] = coach.describe_change(con, ch)
            message["plan_changes"], message["applied"] = changes, []
        self.messages.append(message)
        if self.chat_id is not None:
            coach.save_chat(con, self.chat_id, self.messages, result["cost"])
        self.send_btn.setEnabled(True)
        note = f"Answered for about ${result['cost']:.3f}." if result["cost"] else ""
        if result.get("cut_off"):
            note += " The answer was cut off; ask the coach to continue."
        self.chat_status.setText(note.strip())
        self.chat_status.setVisible(bool(note.strip()))
        self._render_chat()

    def _chat_failed(self, msg: str, question: str) -> None:
        self.pending = None
        if self.messages and self.messages[-1]["role"] == "user":
            self.messages.pop()  # the question was never answered: keep the history as it was
        if not self.input.toPlainText().strip():
            self.input.setPlainText(question)
        self.send_btn.setEnabled(True)
        self.chat_status.setTextFormat(Qt.RichText)
        self.chat_status.setText(f"<span style='color:{theme.SERIOUS}'>{_esc(msg)}</span>")
        self.chat_status.show()
        self._render_chat()

    def _link_clicked(self, url: QUrl) -> None:
        if url.scheme() != "bp-apply":
            QDesktopServices.openUrl(url)
            return
        msg_no, _sep, which = url.path().partition("/")
        try:
            m = self.messages[int(msg_no)]
            indexes = (range(len(m["plan_changes"])) if which == "all" else [int(which)])
        except (ValueError, IndexError, KeyError):
            return
        con = db.db()
        failed = []
        for i in indexes:
            if i in m["applied"]:
                continue
            try:
                coach.apply_change(con, m["plan_changes"][i])
            except (ValueError, IndexError) as exc:
                failed.append(f"{m['plan_changes'][i].get('summary', i + 1)}: {exc}")
                continue
            m["applied"] = sorted(set(m["applied"]) | {i})
        if self.chat_id is not None:
            coach.save_chat(con, self.chat_id, self.messages, 0)
        self.dataChanged.emit()
        self._render_chat()
        if failed:
            QMessageBox.warning(self, "Plan changes", "Couldn't apply:\n" + "\n".join(failed) +
                                "\n\nThe task may have been edited or deleted since. Ask the coach again.")

    def _render_chat(self) -> None:
        parts = []
        for n, m in enumerate(self.messages):
            text = coach.text_of(m["content"]).strip()
            if m["role"] == "user":
                parts.append("**You**\n\n" + "\n".join("> " + line for line in text.splitlines()))
            elif text:
                parts.append("**Coach**\n\n" + coach.shown_text(text) + self._changes_markdown(n, m))
        if self.pending is not None:
            parts.append("**Coach**\n\n" + (coach.shown_text(self.pending) or "…"))
        if not parts:
            self.transcript.setMarkdown(
                "Ask anything about your games, your plan or what to buy. The coach sees your statistics, "
                "your mistakes with Stockfish's better moves, your plan, your books and courses, your training log "
                "and your earlier reviews. It doesn't see usernames or opponents' names.\n\n"
                "Ask it to change your plan and it proposes the changes with Apply links; nothing changes until "
                "you press one.\n\nTry one of these:")
        else:
            self.transcript.setMarkdown("\n\n---\n\n".join(parts))
            _colour_links(self.transcript)
            sb = self.transcript.verticalScrollBar()
            sb.setValue(sb.maximum())
        empty = not self.messages and self.pending is None
        for i in range(self.suggest_box.count()):
            self.suggest_box.itemAt(i).widget().setVisible(empty)
        if self.chat_id is not None:
            row = db.db().execute("SELECT started, cost FROM coach_chats WHERE id=?", (self.chat_id,)).fetchone()
            if row is not None:
                self.chat_cost.setText(f"${row['cost']:.2f}" if row["cost"] else "")
                self.chat_note.setText(f"This conversation uses your data from {row['started'][:16].replace('T', ' ')}. "
                                       "Start a new one to include newer games.")
        else:
            self.chat_cost.setText("")
            self.chat_note.setText("")

    @staticmethod
    def _changes_markdown(n: int, m: dict) -> str:
        changes = m.get("plan_changes") or []
        if not changes:
            return ""
        applied = set(m.get("applied", []))
        parts = ["**Proposed plan changes**"]
        for i, ch in enumerate(changes):
            action = "*Applied*" if i in applied else f"**[Apply](bp-apply:{n}/{i})**"
            lines = [f"**{i + 1}\\. {_md(ch.get('summary', ''))}** · {action}"]
            if ch.get("reason"):
                lines.append(_md(ch["reason"]))
            if ch.get("action") in ("add", "change") and ch.get("detail"):
                lines.append(f"What exactly: {_md(ch['detail'])}")
            parts.append("  \n".join(lines))  # one paragraph, line breaks inside
        if len(changes) - len(applied) > 1:
            parts.append(f"**[Apply all {len(changes) - len(applied)}](bp-apply:{n}/all)**")
        return "\n\n" + "\n\n".join(parts)
