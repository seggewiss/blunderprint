"""Play: real games on Lichess in the app, with clocks.

Fair play: there is no engine anywhere on this tab. A finished game goes to the Games tab, and only then to Stockfish.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import math
import time

import chess
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import db, lichess, plan, play
from . import theme
from .board import BoardWidget
from .charts import card
from .workers import StreamWorker, run_call

ACCOUNT_REFRESH_H = 6   # hours between reading the Lichess ratings
ONGOING_CHECK_S = 60    # seconds between asking Lichess for games going on
RESEEK_MS = 4000        # a seek that ended without a game had expired: post it again after this
LOW_TIME_MS = 60_000


def _esc(text) -> str:
    return html.escape(str(text or ""))


def _fetch_pgn(game_id: str, tok: str) -> str:
    """Worker thread: the finished game as PGN. Lichess may need a moment before the export has the result."""
    pgn = ""
    for _ in range(4):
        pgn = lichess.export_pgn(game_id, tok)
        if "[Result" in pgn and '[Result "*"]' not in pgn:
            return pgn
        time.sleep(1.5)
    return pgn


class PlayTab(QWidget):
    dataChanged = Signal()
    openSettings = Signal()
    openGame = Signal(int)
    gameImported = Signal(int)
    tabText = Signal(str)   # "Play", "Play · your move", …
    notice = Signal(str)    # for the status bar

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = "idle"          # idle, waiting (for an opponent), playing, over
        self.session: play.PlaySession | None = None
        self.game: play.LiveGame | None = None
        self.event_worker: StreamWorker | None = None
        self.wait_worker: StreamWorker | None = None
        self.game_worker: StreamWorker | None = None
        self._workers: set = set()
        self._gen = 0
        self.wait_started = 0.0
        self.game_started = 0.0
        self.game_db_id: int | None = None
        self.ongoing: list[dict] = []
        self._ongoing_checked = -1e9
        self._challenge_id = ""
        self._claim_at: float | None = None
        self._stream_failures = 0
        self._shown = None
        self._styles: dict = {}
        self._minutes_played = 0.0
        self._offer_kind = ""
        self.chat_lines: list[tuple[str, str]] = []

        root = QHBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(20)
        self.board = BoardWidget(interactive=False, follow_eboard=True)
        self.board.ask_promotion = True
        self.board.moveMade.connect(self._my_move)
        root.addWidget(self.board, 3)

        side = QVBoxLayout()
        side.setSpacing(12)

        # ---- setting up a game
        self.setup_card, lay = card("Play on Lichess", "Real games on Lichess, here in the app. No engine help while "
                                                       "you play: Stockfish looks at the game after it ends.")
        self.account = QLabel()
        self.account.setWordWrap(True)
        self.account.setTextFormat(Qt.RichText)
        self.account.setObjectName("muted")
        self.account.linkActivated.connect(lambda _l: self.openSettings.emit())
        lay.addWidget(self.account)
        self.resume = QWidget()
        rl = QHBoxLayout(self.resume)
        rl.setContentsMargins(0, 0, 0, 0)
        self.resume_label = QLabel()
        self.resume_label.setWordWrap(True)
        self.resume_label.setStyleSheet(f"color: {theme.WARNING};")
        self.resume_btn = QPushButton("Continue it")
        self.resume_btn.setObjectName("primary")
        self.resume_btn.clicked.connect(self._resume)
        rl.addWidget(self.resume_label, 1)
        rl.addWidget(self.resume_btn)
        self.resume.hide()
        lay.addWidget(self.resume)

        row = QHBoxLayout()
        row.addWidget(QLabel("Clock"))
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 180)
        self.minutes.setSuffix(" min")
        self.increment = QSpinBox()
        self.increment.setRange(0, 180)
        self.increment.setSuffix(" s")
        self.speed_label = QLabel()
        self.speed_label.setObjectName("muted")
        row.addWidget(self.minutes)
        row.addWidget(QLabel("+"))
        row.addWidget(self.increment)
        row.addWidget(self.speed_label)
        row.addStretch(1)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.opponent = QComboBox()
        for key, name in play.OPPONENTS.items():
            self.opponent.addItem(name, key)
        self.friend = QLineEdit()
        self.friend.setPlaceholderText("Their Lichess username")
        self.level = QSpinBox()
        self.level.setRange(1, 8)
        self.level.setPrefix("Level ")
        self.level.setToolTip("Lichess's Stockfish, from 1 (beginner) to 8 (strongest).")
        row.addWidget(self.opponent)
        row.addWidget(self.friend, 1)
        row.addWidget(self.level)
        row.addStretch(1)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.color = QComboBox()
        for name, key in (("Random side", "random"), ("White", "white"), ("Black", "black")):
            self.color.addItem(name, key)
        self.rated = QCheckBox("Rated")
        self.rated.setToolTip("Rated games count on your Lichess rating. Games against the computer are never rated.")
        row.addWidget(self.color)
        row.addWidget(self.rated)
        row.addStretch(1)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.btn_start = QPushButton("Find an opponent")
        self.btn_start.setObjectName("primary")
        self.btn_start.clicked.connect(self._start_clicked)
        row.addWidget(self.btn_start)
        row.addStretch(1)
        lay.addLayout(row)
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(f"color: {theme.SERIOUS};")
        self.problem.hide()
        lay.addWidget(self.problem)
        for w in (self.minutes, self.increment, self.level):
            w.valueChanged.connect(self._controls_changed)
        self.opponent.currentIndexChanged.connect(self._controls_changed)
        self.friend.textChanged.connect(self._controls_changed)
        self.color.currentIndexChanged.connect(self._controls_changed)
        self.rated.toggled.connect(self._controls_changed)
        side.addWidget(self.setup_card)

        # ---- the game
        self.game_card, glay = card()
        self.context = QLabel()
        self.context.setObjectName("muted")
        self.context.setWordWrap(True)
        glay.addWidget(self.context)
        self.waiting = QLabel()
        self.waiting.setObjectName("h2")
        self.wait_hint = QLabel()
        self.wait_hint.setObjectName("muted")
        self.wait_hint.setWordWrap(True)
        self.wait_hint.setTextFormat(Qt.RichText)
        self.wait_hint.setOpenExternalLinks(True)
        self.wait_hint.setTextInteractionFlags(Qt.TextBrowserInteraction)
        glay.addWidget(self.waiting)
        glay.addWidget(self.wait_hint)
        self.players = QWidget()
        pl = QVBoxLayout(self.players)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(6)
        self.opp_name, self.opp_clock, opp_row = self._player_row()
        self.my_name, self.my_clock, my_row = self._player_row()
        self.moves = QPlainTextEdit()
        self.moves.setReadOnly(True)
        self.moves.setFocusPolicy(Qt.NoFocus)
        self.moves.setFixedHeight(150)
        pl.addLayout(opp_row)
        pl.addWidget(self.moves)
        pl.addLayout(my_row)
        glay.addWidget(self.players)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.RichText)
        self.status.setMinimumHeight(44)
        self.status.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        glay.addWidget(self.status)
        self.offer = QWidget()
        ol = QHBoxLayout(self.offer)
        ol.setContentsMargins(0, 0, 0, 0)
        self.offer_label = QLabel()
        self.offer_label.setStyleSheet(f"color: {theme.WARNING}; font-weight: 600;")
        self.btn_accept = QPushButton("Accept")
        self.btn_decline = QPushButton("Decline")
        self.btn_accept.clicked.connect(lambda: self._answer_offer(True))
        self.btn_decline.clicked.connect(lambda: self._answer_offer(False))
        ol.addWidget(self.offer_label, 1)
        ol.addWidget(self.btn_accept)
        ol.addWidget(self.btn_decline)
        self.offer.hide()
        glay.addWidget(self.offer)
        buttons = QHBoxLayout()
        self.btn_draw = QPushButton("Offer draw")
        self.btn_draw.clicked.connect(self._offer_draw)
        self.btn_resign = QPushButton("Resign")
        self.btn_resign.clicked.connect(self._resign)
        self.btn_claim = QPushButton("Claim victory")
        self.btn_claim.clicked.connect(lambda: self._action("claim-victory", "Victory claimed."))
        self.btn_cancel = QPushButton("Stop looking")
        self.btn_cancel.clicked.connect(self.cancel_waiting)
        self.btn_analyse = QPushButton("Analyse the game")
        self.btn_analyse.setObjectName("primary")
        self.btn_analyse.clicked.connect(lambda: self.game_db_id and self.openGame.emit(self.game_db_id))
        self.btn_lichess = QPushButton("Open on Lichess")
        self.btn_lichess.clicked.connect(self._open_lichess)
        self.btn_new = QPushButton("New game")
        self.btn_new.clicked.connect(self._new_game)
        for b in (self.btn_draw, self.btn_resign, self.btn_claim, self.btn_cancel, self.btn_analyse, self.btn_lichess,
                  self.btn_new):
            buttons.addWidget(b)
        buttons.addStretch(1)
        glay.addLayout(buttons)
        self.chat = QWidget()
        cl = QVBoxLayout(self.chat)
        cl.setContentsMargins(0, 4, 0, 0)
        self.chat_view = QLabel()
        self.chat_view.setWordWrap(True)
        self.chat_view.setTextFormat(Qt.RichText)
        self.chat_view.setObjectName("muted")
        self.chat_input = QLineEdit()
        self.chat_input.setPlaceholderText("Message to your opponent (Enter sends it)")
        self.chat_input.setMaxLength(140)
        self.chat_input.returnPressed.connect(self._send_chat)
        cl.addWidget(self.chat_view)
        cl.addWidget(self.chat_input)
        glay.addWidget(self.chat)
        side.addWidget(self.game_card)

        self.ritual_card, rlay = card("Before every move")
        ritual = QLabel(plan.RITUAL.replace("\n", "<br>"))
        ritual.setWordWrap(True)
        rlay.addWidget(ritual)
        side.addWidget(self.ritual_card)
        side.addStretch(1)
        root.addLayout(side, 2)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(200)
        self._clock_timer.timeout.connect(self._tick)
        self._wait_timer = QTimer(self)
        self._wait_timer.setInterval(1000)
        self._wait_timer.timeout.connect(self._tick_wait)

        self._load_controls()
        self._set_state("idle")

    def _player_row(self):
        name = QLabel()
        name.setTextFormat(Qt.RichText)
        clock = QLabel("–")
        clock.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        clock.setMinimumWidth(130)
        row = QHBoxLayout()
        row.addWidget(name, 1)
        row.addWidget(clock)
        return name, clock, row

    # ------------------------------------------------------------------ controls
    def _load_controls(self) -> None:
        widgets = (self.minutes, self.increment, self.opponent, self.friend, self.level, self.color, self.rated)
        for w in widgets:
            w.blockSignals(True)
        self.minutes.setValue(int(db.get("play_minutes") or play.DEFAULT_CLOCK[0]))
        self.increment.setValue(int(db.get("play_increment") or play.DEFAULT_CLOCK[1]))
        self.opponent.setCurrentIndex(max(0, self.opponent.findData(db.get("play_opponent") or "seek")))
        self.friend.setText(db.get("play_friend"))
        self.level.setValue(int(db.get("play_level") or 3))
        self.color.setCurrentIndex(max(0, self.color.findData(db.get("play_color") or "random")))
        self.rated.setChecked(db.get("play_rated") != "0")
        for w in widgets:
            w.blockSignals(False)
        self._controls_changed()

    def _save_controls(self) -> None:
        db.put("play_minutes", str(self.minutes.value()))
        db.put("play_increment", str(self.increment.value()))
        db.put("play_opponent", self.opponent.currentData())
        db.put("play_friend", self.friend.text().strip())
        db.put("play_level", str(self.level.value()))
        db.put("play_color", self.color.currentData())
        if self.opponent.currentData() != "ai":
            db.put("play_rated", "1" if self.rated.isChecked() else "0")

    def _session_from_controls(self) -> play.PlaySession:
        return play.PlaySession(minutes=self.minutes.value(), increment=self.increment.value(),
                                opponent=self.opponent.currentData(), rated=self.rated.isChecked(),
                                color=self.color.currentData(), friend=self.friend.text().strip(),
                                level=self.level.value(), title="Game", why="")

    def _fill_controls(self, s: play.PlaySession) -> None:
        widgets = (self.minutes, self.increment, self.opponent, self.friend, self.level, self.color, self.rated)
        for w in widgets:
            w.blockSignals(True)
        self.minutes.setValue(int(s.minutes))
        self.increment.setValue(int(s.increment))
        self.opponent.setCurrentIndex(max(0, self.opponent.findData(s.opponent)))
        if s.friend:
            self.friend.setText(s.friend)
        self.level.setValue(int(s.level))
        self.color.setCurrentIndex(max(0, self.color.findData(s.color)))
        self.rated.setChecked(s.rated)
        for w in widgets:
            w.blockSignals(False)
        self._controls_changed()

    def _controls_changed(self, *_args) -> None:
        s = self._session_from_controls()
        self.speed_label.setText(s.speed if s.speed != "ultraBullet" else "ultrabullet")
        self.friend.setVisible(s.opponent == "friend")
        self.level.setVisible(s.opponent == "ai")
        self.rated.setEnabled(s.opponent != "ai")
        self.btn_start.setText({"seek": "Find an opponent", "friend": "Send the challenge",
                                "ai": "Start the game"}[s.opponent])
        self.btn_start.setEnabled(lichess.can_play())
        problem = s.problem()
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))

    # ------------------------------------------------------------------ refresh
    def refresh(self) -> None:
        self._account_text()
        self._controls_changed()
        if self.state in ("idle", "over"):
            self.check_ongoing()
        self._maybe_read_account()

    def _account_text(self) -> None:
        con = db.db()
        name = _esc(lichess.account_name(con) or "your account")
        if not lichess.connected(con):
            text = ("Not connected. <a href='settings' style='color:#6aabf1'>Connect your Lichess account</a> in "
                    "Settings to play games here.")
        elif not lichess.can_play(con):
            text = (f"Connected as <b>{name}</b> for puzzles only. To play games here, press "
                    f"<a href='settings' style='color:#6aabf1'>Connect again</a> in Settings and approve it on Lichess.")
        else:
            text = f"Connected as <b>{name}</b>"
            try:
                ratings = json.loads(db.get("lichess_perfs", con) or "{}")
            except ValueError:
                ratings = {}
            text += "".join(f" · {sp} <b>{_esc(r)}</b>" for sp, r in ratings.items())
            text += "."
        self.account.setText(text)

    def _maybe_read_account(self) -> None:
        con = db.db()
        if not lichess.can_play(con):
            return
        last = db.get("lichess_play_checked", con)
        try:
            fresh = last and dt.datetime.now() - dt.datetime.fromisoformat(last) < dt.timedelta(hours=ACCOUNT_REFRESH_H)
        except ValueError:
            fresh = False
        if fresh:
            return
        db.put("lichess_play_checked", dt.datetime.now().isoformat(timespec="seconds"), con)
        run_call(self, lichess.account, lichess.token(con), on_done=self._got_account, on_failed=self._failed_quietly)

    def _got_account(self, acc: dict) -> None:
        db.put("lichess_perfs", json.dumps(lichess.play_ratings(acc)))
        self._account_text()

    def _failed_quietly(self, msg: str, kind: str) -> None:
        self._connection_trouble(kind)

    def _connection_trouble(self, kind: str) -> bool:
        """Lichess no longer takes the connection (or not for games). Returns True when that was it."""
        if kind == "auth":
            lichess.forget()
        elif kind == "scope":
            lichess.lost_play_scope()
        else:
            return False
        self._account_text()
        self._controls_changed()
        self.dataChanged.emit()
        return True

    # ------------------------------------------------------------------ games going on
    def check_ongoing(self, force: bool = False) -> None:
        """Ask Lichess for games still going on (e.g. after the app was closed during a game)."""
        if not lichess.can_play() or self.state in ("waiting", "playing"):
            return
        if not force and time.monotonic() - self._ongoing_checked < ONGOING_CHECK_S:
            return
        self._ongoing_checked = time.monotonic()
        run_call(self, lichess.playing, lichess.token(), on_done=self._got_playing, on_failed=self._failed_quietly)

    def _got_playing(self, games: list) -> None:
        self.ongoing = [g for g in games if lichess.playable(g)]
        self._show_resume()
        if self.ongoing and self.state in ("idle", "over"):
            g = self.ongoing[0]
            opp = (g.get("opponent") or {}).get("username") or "?"
            self.notice.emit(f"A Lichess game against {opp} is still going on: continue it on the Play tab.")

    def _show_resume(self) -> None:
        if not self.ongoing or self.state not in ("idle", "over"):
            self.resume.hide()
            return
        g = self.ongoing[0]
        opp = (g.get("opponent") or {}).get("username") or "your opponent"
        left = g.get("secondsLeft")
        mins = f", {left // 60} min left on your clock" if isinstance(left, int) else ""
        turn = "your move" if g.get("isMyTurn") else "their move"
        self.resume_label.setText(f"A game against {opp} is still going on ({turn}{mins}).")
        self.resume.show()

    def _resume(self) -> None:
        if not self.ongoing or self.state in ("waiting", "playing"):
            return
        g = self.ongoing.pop(0)
        gid = g.get("gameId") or g.get("id")
        # a game started from a plan task earlier today still ticks that task off
        try:
            cur = json.loads(db.get("play_current") or "{}")
        except ValueError:
            cur = {}
        s = play.PlaySession(title="Game")
        if cur.get("game") == gid and cur.get("date") == db.today() and cur.get("task") is not None:
            s = play.PlaySession(task_id=cur["task"], title=cur.get("title") or "Game", why="continued")
        self.session = s
        self._join(gid, g.get("color"))

    # ------------------------------------------------------------------ starting a game
    def start(self, session: play.PlaySession) -> None:
        """Start the game a session asks for (from Today or the Start button)."""
        if self.state == "playing":
            self._say("Finish the game you're playing first.", warn=True)
            return
        if self.state == "waiting":
            self._stop_waiting()
        self._fill_controls(session)
        self.session = session
        self._begin()

    def _start_clicked(self) -> None:
        self._save_controls()
        self.start(self._session_from_controls())

    def _begin(self) -> None:
        s = self.session
        con = db.db()
        problem = s.problem()
        if not lichess.connected(con):
            problem = "Connect your Lichess account in Settings first."
        elif not lichess.can_play(con):
            problem = "Press Connect again in Settings and approve playing games on Lichess first."
        if problem:
            self._set_state("idle")
            self.problem.setText(problem)
            self.problem.show()
            return
        self._gen += 1
        self.wait_started = time.monotonic()
        self._challenge_id = ""
        self.context.setText(_esc(f"{s.title}: {s.describe()}" + (f" ({s.why})" if s.why else "")))
        self._set_state("waiting")
        if s.opponent == "ai":
            gen = self._gen
            run_call(self, lichess.challenge_ai, lichess.token(con), s.level, s.minutes, s.increment, s.color,
                     on_done=lambda g: self._ai_started(g, gen), on_failed=lambda m, k: self._start_failed(m, k, gen))
        else:
            self._open_events()  # the seek or challenge goes out once the event stream is open (Lichess's advice)

    def _spawn(self, stream, on_item, on_ended, on_opened=None) -> StreamWorker:
        w = StreamWorker(stream, self)
        w.item.connect(on_item)
        w.ended.connect(on_ended)
        if on_opened is not None:
            w.opened.connect(on_opened)
        self._workers.add(w)
        w.finished.connect(lambda: self._workers.discard(w))
        w.start()
        return w

    def _open_events(self) -> None:
        self.event_worker = self._spawn(lichess.event_stream(lichess.token()), self._event, self._events_ended,
                                        self._events_opened)

    def _events_opened(self) -> None:
        if self.sender() is not self.event_worker or self.state != "waiting":
            return
        if self.wait_worker is None:
            self._open_wait()

    def _open_wait(self) -> None:
        s, tok = self.session, lichess.token()
        if s.opponent == "seek":
            stream = lichess.seek_stream(tok, s.minutes, s.increment, s.is_rated, s.color)
        else:
            stream = lichess.challenge_stream(tok, s.friend, s.minutes, s.increment, s.is_rated, s.color)
        self.wait_worker = self._spawn(stream, self._wait_item, self._wait_ended)

    def _event(self, obj: dict) -> None:
        if self.sender() is not self.event_worker or self.state != "waiting":
            return
        kind = obj.get("type")
        if kind == "gameStart":
            g = obj.get("game") or {}
            if lichess.playable(g) and (g.get("gameId") or g.get("id")):
                self._join(g.get("gameId") or g.get("id"), g.get("color"))
        elif kind == "challengeDeclined" and self.session.opponent == "friend":
            ch = obj.get("challenge") or {}
            if not self._challenge_id or ch.get("id") in (None, self._challenge_id):
                reason = ch.get("declineReason") or ""
                self._wait_failed(f"{self.session.friend} declined the challenge" + (f": {reason}" if reason else "."))

    def _events_ended(self, msg: str, kind: str) -> None:
        if self.sender() is not self.event_worker:
            return
        self.event_worker = None
        if self.state != "waiting" or kind == "stopped":
            return
        if self._connection_trouble(kind):
            self._wait_failed(msg)
            return
        gen = self._gen  # reconnect: on opening, Lichess sends any game that started meanwhile
        QTimer.singleShot(3000, lambda: gen == self._gen and self.state == "waiting" and self.event_worker is None
                          and self._open_events())

    def _wait_item(self, obj: dict) -> None:
        if self.sender() is not self.wait_worker or self.state != "waiting":
            return
        if "done" in obj:  # a challenge was answered
            if obj["done"] == "accepted":
                gid, gen = self._challenge_id, self._gen
                # the game also starts on the event stream; join directly if that's slow
                QTimer.singleShot(3000, lambda: gen == self._gen and self.state == "waiting" and gid
                                  and self._join(gid, None))
            else:
                what = "declined" if obj["done"] == "declined" else "cancelled"
                self._wait_failed(f"{self.session.friend} {what} the challenge.")
            return
        ch = obj.get("challenge") if isinstance(obj.get("challenge"), dict) else obj
        if ch.get("id"):
            self._challenge_id = ch["id"]
            url = ch.get("url") or f"https://lichess.org/{ch['id']}"
            self.wait_hint.setText(f"Lichess shows {_esc(self.session.friend)} your challenge. You can also send "
                                   f"them this link: <a href='{_esc(url)}' style='color:#6aabf1'>{_esc(url)}</a>")

    def _wait_ended(self, msg: str, kind: str) -> None:
        if self.sender() is not self.wait_worker:
            return
        self.wait_worker = None
        if self.state != "waiting" or kind == "stopped":
            return
        if kind:
            self._connection_trouble(kind)
            self._wait_failed(msg)
            return
        gen = self._gen
        if self.session.opponent == "seek":  # accepted (the game comes on the event stream) or expired: seek again
            QTimer.singleShot(RESEEK_MS, lambda: gen == self._gen and self.state == "waiting"
                              and self.wait_worker is None and self.event_worker is not None and self._open_wait())
        elif self._challenge_id:
            gid = self._challenge_id
            QTimer.singleShot(3000, lambda: gen == self._gen and self.state == "waiting" and self._join(gid, None))
        else:
            self._wait_failed("The challenge ended without an answer.")

    def _ai_started(self, g: dict, gen: int) -> None:
        if gen != self._gen or self.state != "waiting":
            return
        gid = g.get("id") or g.get("gameId")
        if not gid:
            self._wait_failed("Lichess didn't start the game.")
            return
        self._join(gid, g.get("player") or g.get("color"))

    def _start_failed(self, msg: str, kind: str, gen: int) -> None:
        if gen != self._gen:
            return
        self._connection_trouble(kind)
        self._wait_failed(msg)

    def _wait_failed(self, msg: str) -> None:
        self._stop_waiting()
        self._set_state("idle")
        self.problem.setText(msg)
        self.problem.show()

    def _stop_waiting(self) -> None:
        self._gen += 1
        for w in (self.wait_worker, self.event_worker):
            if w is not None:
                w.stop()
        self.wait_worker = self.event_worker = None

    def cancel_waiting(self) -> None:
        if self.state == "waiting":
            self._stop_waiting()
            self._set_state("idle")

    def _tick_wait(self) -> None:
        if self.state != "waiting" or self.session is None:
            return
        secs = int(time.monotonic() - self.wait_started)
        s = self.session
        if s.opponent == "seek":
            self.waiting.setText(f"Looking for an opponent… {secs // 60}:{secs % 60:02d}")
            self.wait_hint.setText(f"Your {s.clock} seek is in the Lichess lobby. Slow games can take a few minutes "
                                   "to find an opponent. You can do something else meanwhile: the app flashes in the "
                                   "taskbar when the game starts.")
        elif s.opponent == "friend":
            self.waiting.setText(f"Waiting for {s.friend} to accept… {secs // 60}:{secs % 60:02d}")
        else:
            self.waiting.setText("Starting the game…")

    # ------------------------------------------------------------------ the game
    def _join(self, game_id: str, color_name: str | None) -> None:
        self._stop_waiting()
        color = chess.WHITE if color_name == "white" else chess.BLACK if color_name == "black" else None
        self.game = play.LiveGame(id=game_id, color=color)
        self.ongoing = [g for g in self.ongoing if (g.get("gameId") or g.get("id")) != game_id]
        self.game_db_id = None
        self._claim_at = None
        self._stream_failures = 0
        self._shown = None
        self.chat_lines = []
        self.game_started = time.time()
        s = self.session
        db.put("play_current", json.dumps({"game": game_id, "date": db.today(),
                                           "task": s.task_id if s else None, "title": s.title if s else ""}))
        if s is not None and not self.context.text():
            self.context.setText(_esc(s.title))
        self._set_state("playing")
        self.status.setText("Connecting to the game…")
        self.board.set_position(chess.Board(), None, [], orientation=color if color is not None else chess.WHITE)
        self._open_game_stream()
        self._attention(beep=True)

    def _open_game_stream(self) -> None:
        self.game_worker = self._spawn(lichess.game_stream(lichess.token(), self.game.id), self._game_item,
                                       self._game_stream_ended)

    def _game_item(self, obj: dict) -> None:
        g = self.game
        if self.sender() is not self.game_worker or g is None:
            return
        kind = obj.get("type")
        if kind == "gameFull":
            first = not g.white and not g.black
            g.apply_full(obj, lichess.account_name())
            self._stream_failures = 0
            if not self.context.text() or first:
                self.context.setText(_esc(f"{self.session.title if self.session else 'Game'}: {g.clock} "
                                          f"{'rated' if g.rated else 'casual'} {g.speed}".strip()))
            self._show_game(orient=True)
        elif kind == "gameState":
            was_mine = g.my_turn
            g.apply_state(obj)
            self._show_game()
            if g.my_turn and not was_mine:
                self._attention()
        elif kind == "chatLine":
            if obj.get("room", "player") == "player":
                self.chat_lines.append((obj.get("username") or "", obj.get("text") or ""))
                self._show_chat()
        elif kind == "opponentGone":
            if obj.get("gone"):
                secs = obj.get("claimWinInSeconds")
                self._claim_at = time.monotonic() + (secs if isinstance(secs, (int, float)) else 0)
            else:
                self._claim_at = None
            self._show_buttons()
        if g.over and self.state == "playing":
            self._game_over()

    def _game_stream_ended(self, msg: str, kind: str) -> None:
        if self.sender() is not self.game_worker:
            return
        self.game_worker = None
        g = self.game
        if kind == "stopped" or self.state != "playing" or g is None:
            return
        if self._connection_trouble(kind):
            self._say(f"{msg} The game goes on on Lichess: open it there to finish it.", warn=True)
            return
        if kind == "refused":
            self._say(f"Lichess won't show this game: {msg}", warn=True)
            return
        self._stream_failures += 1
        if kind:
            self._say("The connection to Lichess broke off. Reconnecting… (your clock keeps running)", warn=True)
        delay = 300 if not kind and self._stream_failures <= 2 else min(10_000, 2000 * self._stream_failures)
        gid = g.id
        QTimer.singleShot(delay, lambda: self.state == "playing" and self.game is not None and self.game.id == gid
                          and self.game_worker is None and self._open_game_stream())

    def _my_move(self, move: chess.Move) -> None:
        g = self.game
        if self.state != "playing" or g is None or not g.my_turn or g.pending:
            return
        san = g.board.san(move)
        uci = g.push_local(move)
        self._show_game()
        gid = g.id
        run_call(self, lichess.send_move, lichess.token(), gid, uci,
                 on_failed=lambda m, k: self._move_failed(m, k, gid, san))

    def _move_failed(self, msg: str, kind: str, gid: str, san: str) -> None:
        g = self.game
        if g is None or g.id != gid or self.state != "playing":
            return
        g.rollback()
        self._shown = None
        self._show_game()
        if not self._connection_trouble(kind):
            self._say(f"Lichess didn't take {san}: {msg}", warn=True)

    def _show_game(self, orient: bool = False) -> None:
        g = self.game
        if g is None:
            return
        key = (g.board.fen(), len(g.moves), g.color)
        if key != self._shown or orient:
            self._shown = key
            last = g.board.peek() if g.board.move_stack else None
            self.board.set_position(g.board, last, [], orientation=g.color if orient and g.color is not None else None)
        self.board.interactive = self.state == "playing" and g.my_turn and not g.pending
        if g.color is not None:
            me, opp = g.color, not g.color
            self.my_name.setText(f"<b>{_esc(g.name(me))}</b> <span style='color:{theme.TEXT_2}'>"
                                 f"{_esc(g.rating(me))}</span>")
            self.opp_name.setText(f"<b>{_esc(g.name(opp))}</b> <span style='color:{theme.TEXT_2}'>"
                                  f"{_esc(g.rating(opp))}</span>")
        text = g.move_text()
        if self.moves.toPlainText() != text:
            self.moves.setPlainText(text)
            bar = self.moves.verticalScrollBar()
            bar.setValue(bar.maximum())
        if self.state == "playing":
            self._say(self._turn_text())
        self._show_offer()
        self._show_buttons()
        self._show_chat()
        self._tick()
        self.tabText.emit("Play · your move" if self.state == "playing" and g.my_turn else
                          "Play · game on" if self.state == "playing" else "Play")

    def _turn_text(self) -> str:
        g = self.game
        if g.color is None or not g.white:
            return "Connecting to the game…"
        if g.pending:
            return "Sending your move…"
        if g.my_turn:
            text = "<b>Your move.</b>"
            left = g.first_move_left()
            if left is not None and len(g.moves) < 2:
                text += f" Make your first move within {math.ceil(left / 1000)} s, or Lichess aborts the game."
            return text
        if g.offer("draw", mine=True):
            return f"You offered a draw. Waiting for {_esc(g.opponent)}…"
        return f"Waiting for {_esc(g.opponent)}…"

    def _show_offer(self) -> None:
        g = self.game
        draw = g is not None and self.state == "playing" and g.offer("draw", mine=False)
        takeback = g is not None and self.state == "playing" and g.offer("takeback", mine=False)
        if draw:
            self.offer_label.setText("Your opponent offers a draw.")
        elif takeback:
            self.offer_label.setText("Your opponent asks to take back their last move.")
        self._offer_kind = "draw" if draw else "takeback" if takeback else ""
        self.offer.setVisible(bool(self._offer_kind))

    def _show_buttons(self) -> None:
        g = self.game
        playing = self.state == "playing" and g is not None and g.color is not None
        self.btn_draw.setVisible(playing)
        self.btn_resign.setVisible(playing)
        if playing:
            abortable = len(g.server_moves) < 2
            self.btn_resign.setText("Abort" if abortable else "Resign")
            self.btn_draw.setEnabled(not abortable and not g.offer("draw", mine=True) and g.opponent_human)
        self.btn_claim.setVisible(playing and self._claim_at is not None)
        self.btn_cancel.setVisible(self.state == "waiting")
        over = self.state == "over"
        self.btn_analyse.setVisible(over)
        self.btn_analyse.setEnabled(self.game_db_id is not None)
        self.btn_lichess.setVisible(over or (self.state == "playing" and g is not None))
        self.btn_new.setVisible(over)

    def _show_chat(self) -> None:
        g = self.game
        human = g is not None and g.opponent_human
        self.chat.setVisible(self.state in ("playing", "over") and human)
        self.chat_input.setEnabled(self.state == "playing")
        lines = self.chat_lines[-8:]
        self.chat_view.setText("<br>".join(f"<b>{_esc(u)}</b>: {_esc(t)}" for u, t in lines) if lines
                               else "No messages.")

    def _tick(self) -> None:
        g = self.game
        if g is None or g.color is None:
            return
        now = time.monotonic()
        for color, label in ((g.color, self.my_clock), (not g.color, self.opp_clock)):
            ms = g.clock_ms(color, now)
            label.setText(play.fmt_clock(ms) if g.initial_ms or ms else "–")
            self._clock_style(label, not g.over and g.board.turn == color, bool(g.initial_ms) and ms < LOW_TIME_MS)
        if self.state == "playing" and g.my_turn and g.first_move_left(now) is not None:
            self._say(self._turn_text())
        if self._claim_at is not None and self.state == "playing":
            wait = math.ceil(self._claim_at - now)
            self.btn_claim.setText(f"Claim victory in {wait} s" if wait > 0 else "Claim victory")
            self.btn_claim.setEnabled(wait <= 0)

    def _clock_style(self, label: QLabel, active: bool, low: bool) -> None:
        if self._styles.get(id(label)) == (active, low):
            return
        self._styles[id(label)] = (active, low)
        label.setStyleSheet(
            f"QLabel {{ font-size: 20pt; font-weight: 600; padding: 2px 12px; border-radius: 6px; "
            f"background: {'#1b2b40' if active else theme.SURFACE_2}; "
            f"border: 1px solid {theme.ACCENT if active else theme.BORDER}; "
            f"color: {theme.CRITICAL if low else theme.TEXT}; }}")

    def _say(self, text: str, warn: bool = False) -> None:
        self.status.setText(f"<span style='color:{theme.SERIOUS}'>{_esc(text)}</span>" if warn else text)

    def _attention(self, beep: bool = False) -> None:
        win = self.window()
        if not win.isActiveWindow():
            QApplication.alert(win, 0)
            if beep:
                QApplication.beep()

    # ------------------------------------------------------------------ actions during the game
    def _action(self, action: str, done_text: str = "") -> None:
        g = self.game
        if g is None or self.state != "playing":
            return
        gid = g.id
        run_call(self, lichess.game_action, lichess.token(), gid, action,
                 on_done=lambda _r: done_text and self.game is not None and self.game.id == gid
                 and self.state == "playing" and self._say(done_text),
                 on_failed=lambda m, k: self._connection_trouble(k) or self._say(m, warn=True))

    def _offer_draw(self) -> None:
        self._action("draw/yes", f"You offered a draw. Waiting for {self.game.opponent if self.game else ''}…")

    def _resign(self) -> None:
        g = self.game
        if g is None or self.state != "playing":
            return
        if len(g.server_moves) < 2:
            self._action("abort")
            return
        if QMessageBox.question(self, "Resign", "Resign this game?") == QMessageBox.Yes:
            self._action("resign")

    def _answer_offer(self, accept: bool) -> None:
        kind = getattr(self, "_offer_kind", "")
        if kind:
            self.offer.hide()
            self._action(f"{kind}/{'yes' if accept else 'no'}")

    def _send_chat(self) -> None:
        text = self.chat_input.text().strip()
        g = self.game
        if not text or g is None or self.state != "playing":
            return
        self.chat_input.clear()
        run_call(self, lichess.send_chat, lichess.token(), g.id, text,
                 on_failed=lambda m, k: self._say(f"Message not sent: {m}", warn=True))

    def _open_lichess(self) -> None:
        if self.game is not None:
            QDesktopServices.openUrl(QUrl(f"https://lichess.org/{self.game.id}"))

    # ------------------------------------------------------------------ the end
    def _game_over(self) -> None:
        g = self.game
        self._minutes_played = (time.time() - self.game_started) / 60
        self._set_state("over")
        db.put("play_current", "")
        if self.game_worker is not None:
            self.game_worker.stop()
            self.game_worker = None
        self._attention()
        text = _esc(g.result_text())
        if g.aborted:
            self._say(f"<b>{text}</b>")
            return
        self._say(f"<b>{text}</b> Getting the game from Lichess…")
        gid = g.id
        run_call(self, _fetch_pgn, gid, lichess.token(),
                 on_done=lambda pgn: self._got_pgn(pgn, gid), on_failed=lambda m, k: self._pgn_failed(m, gid))

    def _got_pgn(self, pgn: str, gid: str) -> None:
        g = self.game
        if g is None or g.id != gid:
            return
        con = db.db()
        self.game_db_id = play.import_game(con, pgn, g.color)
        logged = play.log_game(con, self.session, g, self._minutes_played)
        where = ("It's in the Games tab now and gets analysed there." if self.game_db_id is not None
                 else "It couldn't be read: sync Lichess in the Games tab.")
        self._say(f"<b>{_esc(g.result_text())}</b> {_esc(logged)}<br>{where} Next: write down your own thoughts on "
                  "the game first, then look at the engine. No rematch on tilt.")
        self._show_buttons()
        if self.game_db_id is not None:
            self.gameImported.emit(self.game_db_id)
        self.dataChanged.emit()

    def _pgn_failed(self, msg: str, gid: str) -> None:
        g = self.game
        if g is None or g.id != gid:
            return
        logged = play.log_game(db.db(), self.session, g, self._minutes_played)
        self._say(f"<b>{_esc(g.result_text())}</b> {_esc(logged)}<br><span style='color:{theme.SERIOUS}'>Couldn't "
                  f"get the game from Lichess ({_esc(msg)}). Press Sync games in the Games tab later.</span>")
        self.dataChanged.emit()

    def _new_game(self) -> None:
        self._set_state("idle")
        self.check_ongoing(force=True)

    # ------------------------------------------------------------------ state
    def _set_state(self, state: str) -> None:
        self.state = state
        waiting, playing, over = state == "waiting", state == "playing", state == "over"
        self.setup_card.setVisible(state == "idle")
        self.game_card.setVisible(state != "idle")
        self.ritual_card.setVisible(state != "over")
        self.waiting.setVisible(waiting)
        self.wait_hint.setVisible(waiting)
        self.players.setVisible(playing or over)
        self.status.setVisible(playing or over)
        if not playing:
            self.offer.hide()
            self.board.interactive = False
        if waiting:
            self.wait_hint.setText("")
            self._tick_wait()
            self._wait_timer.start()
        else:
            self._wait_timer.stop()
        if playing:
            self._clock_timer.start()
        else:
            self._clock_timer.stop()
        if state == "idle":
            self.problem.hide()
            self.context.setText("")
            self._controls_changed()
            self._show_resume()
        self._show_buttons()
        self._show_chat()
        self.tabText.emit({"waiting": "Play · looking…", "playing": "Play · game on"}.get(state, "Play"))

    def busy(self) -> bool:
        return self.state in ("waiting", "playing")

    def shutdown(self) -> None:
        """The app closes: stop looking for opponents and reading streams (a game goes on on Lichess)."""
        self._gen += 1
        for w in list(self._workers):
            w.stop()
        for w in list(self._workers):
            w.wait(2000)
