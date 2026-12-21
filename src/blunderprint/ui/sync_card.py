"""Settings › Sync and devices: connect this PC to the player's own backend, see whether it's up to date, the free
use, the devices and the daily copies, and stop syncing. The words are the design's ("Desktop sync: every state")."""
from __future__ import annotations

import datetime as dt
from urllib.parse import urlparse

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
from . import theme
from .sync_link import CONNECTING, LIMIT, OFFLINE, OK, SYNCING, UNREACHABLE, UPLOADING, SyncLink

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
FREE_ROWS = 100_000  # D1 Free: rows written a day
KEEP_COPIES = 14
OLD_COPY_DAYS = 3


# ------------------------------------------------------------------ the words, without widgets (tested on their own)

def day(t: dt.datetime | dt.date, today: dt.date | None = None) -> str:
    """'today', 'yesterday', '18 Dec'."""
    d = t.date() if isinstance(t, dt.datetime) else t
    days = ((today or dt.date.today()) - d).days
    return "today" if days == 0 else "yesterday" if days == 1 else f"{d.day} {d:%b}"


def when(t: dt.datetime, today: dt.date | None = None) -> str:
    """'today at 09:12', 'yesterday at 18:40', '12 Dec at 10:03'."""
    return f"{day(t, today)} at {t:%H:%M}"


def moment(value: object) -> dt.datetime | None:
    """A time from the backend (milliseconds since 1970, or ISO 8601), as local time without a zone."""
    try:
        if isinstance(value, (int, float)):
            return dt.datetime.fromtimestamp(value / 1000)
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None
    return t.astimezone().replace(tzinfo=None) if t.tzinfo else t


def synced(last: dt.datetime | None, now: dt.datetime | None = None) -> str:
    if last is None:
        return "Not synced yet"
    minutes = int(((now or dt.datetime.now()) - last).total_seconds() // 60)
    if minutes < 1:
        return "Synced just now"
    if minutes < 60:
        return f"Synced {minutes} minute{'s' if minutes != 1 else ''} ago"
    return f"Synced {when(last)}"


def utc_midnight(now: dt.datetime | None = None) -> str:
    """The next midnight UTC in local time ('01:00' in Berlin in winter): when Cloudflare's daily limits start over."""
    now = now or dt.datetime.now(dt.UTC)
    nxt = (now.astimezone(dt.UTC) + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return f"{nxt.astimezone():%H:%M}"


def pill(state: str, sending: int = 0, last: dt.datetime | None = None,
         now: dt.datetime | None = None) -> tuple[str, str, str, str]:
    """The status line: the badge's words, its style, the text beside it and its button ('' for none)."""
    if state == SYNCING:
        text = f"Sending {sending:,} change{'s' if sending != 1 else ''}" if sending else "Checking for new changes"
        return "Syncing…", "badge", text, "Sync now"
    if state == OFFLINE:
        return "Offline", "badgeMuted", "Your changes wait on this PC and go out when you're back online.", ""
    if state == UNREACHABLE:
        return ("Can't reach your backend", "badgeCritical", "Trying again in 5 minutes. Your changes wait on this PC.",
                "Try now")
    if state == LIMIT:
        return ("Today's free limit is used up", "badgeWarning",
                f"Cloudflare takes no more changes until {utc_midnight()} (midnight UTC). They wait on this PC and go "
                "out then.", "")
    return "Up to date", "badgeGood", synced(last, now), "Sync now"


def upload_text(games: int, sent: int, total: int) -> str:
    pct = round(100 * sent / total) if total else 0
    return f"{games:,} game{'s' if games != 1 else ''}, {total:,} rows · {pct} %"


def size_text(size: int) -> str:
    return f"{max(0.1, size / 1_000_000):.1f} MB"


def sources_text(names: list[str]) -> str:
    return " and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + " and " + names[-1]


def details(status: dict | None, address: str, sources: list[str], today: dt.date | None = None) -> dict[str, str]:
    """The card's rows: Backend, Today, New games, Devices, Copies ('…' until the backend has answered)."""
    today = today or dt.date.today()
    host = urlparse(address).netloc or address
    rows = {"Backend": f"{host}, in your Cloudflare account"}
    if status is None:
        return {**rows, "Today": "…", "New games": "…", "Devices": "…", "Copies": "…"}
    devices = status.get("devices") or []
    mine = next((d for d in devices if d.get("you")), None)
    created = moment(mine.get("created")) if mine else None
    first = " (your first upload)" if created and created.date() == today else ""
    rows["Today"] = f"{int(status.get('written_today') or 0):,} of {FREE_ROWS:,} free rows written{first}"
    fetch = status.get("fetch")
    if not sources:
        rows["New games"] = "Nothing to fetch: add your chess.com or Lichess username above."
    else:
        every = f"Fetched every hour from {sources_text(sources)}."
        at = moment(fetch.get("at")) if fetch else None
        if fetch and at:
            error = str(fetch.get("error") or "")
            rows["New games"] = f"{every} Last fetch {when(at, today)}: {int(fetch.get('added') or 0)} new." + (
                f" {error}" if error else "")
        else:
            rows["New games"] = f"{every} No fetch yet."
    lines = []
    for d in devices:
        since = moment(d.get("created"))
        lines.append(" · ".join(x for x in ("This PC" if d.get("you") else str(d.get("name") or "A device"),
                                            str(d.get("platform") or ""),
                                            f"connected {day(since, today)}" if since else "") if x))
    rows["Devices"] = "\n".join(lines) or "—"
    rows["Copies"] = copies_text(status.get("copies") or [], today)[0]
    return rows


def copies_text(copies: list[dict], today: dt.date | None = None) -> tuple[str, bool]:
    """What the Copies row says, and whether the last copy is old (3 days or more)."""
    today = today or dt.date.today()
    every = f"One a day while this PC is on; the last {KEEP_COPIES} are kept."
    if not copies:
        return f"{every} No copy yet.", False
    newest = copies[0]
    made = moment(newest.get("uploaded"))
    try:
        made_on = dt.date.fromisoformat(str(newest.get("name", ""))[:10])
    except ValueError:
        made_on = made.date() if made else today
    days = (today - made_on).days
    if days >= OLD_COPY_DAYS:
        return (f"No copy for {days} days. A copy is made once a day while this PC is on and online; the last one is "
                f"from {made_on.day} {made_on:%b}.", True)
    last = when(made, today) if made else day(made_on, today)
    return f"{every} Last copy {last}, {size_text(int(newest.get('size') or 0))}.", False


def copy_label(copy: dict, today: dt.date | None = None) -> str:
    made = moment(copy.get("uploaded"))
    return f"{when(made, today) if made else copy.get('name')} · {size_text(int(copy.get('size') or 0))}"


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
        for name in ("Backend", "Today", "New games", "Devices"):
            lab = QLabel()
            lab.setObjectName("muted")
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.rows[name] = lab
            il.addRow(_label(name), lab)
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
            self.rows[name].setText(text)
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
        stop.setStyleSheet("background: #b3292a; border-color: #b3292a; color: white; font-weight: 600;")
        box.exec()
        if box.clickedButton() is stop:
            self.link.stop()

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
