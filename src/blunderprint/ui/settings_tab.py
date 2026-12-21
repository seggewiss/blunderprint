"""Settings: usernames, engine, analysis strength, data folder."""
from __future__ import annotations

import datetime as dt
import os

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, analysis, awake, backup, coach, db, export, human, lichess, scope, srs, sync
from ..sync_words import when
from . import theme
from .charts import card
from .eboard_link import available as eboard_available
from .eboard_link import controller as eboard_controller
from .export_dialog import ExportDialog, all_games_scope
from .sync_card import SyncCard
from .sync_link import SyncLink

SOURCES_INTRO = ("Sync games fetches every source that's on. A source that's off isn't synced, and its games are hidden "
                 "and don't count. Nothing is deleted: tick it again and they're back.")
SOURCES_INTRO_SYNCED = ("Your backend fetches every source that's on every hour, also while this PC is off; Sync games "
                        "in Games fetches now. A source that's off isn't synced, and its games are hidden and don't "
                        "count. Nothing is deleted: tick it again and they're back.")
SYNCS_ITSELF = "This PC syncs when it starts and every 5 minutes while it's open."


class SourceRow(QFrame):
    """One source in 'Where your games come from': on or off, its username, what it holds, and when it's off, a way
    to delete its games for good."""
    toggled = Signal(str, bool)
    deleteRequested = Signal(str)

    def __init__(self, origin: str, field: QLineEdit | None, parent=None):
        super().__init__(parent)
        self.origin = origin
        self.field = field
        self.setMinimumHeight(56)
        grid = QGridLayout(self)
        grid.setContentsMargins(14, 10, 14, 10)
        grid.setHorizontalSpacing(16)
        self.check = QCheckBox(scope.ORIGIN_NAMES[origin])
        self.check.setMinimumWidth(184)
        self.check.clicked.connect(lambda on: self.toggled.emit(self.origin, on))
        grid.addWidget(self.check, 0, 0)
        if field is not None:
            field.setFixedWidth(240)
            grid.addWidget(field, 0, 1)
        else:
            how = QLabel("Paste PGN and Open PGN file")
            how.setObjectName("muted")
            how.setFixedWidth(240)
            grid.addWidget(how, 0, 1)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        grid.addWidget(self.status, 0, 2)
        self.delete = QPushButton()
        self.delete.setObjectName("ghost")
        self.delete.clicked.connect(lambda: self.deleteRequested.emit(self.origin))
        grid.addWidget(self.delete, 0, 3)
        grid.setColumnStretch(2, 1)

    def show_state(self, on: bool, status: str, games: int) -> None:
        self.check.setChecked(on)
        self.check.setStyleSheet("font-weight: 600;" + ("" if on else f" color: {theme.TEXT_2};"))
        if self.field is not None:
            self.field.setEnabled(on)
            self.field.setStyleSheet("" if on else f"color: {theme.TEXT_2};")
        self.status.setText(status)
        self.delete.setText(f"Delete these {games} game{'s' if games != 1 else ''}…")
        self.delete.setVisible(not on and games > 0)
        self.setStyleSheet(
            f"SourceRow {{ background: {theme.SURFACE_2}; border: 1px solid {theme.SURFACE_2}; border-radius: 8px; }}"
            if on else
            f"SourceRow {{ background: {theme.SURFACE}; border: 1px dashed {theme.BORDER_STRONG}; "
            "border-radius: 8px; }")


def _when(iso: str) -> str:
    """'today at 09:12', 'yesterday at 18:40', '12 Dec at 10:03'."""
    try:
        return when(dt.datetime.fromisoformat(iso))
    except ValueError:
        return ""


class SettingsTab(QWidget):
    changed = Signal()
    reanalyseAll = Signal()
    openScope = Signal()            # Plan › Games that count
    undoable = Signal(str, object)  # toast text, a function that takes the action back
    notice = Signal(str)            # a short message for the toast
    syncNow = Signal()              # a backup was restored while syncing: send it

    def __init__(self, parent=None, link: SyncLink | None = None):
        super().__init__(parent)
        self.link = link or SyncLink(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        root = QVBoxLayout(body)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(16)

        c, l = card("Where your games come from")
        self.sources_card = c
        self.sources_intro = QLabel(SOURCES_INTRO)
        self.sources_intro.setObjectName("muted")
        self.sources_intro.setWordWrap(True)
        l.addWidget(self.sources_intro)
        def label(text: str) -> QLabel:
            lab = QLabel(text)
            lab.setFixedWidth(160)
            return lab

        f = QFormLayout()
        names_box = QVBoxLayout()
        names_box.setSpacing(4)
        self.names = QLineEdit()
        self.names.setPlaceholderText("yourname, Your Name (as in your over-the-board PGNs)")
        self.names.setMaximumWidth(460)
        names_hint = QLabel("They tell the app which side you played, also in over-the-board PGNs. Separate "
                            "several with commas.")
        names_hint.setObjectName("muted")
        names_box.addWidget(self.names)
        names_box.addWidget(names_hint)
        f.addRow(label("My names"), names_box)
        l.addLayout(f)
        self.chesscom = QLineEdit()
        self.chesscom.setPlaceholderText("chess.com username")
        self.lichess = QLineEdit()
        self.lichess.setPlaceholderText("Lichess username")
        self.source_rows: dict[str, SourceRow] = {}
        for origin, field in (("chess.com", self.chesscom), ("lichess", self.lichess), ("otb", None)):
            row_w = SourceRow(origin, field)
            row_w.toggled.connect(self._source_toggled)
            row_w.deleteRequested.connect(self._delete_source)
            self.source_rows[origin] = row_w
            l.addWidget(row_w)
        f = QFormLayout()
        self.months = QSpinBox()
        self.months.setRange(0, 240)
        self.months.setSuffix(" months")
        self.months.setSpecialValueText("everything")
        self.months.setMaximumWidth(160)
        f.addRow(label("Sync history"), self.months)
        self.sync_on_start = QCheckBox("Sync when the app starts")
        self.sync_on_start.setToolTip("Fetch new games from the sources that are on each time Blunderprint starts.")
        self.syncs_itself = QLabel(SYNCS_ITSELF)  # with sync on, instead of the box
        self.syncs_itself.setObjectName("muted")
        when_box = QHBoxLayout()
        when_box.setContentsMargins(0, 0, 0, 0)
        when_box.addWidget(self.sync_on_start)
        when_box.addWidget(self.syncs_itself)
        when_box.addStretch(1)
        f.addRow("", when_box)
        l.addLayout(f)
        scope_link = QLabel(f"Which games count for training is set in <a href='scope' "
                            f"style='color:{theme.ACCENT_TEXT}'>Plan › Games that count</a>.")
        scope_link.setObjectName("muted")
        scope_link.linkActivated.connect(lambda _h: self.openScope.emit())
        l.addWidget(scope_link)
        root.addWidget(c)
        self._sections: list[tuple[str, QWidget]] = [("Where your games come from: sources, names, sync", c)]

        self.sync_card = SyncCard(self.link)
        root.addWidget(self.sync_card)
        self._sections.append(("Sync and devices: your backend, devices and copies", self.sync_card))
        self.link.changed.connect(self._sync_texts)

        c, l = card("Lichess", "Connect your Lichess account to play games in the Play tab, and so the puzzles you "
                               "solve count on Lichess (puzzle rating, puzzle dashboard) and Lichess only sends puzzles "
                               "you haven't seen. You approve it on lichess.org in your browser: the app never sees "
                               "your password. It may read and submit puzzles, play the moves you make in the app, and "
                               "send the challenges you start; nothing else (no messages, no account changes).")
        row = QHBoxLayout()
        self.li_connect = QPushButton("Connect Lichess")
        self.li_connect.setObjectName("primary")
        self.li_connect.clicked.connect(self._lichess_connect)
        self.li_disconnect = QPushButton("Disconnect")
        self.li_disconnect.clicked.connect(self._lichess_disconnect)
        row.addWidget(self.li_connect)
        row.addWidget(self.li_disconnect)
        row.addStretch(1)
        l.addLayout(row)
        self.li_status = QLabel()
        self.li_status.setObjectName("muted")
        self.li_status.setWordWrap(True)
        self.li_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        l.addWidget(self.li_status)
        root.addWidget(c)
        self._sections.append(("Lichess account", c))
        self.login_worker = None

        c, l = card("Electronic board", "Play puzzles, Lichess games and drills on a DGT Pegasus over Bluetooth. "
                                        "Moves you make on the board are played in the app; the board's lights show "
                                        "the moves you need to copy onto it (your opponent's reply, a take-back). "
                                        "The board can only be connected to one device at a time, so disconnect it "
                                        "from your phone or browser first. Captures: lift both pieces, then place yours. "
                                        "Castling: move the king first, then the rook.")
        row = QHBoxLayout()
        self.eb_connect = QPushButton("Connect board")
        self.eb_connect.setObjectName("primary")
        self.eb_connect.clicked.connect(self._eboard_connect)
        self.eb_disconnect = QPushButton("Disconnect")
        self.eb_disconnect.clicked.connect(self._eboard_disconnect)
        self.eb_forget = QPushButton("Forget this board")
        self.eb_forget.setToolTip("Connect to any Pegasus next time, not only the one used before.")
        self.eb_forget.clicked.connect(self._eboard_forget)
        for b in (self.eb_connect, self.eb_disconnect, self.eb_forget):
            row.addWidget(b)
        row.addStretch(1)
        l.addLayout(row)
        self.eb_status = QLabel()
        self.eb_status.setObjectName("muted")
        self.eb_status.setWordWrap(True)
        l.addWidget(self.eb_status)
        root.addWidget(c)
        self._sections.append(("Electronic board", c))
        # A bound method, not a lambda: Qt drops the connection when this tab is destroyed (the controller lives on)
        eboard_controller().status.connect(self._eboard_status_changed)

        c, l = card("Screen lock", "Windows locks this PC after a time without keyboard or mouse input. Moves on the "
                                   "Pegasus aren't input to Windows, so without this the PC can lock in the middle of a "
                                   "puzzle or a game.")
        self.awake_card = c
        self.keep_awake = QCheckBox("Keep the screen on and the PC unlocked while Blunderprint is open")
        self.keep_awake.clicked.connect(self._keep_awake_clicked)
        l.addWidget(self.keep_awake)
        under_box = 28  # under the box's text: the 18 px box, its border and the 8 px gap (theme.py)
        awake_help = QLabel("Also when the app is minimized. While it's open, Windows doesn't lock the PC or turn the "
                            "screen off on its own: lock it with Windows+L when you leave, or close the app. The lid "
                            "and the power button still put it to sleep.")
        awake_help.setObjectName("muted")
        awake_help.setWordWrap(True)
        awake_help.setContentsMargins(under_box, 0, 0, 0)
        l.addWidget(awake_help)
        self.awake_row = QWidget()
        row = QHBoxLayout(self.awake_row)
        row.setContentsMargins(under_box, 0, 0, 0)
        row.setSpacing(10)
        self.awake_badge = QLabel()
        row.addWidget(self.awake_badge, 0, Qt.AlignmentFlag.AlignTop)
        self.awake_text = QLabel()
        self.awake_text.setObjectName("muted")
        self.awake_text.setWordWrap(True)
        self.awake_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(self.awake_text, 1)
        l.addWidget(self.awake_row)
        root.addWidget(c)
        self._sections.append(("Screen lock: keep the PC unlocked", c))

        c, l = card("Engine and analysis")
        f = QFormLayout()
        row = QHBoxLayout()
        self.engine = QLineEdit()
        self.engine.setPlaceholderText("Empty = use the bundled Stockfish")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row.addWidget(self.engine, 1)
        row.addWidget(browse)
        f.addRow("Engine (UCI .exe)", row)
        self.engine_status = QLabel()
        self.engine_status.setObjectName("muted")
        self.engine_status.setWordWrap(True)
        f.addRow("", self.engine_status)
        self.depth = QSpinBox()
        self.depth.setRange(8, 30)
        self.depth.setToolTip("16 is plenty to find the mistakes of club games. Higher is slower.")
        self.movetime = QDoubleSpinBox()
        self.movetime.setRange(0.1, 10)
        self.movetime.setSingleStep(0.1)
        self.movetime.setSuffix(" s")
        self.threads = QSpinBox()
        self.threads.setRange(0, os.cpu_count() or 8)
        self.threads.setSpecialValueText("auto")
        self.auto = QCheckBox("Analyse new games automatically after importing")
        f.addRow("Depth", self.depth)
        f.addRow("Max time per position", self.movetime)
        f.addRow("CPU threads", self.threads)
        f.addRow("", self.auto)
        self.human_level = QComboBox()
        self.human_level.addItem(f"Automatic: your rating + {human.LEVEL_ABOVE}", "auto")
        for lv in human.LEVELS:
            self.human_level.addItem(f"Players of about {lv}", str(lv))
        self.human_level.setToolTip("A drill card's solution is the best move players of this rating find (Maia), "
                                    "not Stockfish's first choice.")
        self.human_level.currentIndexChanged.connect(lambda _i: self._human_status())
        f.addRow("Drill solutions", self.human_level)
        self.human_label = QLabel()
        self.human_label.setObjectName("muted")
        self.human_label.setWordWrap(True)
        f.addRow("", self.human_label)
        l.addLayout(f)
        re = QPushButton("Re-analyse the games that count with these settings")
        re.clicked.connect(self._reanalyse)
        l.addWidget(re)
        root.addWidget(c)
        self._sections.append(("Engine and drill solutions", c))

        c, l = card("Training", "Your week goal, and how many drill cards a day you see and how well you should "
                                "still know a card when it comes back.")
        f = QFormLayout()
        self.week_goal = QSpinBox()
        self.week_goal.setRange(0, 3000)
        self.week_goal.setSingleStep(15)
        self.week_goal.setSuffix(" min per week")
        self.week_goal.setSpecialValueText("What my weekly plan adds up to")
        self.week_goal.setToolTip("Days with nothing planned count as rest days. A missed week uses one of two "
                                  "freezes instead of ending your run of weeks on goal.")
        f.addRow("Week goal", self.week_goal)
        self.daily_limit = QSpinBox()
        self.daily_limit.setRange(0, 500)
        self.daily_limit.setSuffix(" cards a day")
        self.daily_limit.setSpecialValueText("No limit")
        self.daily_limit.setToolTip("No day gets more cards than this. After a break, the backlog spreads over the "
                                    "next days instead of arriving as one wall of reviews.")
        f.addRow("Drill limit", self.daily_limit)
        self.retention = QComboBox()
        for pct in (80, 85, 90, 95):
            self.retention.addItem(f"{pct} %" + ("  (recommended)" if pct == 90 else ""), pct / 100)
        self.retention.setToolTip("Cards come back when your chance of still knowing them drops to this. Higher "
                                  "means more reviews and fewer forgotten cards.")
        f.addRow("Recall target", self.retention)
        susp = QHBoxLayout()
        self.suspended = QLabel()
        self.suspended.setObjectName("muted")
        self.unsuspend = QPushButton("Bring them back")
        self.unsuspend.clicked.connect(self._unsuspend)
        susp.addWidget(self.suspended, 1)
        susp.addWidget(self.unsuspend)
        f.addRow("Taken out", susp)
        l.addLayout(f)
        root.addWidget(c)
        self._sections.append(("Training: week goal, drill limit, recall target", c))

        c, l = card("AI coach", "The coach (Ctrl J) uses Claude, Anthropic's AI model. Connect it through Claude Code on "
                                "this PC, which uses your Claude subscription, or with an API key, billed per answer.")
        f = self.coach_form = QFormLayout()
        conn = QVBoxLayout()
        self.via_cli = QRadioButton("Claude Code on this PC (your Claude subscription)")
        self.via_api = QRadioButton("Anthropic API key (billed per answer)")
        self._conn_group = QButtonGroup(self)
        for b in (self.via_cli, self.via_api):
            self._conn_group.addButton(b)
            conn.addWidget(b)
        f.addRow("Connect with", conn)
        self._loading = False
        self.via_cli.toggled.connect(self._backend_changed)

        self.cli_box = QWidget()
        cli_lay = QVBoxLayout(self.cli_box)
        cli_lay.setContentsMargins(0, 0, 0, 0)
        cli_row = QHBoxLayout()
        self.cli_path = QLineEdit()
        self.cli_path.setPlaceholderText("Found automatically (claude.exe)")
        self.cli_path.editingFinished.connect(lambda: self._cli_status())
        cli_row.addWidget(self.cli_path, 1)
        for text, slot in (("Browse…", self._browse_cli), ("Check", self._check_cli)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            cli_row.addWidget(b)
        cli_lay.addLayout(cli_row)
        self.cli_label = QLabel()
        self.cli_label.setObjectName("muted")
        self.cli_label.setWordWrap(True)
        self.cli_label.setTextInteractionFlags(Qt.TextSelectableByMouse)  # so the commands can be copied
        cli_lay.addWidget(self.cli_label)
        f.addRow("Claude Code", self.cli_box)

        self.key_box = QWidget()
        key_lay = QVBoxLayout(self.key_box)
        key_lay.setContentsMargins(0, 0, 0, 0)
        key_row = QHBoxLayout()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        key_row.addWidget(self.key, 1)
        for text, slot in (("Save key", self._save_key), ("Check", self._check_key), ("Remove", self._remove_key)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            key_row.addWidget(b)
        key_lay.addLayout(key_row)
        self.key_status = QLabel()
        self.key_status.setObjectName("muted")
        self.key_status.setWordWrap(True)
        self.key_status.setOpenExternalLinks(True)
        key_lay.addWidget(self.key_status)
        f.addRow("API key", self.key_box)
        self.about = QPlainTextEdit()
        self.about.setFixedHeight(150)
        self.about.setToolTip("Your coach reads this before every answer. Mention what you own, your club, "
                              "how much time you have and how far you are in your books.")
        f.addRow("About you", self.about)
        self.coach_auto = QCheckBox("Write the weekly review automatically when it's due")
        f.addRow("", self.coach_auto)
        self.spent = QLabel()
        self.spent.setObjectName("muted")
        self.spent.setWordWrap(True)
        f.addRow("", self.spent)
        l.addLayout(f)
        root.addWidget(c)
        self._sections.append(("AI coach", c))

        c, l = card("Your data")
        self.data_label = QLabel()
        self.data_label.setObjectName("muted")
        self.data_label.setWordWrap(True)
        self.data_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        l.addWidget(self.data_label)
        row = QHBoxLayout()
        open_btn = QPushButton("Open data folder")
        open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(db.data_dir()))))
        row.addWidget(open_btn)
        lnk_btn = QPushButton("Add to Desktop and Start menu")
        lnk_btn.clicked.connect(self.make_shortcuts)
        row.addWidget(lnk_btn)
        row.addStretch(1)
        l.addLayout(row)
        backups_head = QLabel("Backups")
        backups_head.setStyleSheet("font-weight: 600; margin-top: 8px;")
        l.addWidget(backups_head)
        self.backup_label = QLabel()
        self.backup_label.setObjectName("muted")
        self.backup_label.setWordWrap(True)
        l.addWidget(self.backup_label)
        row = QHBoxLayout()
        for text, slot in (("Back up now", self.backup_now), ("Restore a backup…", self._restore),
                           ("Open backups folder", lambda: QDesktopServices.openUrl(
                               QUrl.fromLocalFile(str(backup.folder()))))):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        l.addLayout(row)
        export_head = QLabel("Export")
        export_head.setStyleSheet("font-weight: 600; margin-top: 8px;")
        l.addWidget(export_head)
        hint = QLabel("Your games as PGN, with your notes, marked mistakes, better lines, evaluations and clock times "
                      "as you choose; statistics for a spreadsheet; and your weekly plan for any calendar app.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        l.addWidget(hint)
        row = QHBoxLayout()
        for text, slot in (("Games (PGN)", self.export_pgn), ("Statistics (CSV)", self.export_csv),
                           ("Plan (calendar)", self.export_ics)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        l.addLayout(row)
        root.addWidget(c)
        self._sections.append(("Backups and export", c))
        self._scroll = scroll

        save_row = QHBoxLayout()
        save_row.addStretch(1)
        self.saved = QLabel()
        self.saved.setObjectName("muted")
        save_row.addWidget(self.saved)
        save = QPushButton("Save settings")
        save.setObjectName("primary")
        save.clicked.connect(self.save)
        save_row.addWidget(save)
        root.addLayout(save_row)
        root.addStretch(1)

    def refresh(self) -> None:
        self.names.setText(db.get("usernames"))
        self.chesscom.setText(db.get("chesscom_user"))
        self.lichess.setText(db.get("lichess_user"))
        self._sources_text()
        self.months.setValue(int(db.get("sync_months") or 3))
        self.sync_on_start.setChecked(db.get("sync_on_start") == "1")
        self._sync_texts()
        self.sync_card.refresh()
        self.engine.setText(db.get("engine_path"))
        self.depth.setValue(int(db.get("depth") or 16))
        self.movetime.setValue(float(db.get("movetime") or 1.0))
        self.threads.setValue(int(db.get("threads") or 0))
        self.auto.setChecked(db.get("auto_analyze") == "1")
        self.human_level.setCurrentIndex(max(0, self.human_level.findData(db.get("human_level"))))
        self._human_status()
        self._eboard_status()
        self.keep_awake.setChecked(db.get("keep_awake") == "1")
        self.awake_status()
        self.about.setPlainText(db.get("coach_about"))
        self.coach_auto.setChecked(db.get("coach_auto") == "1")
        self._loading = True  # showing the stored choice, not a new one
        (self.via_cli if coach.backend() == "cli" else self.via_api).setChecked(True)
        self._backend_changed()
        self._loading = False
        self.cli_path.setText(db.get("claude_path"))
        self._cli_status()
        self.key.clear()
        self._key_status()
        self._spent_text()
        self._engine_status()
        if self.login_worker is None or not self.login_worker.isRunning():
            self._lichess_status()
        self.data_label.setText(f"Your games, analysis, drill cards and training log are stored in one file on this "
                                f"PC: {db.db_path()}. Version {__version__}.")
        try:
            goal = int(db.get("week_goal") or 0)
        except ValueError:
            goal = 0
        self.week_goal.setValue(goal)
        self.daily_limit.setValue(srs.daily_limit())
        target = srs.retention()
        self.retention.setCurrentIndex(min(range(self.retention.count()),
                                           key=lambda i: abs(self.retention.itemData(i) - target)))
        self._suspended_text()
        self._backup_text()
        self.saved.setText("")

    # ------------------------------------------------------------------ where your games come from
    def _sync_texts(self) -> None:
        """With sync on, the backend fetches the games and this PC syncs by itself: the card says so."""
        on = self.link.connected()
        self.sources_intro.setText(SOURCES_INTRO_SYNCED if on else SOURCES_INTRO)
        self.sync_on_start.setVisible(not on)
        self.syncs_itself.setVisible(on)

    def _sources_text(self) -> None:
        con = db.db()
        sc = scope.Scope.load(con)
        for origin, row in self.source_rows.items():
            games, cards = scope.origin_numbers(con, origin)
            on = sc.use[origin]
            if not on:
                status = (f"Off · {games} game{'s' if games != 1 else ''} hidden, "
                          f"{cards} drill card{'s' if cards != 1 else ''} paused" if games else "Off")
            else:
                status = f"{games} game{'s' if games != 1 else ''}"
                if origin != "otb":
                    when = db.get(f"last_sync_{origin.replace('.', '')}", con)
                    if not (row.field.text().strip() if row.field is not None else ""):
                        status += " · add your username to sync"
                    elif when and _when(when):
                        status += f" · synced {_when(when)}"
            row.show_state(on, status, games)

    def _source_toggled(self, origin: str, on: bool) -> None:
        con = db.db()
        sc = scope.Scope.load(con)
        name = scope.ORIGIN_NAMES[origin]
        games, cards = scope.origin_numbers(con, origin)
        if not on and games:
            other = [o for o in ("lichess", "chess.com") if o != origin and sc.use[o]]
            rating = (f", and the drill's solutions follow your {scope.ORIGIN_NAMES[other[0]]} rating"
                      if origin != "otb" and other else "")
            whose = "Your over-the-board" if origin == "otb" else "Its"
            box = QMessageBox(QMessageBox.Icon.Question, f"Hide {name}'s games?" if origin != "otb" else
                              "Hide your over-the-board games?",
                              f"{whose} {games} game{'s' if games != 1 else ''} stop counting and leave the Games list. "
                              f"Their {cards} drill card{'s' if cards != 1 else ''} pause{rating}.\n\n"
                              f"Nothing is deleted. Tick {name} again to get everything back.", parent=self)
            box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            hide = box.addButton(f"Hide {name}" if origin != "otb" else "Hide them", QMessageBox.ButtonRole.AcceptRole)
            box.setDefaultButton(hide)
            box.exec()
            if box.clickedButton() is not hide:
                self.source_rows[origin].check.setChecked(True)
                return
        sc.use[origin] = on
        sc.save(con)
        self._sources_text()
        self._human_status()
        self.changed.emit()

    def _delete_source(self, origin: str) -> None:
        con = db.db()
        name = scope.ORIGIN_NAMES[origin]
        ids = [r[0] for r in con.execute("SELECT id FROM games WHERE COALESCE(origin, 'otb')=?", (origin,))]
        if not ids:
            return
        _games, cards = scope.origin_numbers(con, origin)
        what = "your over-the-board games" if origin == "otb" else f"the {len(ids)} {name} games"
        if QMessageBox.question(
                self, "Delete games", f"Delete {what} from this app for good? Their analysis, your notes and "
                f"{cards} drill card{'s' if cards != 1 else ''} go with them.\n\nYou can undo it right after; the "
                "daily backup has them too.") != QMessageBox.StandardButton.Yes:
            return
        saved = db.delete_games(con, ids)
        self._sources_text()
        self.changed.emit()

        def undo() -> None:
            db.restore_games(db.db(), saved)
            self._sources_text()
            self.changed.emit()
        self.undoable.emit(f"Deleted {len(ids)} {name} game{'s' if len(ids) != 1 else ''}.", undo)

    # ------------------------------------------------------------------ screen lock
    def _keep_awake_clicked(self, on: bool) -> None:
        """Takes effect at once, without Save settings."""
        db.put("keep_awake", "1" if on else "0")
        awake.request().follow(on)
        self.awake_status()

    def awake_status(self) -> None:
        """A line under the box only when something is wrong: Windows refused, or this isn't Windows."""
        if not awake.supported():
            self.keep_awake.setChecked(False)
            self.keep_awake.setEnabled(False)
            badge, name = "Windows only", "badgeMuted"
            text = "This works on Windows only for now. Here the computer locks after its usual time."
        elif self.keep_awake.isChecked() and awake.request().error is not None:
            badge, name = "Didn't work", "badgeCritical"
            text = ("Windows didn't let Blunderprint keep the screen on, so the PC may lock as usual. Restart the app "
                    f"to try again. (Windows error {awake.request().error})")
        else:
            self.awake_row.hide()
            return
        self.awake_badge.setText(badge)
        self.awake_badge.setObjectName(name)
        self.awake_badge.style().unpolish(self.awake_badge)  # the new object name's style from theme.py
        self.awake_badge.style().polish(self.awake_badge)
        self.awake_text.setText(text)
        self.awake_row.show()

    def _engine_status(self) -> None:
        found = analysis.find_engine(self.engine.text().strip())
        self.engine_status.setText(f"Using: {found}" if found else
                                   "No engine found. Put stockfish.exe in the 'engines' folder or browse to one.")

    def _human_status(self) -> None:
        choice = self.human_level.currentData() or "auto"
        level = human.level_for(db.db(), choice)
        self.human_level.setEnabled(level is not None)
        if level is None:
            self.human_label.setText("Maia isn't installed, so a drill card's solution is Stockfish's first choice. "
                                     "From a source checkout: python tools/fetch_maia.py")
            return
        if choice == "auto":
            rating = human.player_rating(db.db())
            basis = f"your recent rating is {rating}" if rating else "no rated games yet"
        else:
            basis = "chosen here"
        self.human_label.setText(f"Solutions are moves players of about {level} find ({basis}), from the Maia network "
                                 f"in Leela Chess Zero: {human.find_lc0()}")

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a UCI engine", "", "Programs (*.exe);;All files (*)")
        if path:
            self.engine.setText(path)
            self._engine_status()

    def save(self) -> None:
        names = ", ".join(n.strip() for n in self.names.text().split(",") if n.strip())
        cc, li = self.chesscom.text().strip(), self.lichess.text().strip()
        db.put("usernames", names)
        db.put("chesscom_user", cc)
        db.put("lichess_user", li)
        db.put("sync_months", str(self.months.value()))
        db.put("sync_on_start", "1" if self.sync_on_start.isChecked() else "0")
        db.put("engine_path", self.engine.text().strip())
        db.put("depth", str(self.depth.value()))
        db.put("movetime", str(self.movetime.value()))
        db.put("threads", str(self.threads.value() or ""))
        db.put("auto_analyze", "1" if self.auto.isChecked() else "0")
        db.put("human_level", self.human_level.currentData() or "auto")
        db.put("coach_about", self.about.toPlainText().strip())
        db.put("coach_auto", "1" if self.coach_auto.isChecked() else "0")
        db.put("week_goal", str(self.week_goal.value() or ""))
        db.put("drill_daily_limit", str(self.daily_limit.value()))
        db.put("drill_retention", str(self.retention.currentData()))
        db.put("claude_path", self.cli_path.text().strip().strip('"'))
        self._cli_status()
        if self.key.text().strip():
            self._save_key()
        self._engine_status()
        self._sources_text()
        # games imported before the names were set: work out the side now
        from .. import pgnio
        con = db.db()
        lowered = {n.lower() for n in db.usernames()}
        fixed = []
        for g in con.execute("SELECT id, white, black FROM games WHERE user_color IS NULL").fetchall():
            color = "white" if g["white"].lower() in lowered else "black" if g["black"].lower() in lowered else None
            if color:
                pgnio.update_color(con, g["id"], color)
                fixed.append(g["id"])
        self.saved.setText("Saved." + (f" Your side was set in {len(fixed)} game(s)." if fixed else ""))
        self.changed.emit()

    # ------------------------------------------------------------------ Lichess connection
    def _lichess_status(self, extra: str = "") -> None:
        con = db.db()
        on = lichess.connected(con)
        if on:
            text = f"Connected as {lichess.account_name(con) or '?'}."
            if not lichess.can_play(con):
                text += (" This connection is for puzzles only: press Connect again and approve it on Lichess to "
                         "play games in the app too.")
            until = db.get("lichess_token_expires", con)
            if until:
                text += f" The connection lasts until {until}; then press Connect Lichess again."
        else:
            text = "Not connected. Puzzles still work, but results stay in this app. Playing games needs a connection."
        self.li_status.setText(f"{extra}\n{text}".strip() if extra else text)
        self.li_connect.setText("Connect again" if on else "Connect Lichess")
        self.li_connect.setObjectName("primary" if not on or not lichess.can_play(con) else "")
        self.li_connect.style().unpolish(self.li_connect)
        self.li_connect.style().polish(self.li_connect)
        self.li_connect.setEnabled(True)
        self.li_disconnect.setEnabled(on)

    def _lichess_connect(self) -> None:
        if self.login_worker is not None and self.login_worker.isRunning():
            self.login_worker.cancel()
            return
        from .workers import LichessLoginWorker
        self.login_worker = w = LichessLoginWorker(self)
        w.urlReady.connect(self._lichess_open)
        w.done.connect(self._lichess_done)
        w.failed.connect(lambda msg: self._lichess_status(f"Not connected: {msg}"))
        w.start()
        self.li_connect.setText("Stop waiting")
        self.li_status.setText("Waiting for you to approve the connection on lichess.org in your browser…")

    def _lichess_open(self, url: str) -> None:
        if not QDesktopServices.openUrl(QUrl.fromEncoded(url.encode("ascii"))):
            self.li_status.setText(f"Open this address in your browser and approve the connection:\n{url}")

    def _lichess_done(self, tok: str, user: str, expires) -> None:
        try:
            lichess.save_token(db.db(), tok, user, expires)
        except OSError as exc:
            self._lichess_status(f"Couldn't store the connection: {exc}")
            return
        db.put("lichess_checked", "")  # read the puzzle rating next time the Puzzles tab opens
        self.lichess.setText(db.get("lichess_user"))
        self._lichess_status("Done.")
        self.changed.emit()

    def _lichess_disconnect(self) -> None:
        if QMessageBox.question(self, "Lichess", "Disconnect this app from your Lichess account? Puzzles still "
                                "work, but results stay in this app, and you can't play games here until you "
                                "connect again.") != QMessageBox.Yes:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            lichess.disconnect(db.db())
        finally:
            QApplication.restoreOverrideCursor()
        db.put("lichess_puzzle_rating", "")
        self._lichess_status("Disconnected.")
        self.changed.emit()

    # ------------------------------------------------------------------ electronic board
    def _eboard_connect(self) -> None:
        if not eboard_available():
            QMessageBox.warning(self, "Electronic board", "The Bluetooth part of the app is missing "
                                "(Python package 'bleak'). Rebuild the app with it installed.")
            return
        eboard_controller().connect_board()
        self._eboard_status()

    def _eboard_disconnect(self) -> None:
        eboard_controller().disconnect_board()
        self._eboard_status()

    def _eboard_forget(self) -> None:
        eboard_controller().forget_board()
        self._eboard_status()

    def _eboard_status_changed(self, _text: str) -> None:
        self._eboard_status()

    def _eboard_status(self) -> None:
        eb = eboard_controller()
        on = eb.link.running
        self.eb_connect.setEnabled(not on)
        self.eb_disconnect.setEnabled(on)
        self.eb_forget.setEnabled(bool(db.get("eboard_address")))
        if not on:
            saved = db.get("eboard_address")
            self.eb_status.setText(f"Not connected. Last board: {saved}" if saved else
                                   "Not connected. Switch the Pegasus on and press Connect board.")
            return
        line = eb.status_line().removeprefix("Pegasus: ")
        self.eb_status.setText(line + ("\nThe app connects to it again when it starts."
                                       if db.get("eboard_auto") == "1" else ""))

    def shutdown(self) -> None:
        if self.login_worker is not None and self.login_worker.isRunning():
            self.login_worker.cancel()
            self.login_worker.wait(2000)

    # ------------------------------------------------------------------ AI coach connection
    def _backend_changed(self, _checked: bool = False) -> None:
        cli = self.via_cli.isChecked()
        self.coach_form.setRowVisible(self.cli_box, cli)
        self.coach_form.setRowVisible(self.key_box, not cli)
        if self._loading:
            return
        db.put("coach_backend", "cli" if cli else "api")
        self._spent_text()
        self.changed.emit()

    def _spent_text(self) -> None:
        total, month = coach.spent(db.db())
        if coach.backend() == "cli":
            text = ("Through Claude Code, the coach's answers count toward the usage of the Claude account it's "
                    "signed in with.")
            if total:
                text += f" Earlier answers paid by API key: about ${total:.2f}."
        else:
            text = f"Spent on the coach so far: about ${total:.2f} (this month ${month:.2f})."
        self.spent.setText(text + " Sent to Anthropic: your statistics, mistakes with positions, plan, training log, "
                                  "milestones and the text above. Not sent: usernames, opponents' names or full PGNs.")

    def _cli_status(self, extra: str = "") -> None:
        exe = coach.find_cli(self.cli_path.text())
        if exe:
            text = f"Using {exe}. Press Check to see whether it's signed in."
        else:
            text = (f"Claude Code isn't installed on this PC. Install it in PowerShell with:\n{coach.CLI_INSTALL}\n"
                    f"Then sign in once with your Claude account:\n{coach.login_command()}")
        self.cli_label.setText(f"{extra}\n{text}".strip() if extra else text)

    def _browse_cli(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose claude.exe", os.path.expanduser("~"),
                                              "Programs (*.exe);;All files (*)")
        if path:
            self.cli_path.setText(os.path.normpath(path))
            db.put("claude_path", self.cli_path.text())
            self._cli_status()
            self.changed.emit()

    def _check_cli(self) -> None:
        exe = coach.find_cli(self.cli_path.text())
        if exe is None:
            self._cli_status()
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            st = coach.cli_status(exe)
        except coach.CliError as exc:
            QApplication.restoreOverrideCursor()
            self.cli_label.setText(str(exc))
            return
        QApplication.restoreOverrideCursor()
        if st.get("loggedIn"):
            how = st.get("subscriptionType") or st.get("authMethod") or ""
            self.cli_label.setText(f"Claude Code {st['version']} is signed in" + (f" ({how})" if how else "")
                                   + ". The coach is ready.")
        else:
            self.cli_label.setText(f"Claude Code {st['version']} is installed but not signed in. "
                                   f"Sign in once in PowerShell with:\n{coach.login_command(exe)}")

    def _key_status(self, extra: str = "") -> None:
        get = ("Get a key at <a href='https://console.anthropic.com/settings/keys' style='color:#6aabf1'>"
               "console.anthropic.com</a> (API keys; add credit under Billing).")
        if db.get("coach_key"):
            text = "A key is saved, encrypted so only your Windows account can read it."
            self.key.setPlaceholderText("Saved. Paste a new key to replace it.")
        elif coach.signed_in_with_ant():
            text = "No key saved: the coach uses your Anthropic sign-in from 'ant auth login'. " + get
            self.key.setPlaceholderText("sk-ant-…")
        else:
            text = "No key yet. " + get
            self.key.setPlaceholderText("sk-ant-…")
        self.key_status.setText(f"{extra} {text}".strip())

    def _save_key(self) -> None:
        key = self.key.text().strip()
        if not key:
            self._key_status("Paste a key first.")
            return
        try:
            coach.save_key(key)
        except OSError as exc:
            QMessageBox.warning(self, "AI coach", f"Couldn't store the key: {exc}")
            return
        self.key.clear()
        self._key_status("Saved.")
        self.changed.emit()

    def _check_key(self) -> None:
        key = self.key.text().strip() or coach.stored_key()
        if not key and not coach.has_credentials():
            self._key_status("Paste a key first.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            coach.check_key(key or None)
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            self._key_status(f"<span style='color:#f18a59'>{coach.friendly_error(exc)}</span>")
            return
        QApplication.restoreOverrideCursor()
        self._key_status("<span style='color:#53c556'>The key works.</span>"
                         + (" Press Save key to keep it." if self.key.text().strip() else ""))

    def _remove_key(self) -> None:
        if db.get("coach_key") and QMessageBox.question(
                self, "AI coach", "Remove the saved API key from this app?") == QMessageBox.Yes:
            coach.clear_key()
            self._key_status("Removed.")
            self.changed.emit()

    def make_shortcuts(self) -> None:
        from .. import shortcuts
        try:
            made, failed = shortcuts.create()
        except Exception as exc:
            QMessageBox.warning(self, "Shortcuts", f"Couldn't create the shortcuts: {exc}")
            return
        db.put("shortcut_asked", "1")
        parts = []
        if made:
            parts.append("Created:\n" + "\n".join(made))
        if failed:
            parts.append("Couldn't create:\n" + "\n".join(f"{p} ({why})" for p, why in failed))
            if any("desktop" in p.lower() for p, _ in failed):
                parts.append(shortcuts.BLOCKED_HINT)
        parts.append("If you move the Blunderprint folder, create them again here.")
        box = QMessageBox.information if not failed else QMessageBox.warning
        box(self, "Shortcuts", "\n\n".join(parts))

    # ------------------------------------------------------------------ sections, training, backups, export
    def sections(self) -> list[tuple[str, QWidget]]:
        return list(self._sections)

    def show_section(self, section: QWidget) -> None:
        self._scroll.ensureWidgetVisible(section, 0, 16)
        section.setFocus()

    def _suspended_text(self) -> None:
        n = srs.suspended_count(db.db())
        self.suspended.setText(f"{n} drill card{'s' if n != 1 else ''} you took out" if n else
                               "No cards taken out. In the Drill, 'Not a human move' and 'Suspend card' do that.")
        self.unsuspend.setVisible(bool(n))

    def _unsuspend(self) -> None:
        con = db.db()
        saved = {t: db.take_rows(con, t, "suspended IS NOT NULL", ()) for t in ("drill", "puzzle_drill")}
        n = srs.unsuspend_all(con)
        self._suspended_text()
        self.changed.emit()

        def undo() -> None:
            c = db.db()
            for t, rows in saved.items():
                db.put_rows(c, t, rows)
            self._suspended_text()
            self.changed.emit()
        self.undoable.emit(f"{n} card{'s' if n != 1 else ''} back in the drill.", undo)

    def _backup_text(self) -> None:
        all_backups = backup.backups()
        when = backup.taken(all_backups[0]) if all_backups else None
        last = f"Last backup: {when:%d %b %Y, %H:%M}." if when else "No backup yet."
        self.backup_label.setText(f"A copy of your data is made every day; the newest {backup.keep_count()} are kept "
                                  f"in {backup.folder()}. {last}")

    def backup_now(self) -> None:
        try:
            path = backup.make(db.db())
        except Exception as exc:
            QMessageBox.warning(self, "Backup", f"Couldn't make the backup: {exc}")
            return
        self._backup_text()
        self.notice.emit(f"Backed up to {path.name}.")

    def _restore(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Restore a backup", str(backup.folder()),
                                              "Blunderprint backups (*.db);;All files (*)")
        if not path:
            return
        from pathlib import Path
        chosen = Path(path)
        taken = backup.taken(chosen)
        name = f"the backup of {taken:%d %b %Y, %H:%M}" if taken else chosen.name
        con = db.db()
        kept = sync.keep_for_restore(con)  # None while not syncing
        if kept is None:
            question = (f"Replace everything in the app with {name}? Your games, drill cards and training log go back "
                        "to how they were then.")
        else:
            question = (f"Put everything back to {name}, on every device you sync? Your games, drill cards and "
                        "training log go back to how they were then; what was added since stays.")
        if QMessageBox.question(self, "Restore", question + "\n\nA copy of how things are now is made first, so you "
                                "can go back.") != QMessageBox.StandardButton.Yes:
            return
        try:
            safety = backup.restore(con, chosen)
            if kept is not None:
                sync.after_restore(con, kept)
        except Exception as exc:
            QMessageBox.warning(self, "Restore", f"Couldn't restore that file: {exc}")
            return
        awake.request().follow(db.get("keep_awake") == "1")  # the backup's Screen lock choice
        self.refresh()
        self.changed.emit()
        if kept is not None:
            self.syncNow.emit()
        sent = " Sync sends it to your backend now." if kept is not None else ""
        QMessageBox.information(self, "Restore", f"Restored {name}.{sent} How things were before is saved as "
                                f"{safety.name}, in case you want it back.")

    def _save_text(self, title: str, name: str, filt: str, make) -> None:
        from pathlib import Path
        path, _ = QFileDialog.getSaveFileName(self, title, str(Path.home() / name), filt)
        if not path:
            return
        try:
            text = make(db.db())
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        except Exception as exc:
            QMessageBox.warning(self, title, f"Couldn't export: {exc}")
            return
        self.notice.emit(f"Saved {Path(path).name}.")

    def export_pgn(self) -> None:
        """The export dialog for all games: what goes into the file, a preview, Copy or Save."""
        dlg = ExportDialog([all_games_scope(db.db())], self)
        if dlg.exec() == ExportDialog.DialogCode.Accepted and dlg.message:
            self.notice.emit(dlg.message)

    def export_csv(self) -> None:
        self._save_text("Export statistics", "blunderprint-games.csv", "CSV files (*.csv)", export.games_csv)

    def export_ics(self) -> None:
        self._save_text("Export plan", "blunderprint-plan.ics", "Calendar files (*.ics)", export.plan_ics)

    def _reanalyse(self) -> None:
        self.save()
        cond, params = scope.where(db.db())
        n = db.db().execute(f"SELECT COUNT(*) FROM games g WHERE {cond}", params).fetchone()[0]
        if QMessageBox.question(self, "Re-analyse", f"Analyse the {n} games that count again? This runs in the "
                                "background and your category corrections are kept. Other games: right-click them "
                                "in Games and choose Analyse again.") == QMessageBox.StandardButton.Yes:
            self.reanalyseAll.emit()
