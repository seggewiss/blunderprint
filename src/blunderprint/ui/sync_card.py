"""Settings › Sync and devices: connect this PC to the player's own backend, see whether it's up to date, the free
use, the devices and the daily copies, and stop syncing. The words are the design's ("Desktop sync: every state"); the
words without widgets are in sync_words.py."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import db, scope, sync
from ..sync_words import (
    CONNECTING,
    OK,
    SYNCING,
    UNREACHABLE,
    UPLOADING,
    copies_text,
    copy_label,
    details,
    device_line,
    pill,
    upload_text,
    utc_midnight,
)
from . import theme
from .add_device import AddDeviceDialog
from .sync_link import SyncLink

TITLE = "Sync and devices"
NOT_SET_UP = ("Keep your games, analysis and training the same on every device, and let new games come in while this "
              "PC is off. Sync goes through a small service in your own free Cloudflare account, set up once from the "
              "repo's backend folder.")
STOPPED = ("Sync is off on this PC. Your backend still has your library and keeps fetching your games. To connect "
           "again, make a new setup code.")
REMOVED = ("Your backend doesn't know this PC any more, so sync is off here. To connect again, make a new setup "
           "code.")
CONNECTED = "Your games, analysis and training, kept the same on every device through your own backend."
NOTHING_SENT = "Nothing is sent until you connect."
CHECKING = "Checking your backend…"
CONNECT_ERRORS = {
    "address": "No Blunderprint backend answers at this address. Copy it again from what the setup showed.",
    "unreachable": "No Blunderprint backend answers at this address. Copy it again from what the setup showed.",
    "code": "This setup code doesn't work: it's mistyped, or it was used already. The setup can make a new one.",
    "offline": "This PC is offline. Connect when you're back online.",
}
STOP_TITLE = "Stop syncing on this PC?"
STOP_TEXT = ("Your games and training stay on this PC, and your backend keeps what it has. New games stop arriving by "
             "themselves: Sync games fetches them directly again.")
REMOVE_TEXT = ("It stops syncing at once. What's on it stays on it, and your library here and on your backend stays as it "
               "is. To add it again, use Add a device….")
DANGER_BUTTON = "background: #b3292a; border-color: #b3292a; color: white; font-weight: 600;"


# ------------------------------------------------------------------ the card

class SyncCard(QFrame):
    def __init__(self, link: SyncLink, parent=None):
        super().__init__(parent)
        self.link = link
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        title = QLabel(TITLE)
        title.setObjectName("h2")
        lay.addWidget(title)
        self.intro = QLabel()
        self.intro.setObjectName("muted")
        self.intro.setWordWrap(True)
        lay.addWidget(self.intro)

        # Not connected: the backend's address and a setup code
        self.form = QWidget()
        fl = QVBoxLayout(self.form)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(6)
        self.fields = QWidget()
        fields = QFormLayout(self.fields)
        fields.setContentsMargins(0, 0, 0, 0)
        self.address = QLineEdit()
        self.address.setPlaceholderText("https://blunderprint-sync.….workers.dev")
        self.address.setMaximumWidth(460)
        self.code = QLineEdit()
        self.code.setPlaceholderText("8 letters and digits")
        self.code.setMaximumWidth(220)
        for w in (self.address, self.code):
            w.textChanged.connect(lambda _t: self._form_buttons())
        self.code.returnPressed.connect(self._connect)
        fields.addRow(_label("Backend address"), self.address)
        fields.addRow(_label("Setup code"), self.code)
        fl.addWidget(self.fields)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color: {theme.CRITICAL_TEXT};")
        fl.addWidget(self.error)
        row = QHBoxLayout()
        self.connect_btn = QPushButton("Connect this PC")
        self.connect_btn.setObjectName("primary")
        self.connect_btn.clicked.connect(self._connect)
        row.addWidget(self.connect_btn)
        row.addStretch(1)
        fl.addLayout(row)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        fl.addWidget(self.note)
        lay.addWidget(self.form)

        # The first upload
        self.upload = QWidget()
        ul = QVBoxLayout(self.upload)
        ul.setContentsMargins(0, 0, 0, 0)
        ul.setSpacing(6)
        head = QLabel("Sending your library")
        head.setStyleSheet("font-weight: 600;")
        ul.addWidget(head)
        self.upload_numbers = QLabel()
        self.upload_numbers.setObjectName("muted")
        ul.addWidget(self.upload_numbers)
        self.upload_bar = QProgressBar()
        self.upload_bar.setRange(0, 100)
        self.upload_bar.setAccessibleName("Sending your library")
        ul.addWidget(self.upload_bar)
        meanwhile = QLabel("You can keep using Blunderprint meanwhile.")
        meanwhile.setObjectName("muted")
        ul.addWidget(meanwhile)
        lay.addWidget(self.upload)

        # Connected: the state, then the details
        self.state_row = QFrame()
        self.state_row.setObjectName("syncState")
        sl = QHBoxLayout(self.state_row)
        sl.setContentsMargins(12, 8, 8, 8)
        sl.setSpacing(10)
        self.badge = QLabel()
        sl.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.state_text = QLabel()
        self.state_text.setObjectName("muted")
        self.state_text.setWordWrap(True)
        sl.addWidget(self.state_text, 1)
        self.state_btn = QPushButton()
        self.state_btn.clicked.connect(lambda: self.link.round(manual=True))
        sl.addWidget(self.state_btn)
        lay.addWidget(self.state_row)

        self.info = QWidget()
        il = QFormLayout(self.info)
        il.setContentsMargins(0, 0, 0, 0)
        il.setVerticalSpacing(8)
        self.rows: dict[str, QLabel] = {}
        for name in ("Backend", "Today", "New games"):
            lab = QLabel()
            lab.setObjectName("muted")
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.rows[name] = lab
            il.addRow(_label(name), lab)
        self.devices_box = QWidget()
        dl = QVBoxLayout(self.devices_box)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(8)
        self._device_list = QWidget()  # the device rows, rebuilt when the devices change
        self._device_lay = QVBoxLayout(self._device_list)
        self._device_lay.setContentsMargins(0, 0, 0, 0)
        self._device_lay.setSpacing(6)
        self._device_rows: list[tuple[str, str]] | None = []
        dl.addWidget(self._device_list)
        add_row = QHBoxLayout()
        self.add_btn = QPushButton("Add a device…")
        self.add_btn.clicked.connect(self._add_device)
        add_row.addWidget(self.add_btn)
        add_row.addStretch(1)
        dl.addLayout(add_row)
        il.addRow(_label("Devices"), self.devices_box)
        copies = QWidget()
        cl = QVBoxLayout(copies)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(8)
        self.rows["Copies"] = lab = QLabel()
        lab.setObjectName("muted")
        lab.setWordWrap(True)
        cl.addWidget(lab)
        buttons = QHBoxLayout()
        self.download_btn = QPushButton("Download a copy…")
        self.download_btn.clicked.connect(self._download)
        self.copy_btn = QPushButton("Make a copy now")
        self.copy_btn.clicked.connect(self.link.make_copy)
        buttons.addWidget(self.download_btn)
        buttons.addWidget(self.copy_btn)
        buttons.addStretch(1)
        cl.addLayout(buttons)
        il.addRow(_label("Copies"), copies)
        lay.addWidget(self.info)
        row = QHBoxLayout()
        self.stop_btn = QPushButton("Stop syncing on this PC…")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.clicked.connect(self._stop)
        row.addWidget(self.stop_btn)
        row.addStretch(1)
        lay.addLayout(row)

        link.changed.connect(self.show_state)

    def refresh(self) -> None:
        """Settings is on screen: the stored address, the backend's status if it's old, and every line."""
        self.link.want_status()
        self.show_state()

    def show_state(self) -> None:
        link = self.link
        if not self.address.text().strip():  # the address it was connected to, for connecting again
            self.address.setText(db.get(sync.ADDRESS))
        on, state = link.connected(), link.state
        connecting, uploading = state == CONNECTING, state == UPLOADING
        self.form.setVisible(connecting or (not on and not uploading))
        self.upload.setVisible(uploading)
        self.state_row.setVisible(on and not connecting and not uploading)
        self.info.setVisible(on and not connecting and not uploading)
        self.stop_btn.setVisible(on and not connecting and not uploading)
        if connecting:
            self.intro.hide()
            self.fields.hide()
            self.error.hide()
            self.note.setText(CHECKING)
            self.connect_btn.setText("Connecting…")
            self.connect_btn.setEnabled(False)
            return
        self.intro.show()
        self.connect_btn.setText("Connect this PC")
        if uploading:
            self.intro.setText(CONNECTED)
            sent, total = link.upload
            games = db.db().execute("SELECT COUNT(*) FROM games").fetchone()[0]
            self.upload_numbers.setText(upload_text(games, sent, total))
            self.upload_bar.setValue(round(100 * sent / total) if total else 0)
            return
        if not on:
            self.intro.setText(REMOVED if link.removed else STOPPED if db.get(sync.ADDRESS) else NOT_SET_UP)
            self.fields.show()
            error = CONNECT_ERRORS.get(link.connect_error, "")
            if link.connect_error == "limit":
                error = (f"Cloudflare's free limit for today is used up. Connect again after {utc_midnight()} "
                         "(midnight UTC).")
            elif link.connect_error and not error:
                error = f"Connecting didn't work: {link.message or link.connect_error}"
            self.error.setText(error)
            self.error.setVisible(bool(error))
            self.note.setText(NOTHING_SENT)
            self.note.setVisible(not db.get(sync.ADDRESS))
            self._form_buttons()
            return
        self.intro.setText(CONNECTED)
        badge, style, text, button = pill(state, link.sending, link.last_sync())
        self.badge.setText(badge)
        if self.badge.objectName() != style:
            self.badge.setObjectName(style)
            self.badge.style().unpolish(self.badge)
            self.badge.style().polish(self.badge)
        self.state_text.setText(text)
        self.state_text.setToolTip(link.message if state == UNREACHABLE else "")
        self.state_btn.setText(button or "Sync now")
        self.state_btn.setVisible(bool(button))
        self.state_btn.setEnabled(state != SYNCING)
        sc = scope.Scope.load()
        names = [scope.ORIGIN_NAMES[o] for o, key in (("chess.com", "chesscom_user"), ("lichess", "lichess_user"))
                 if sc.use[o] and db.get(key).strip()]
        for name, text in details(link.status, db.get(sync.ADDRESS), names).items():
            if name in self.rows:  # the Devices row is the device rows below
                self.rows[name].setText(text)
        self._show_devices()
        copies = (link.status or {}).get("copies") or []
        old = copies_text(copies)[1] if link.status is not None else False
        self.rows["Copies"].setStyleSheet(f"color: {theme.WARNING};" if old else "")
        self.download_btn.setVisible(bool(copies))
        self.copy_btn.setVisible(old)
        self.copy_btn.setEnabled(state in (OK, SYNCING) and not link.busy())

    def _form_buttons(self) -> None:
        if self.link.state != CONNECTING:
            self.connect_btn.setEnabled(bool(self.address.text().strip() and self.code.text().strip()))

    def _connect(self) -> None:
        address, code = self.address.text().strip(), self.code.text().strip()
        if address and code and self.link.state != CONNECTING:
            self.link.connect_device(address, code)
            self.code.clear()

    def _stop(self) -> None:
        box = QMessageBox(QMessageBox.Icon.NoIcon, STOP_TITLE, STOP_TEXT, parent=self)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        stop = box.addButton("Stop syncing", QMessageBox.ButtonRole.DestructiveRole)
        stop.setStyleSheet(DANGER_BUTTON)
        box.exec()
        if box.clickedButton() is stop:
            self.link.stop()

    def _show_devices(self) -> None:
        """One row per device, with Remove… for each other device. Rebuilt only when the devices or their lines changed,
        so the card doesn't flicker on every redraw."""
        status = self.link.status
        devices = [] if status is None else status.get("devices") or []
        rows = None if status is None else [(str(d.get("id") or ""), device_line(d)) for d in devices]
        if rows == self._device_rows:
            return
        self._device_rows = rows
        while (item := self._device_lay.takeAt(0)) is not None:
            if (old := item.widget()) is not None:
                old.hide()
                old.setParent(None)
                old.deleteLater()
        if status is None:
            self._device_lay.addWidget(_muted("…"))
        for d in devices:
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(10)
            hl.addWidget(_muted(device_line(d)), 1)
            if not d.get("you"):
                name = str(d.get("name") or "A device")
                device_id = str(d.get("id") or "")
                remove = QPushButton("Remove…")
                remove.clicked.connect(lambda _checked=False, did=device_id, n=name: self._remove(did, n))
                hl.addWidget(remove)
            self._device_lay.addWidget(row)

    def _remove(self, device_id: str, name: str) -> None:
        box = QMessageBox(QMessageBox.Icon.NoIcon, f"Remove {name}?", REMOVE_TEXT, parent=self)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        remove = box.addButton("Remove", QMessageBox.ButtonRole.DestructiveRole)
        remove.setStyleSheet(DANGER_BUTTON)
        box.exec()
        if box.clickedButton() is remove:
            self.link.remove_device(device_id)

    def _add_device(self) -> None:
        AddDeviceDialog(self.link, self).exec()
        self.link.want_status()

    def _download(self) -> None:
        copies = (self.link.status or {}).get("copies") or []
        if not copies:
            return
        labels = [copy_label(c) for c in copies]
        choice, ok = QInputDialog.getItem(self, "Download a copy", "Which copy? It's saved in your backups folder.",
                                          labels, 0, False)
        if ok and choice in labels:
            self.link.download(copies[labels.index(choice)])


def _label(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setFixedWidth(120)
    return lab


def _muted(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setWordWrap(True)
    return lab
