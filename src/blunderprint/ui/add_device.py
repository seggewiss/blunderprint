"""Settings › Sync and devices › Add a device…: a setup code for another device, as a QR code and as words to type on
the phone, until that device has joined. The PC asks the backend for its devices every 5 seconds and says so when a new
one shows up. The words are the design's."""
from __future__ import annotations

import io
from urllib.parse import urlparse

import segno
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from .. import db, sync
from ..sync_words import utc_midnight
from . import theme
from .sync_link import SyncLink

TITLE = "Add a device"
MAKING = "Making a setup code…"
SCAN = "On your phone, open Blunderprint and press Scan the code."
OR_TYPE = "Or type them in on the phone:"
ONCE = "The code works once, for 24 hours. It holds only your backend's address and this code."
JOINED = "{name} is connected. It's downloading your library now."
CANT = "Can't make a setup code: your backend can't be reached. Your games and training on this PC are fine."
CANT_LIMIT = "Can't make a setup code: Cloudflare's free limit for today is used up. Try again after {time} (midnight UTC)."
CANT_OPEN = "Can't make a setup code: 5 setup codes wait to be used already. Use one of them, or try again tomorrow."
POLL_MS = 5_000
POLL_FOR_MS = 10 * 60_000
QR_PX = 220


class AddDeviceDialog(QDialog):
    def __init__(self, link: SyncLink, parent=None):
        super().__init__(parent)
        self.link = link
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(420)
        self.join = ""                 # the join link the QR code carries
        self.known: set[str] | None = None  # the devices there were before the code; None until the backend says
        self._polls_left = 0
        self._poll = QTimer(self)
        self._poll.setInterval(POLL_MS)
        self._poll.timeout.connect(self._ask)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        lay.addWidget(self.status_label)
        self.qr = QLabel()
        self.qr.setFixedSize(QR_PX, QR_PX)
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignHCenter)
        self.typed = QLabel()
        self.typed.setWordWrap(True)
        self.typed.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.typed)
        self.once = QLabel(ONCE)
        self.once.setObjectName("muted")
        self.once.setWordWrap(True)
        lay.addWidget(self.once)

        row = QHBoxLayout()
        row.addStretch(1)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.reject)
        self.again_btn = QPushButton("Try again")
        self.again_btn.setObjectName("primary")
        self.again_btn.clicked.connect(self._make)
        self.done_btn = QPushButton("Done")
        self.done_btn.setObjectName("primary")
        self.done_btn.setDefault(True)
        self.done_btn.clicked.connect(self.accept)
        for btn in (self.close_btn, self.again_btn, self.done_btn):
            row.addWidget(btn)
        lay.addLayout(row)

        link.codeMade.connect(self._made)
        link.codeFailed.connect(self._failed)
        link.devicesListed.connect(self._listed)
        if link.status is not None:
            self.known = _ids(link.status.get("devices"))
        else:
            link.list_devices()  # its answer is the set of devices there were before the code
        self._make()

    # ------------------------------------------------------------------ the states
    def _make(self) -> None:
        self._poll.stop()
        self.status_label.setText(MAKING)
        self.status_label.setStyleSheet("")
        self.qr.hide()
        self.typed.hide()
        self.once.hide()
        self.close_btn.hide()
        self.again_btn.hide()
        self.done_btn.show()
        self.link.make_code()

    def _made(self, made: dict) -> None:
        code = str(made.get("code") or "")
        address = db.get(sync.ADDRESS)
        self.join = sync.join_link(address, code)
        buf = io.BytesIO()
        segno.make(self.join, error="m").save(buf, kind="png", scale=8, border=2, dark="#0f0f0f", light="#efefef")
        pm = QPixmap()
        pm.loadFromData(buf.getvalue(), "PNG")
        self.qr.setPixmap(pm.scaled(QR_PX, QR_PX, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation))
        host = urlparse(address).netloc or address
        self.typed.setText(f"{OR_TYPE}\nAddress  {host}\nSetup code  {sync.shown_code(code)}")
        self.status_label.setText(SCAN)
        self.qr.show()
        self.typed.show()
        self.once.show()
        self.adjustSize()  # the window grows to the QR and the words; it was small while making the code
        self._polls_left = POLL_FOR_MS // POLL_MS
        self._poll.start()

    def _failed(self, kind: str, _message: str) -> None:
        self._poll.stop()
        if kind == "limit":
            text = CANT_LIMIT.format(time=utc_midnight())
        elif kind == "code":
            text = CANT_OPEN
        else:
            text = CANT
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"color: {theme.CRITICAL_TEXT};")
        self.qr.hide()
        self.typed.hide()
        self.once.hide()
        self.done_btn.hide()
        self.close_btn.show()
        self.again_btn.show()
        self.adjustSize()

    def _listed(self, devices: list) -> None:
        known = self.known
        if known is None:  # the answer before the code: the devices there were
            self.known = _ids(devices)
            return
        if not self._poll.isActive():
            return
        new = next((d for d in devices if str(d.get("id") or "") not in known), None)
        if new is None:
            return
        self._poll.stop()
        self.status_label.setText(JOINED.format(name=str(new.get("name") or "") or "A device"))
        self.qr.hide()
        self.typed.hide()
        self.once.hide()
        self.adjustSize()

    def _ask(self) -> None:
        """Every POLL_MS while the code waits: the devices now. Stops after POLL_FOR_MS."""
        self._polls_left -= 1
        if self._polls_left <= 0:
            self._poll.stop()
            return
        self.link.list_devices()

    # ------------------------------------------------------------------ closing
    def done(self, result: int) -> None:
        self._poll.stop()
        for signal, slot in ((self.link.codeMade, self._made), (self.link.codeFailed, self._failed),
                             (self.link.devicesListed, self._listed)):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass  # not connected any more
        super().done(result)


def _ids(devices: list | None) -> set[str]:
    return {str(d.get("id") or "") for d in devices or []}
