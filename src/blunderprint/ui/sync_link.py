"""The desktop side of sync (docs/sync.md): a round at start, every 5 minutes and soon after a change; Sync games
through the backend; the daily copy; connecting and stopping. One job at a time, each on its own thread with its own
database connection."""
from __future__ import annotations

import datetime as dt
import sqlite3
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from .. import db, sync
from ..sync_words import CONNECTING, LIMIT, OFF, OFFLINE, OK, SYNCING, UNREACHABLE, UPLOADING

ROUND_EVERY_MS = 5 * 60_000   # a round every 5 minutes while the app is open
CHANGE_CHECK_MS = 30_000      # and within half a minute of a change made here
STATUS_EVERY_S = 60           # the card asks for the backend's status at most once a minute (KV lists: 1,000 a day)
COPY_RETRY_S = 3600           # a copy that failed is tried again after an hour, not every round


@dataclass
class Result:
    job: str
    round: sync.Round | None = None
    status: dict | None = None
    fetch: dict | None = None    # Sync games: what the backend's fetch found
    copy: str = ""               # the name of a copy sent
    path: Path | None = None     # a copy saved in the backups folder
    code_made: dict | None = None  # a setup code for another device: {"code", "expires"}
    devices: list | None = None  # the devices the backend knows
    error: str = ""              # a SyncError's kind; '' when it worked
    message: str = ""
    notes: list[str] = field(default_factory=list)


Progress = Callable[[int, int], None]
JobFn = Callable[[sqlite3.Connection, Result, Progress], None]


class Job(QThread):
    """Runs fn(con, result, progress) on its own connection; a SyncError's kind ends up in result.error."""
    progress = Signal(int, int)  # rows sent, rows to send
    done = Signal(object)        # Result

    def __init__(self, name: str, fn: JobFn, parent=None):
        super().__init__(parent)
        self.result = Result(name)
        self.fn = fn

    def run(self) -> None:
        con = db.connect()
        try:
            self.fn(con, self.result, self.progress.emit)
        except sync.SyncError as exc:
            self.result.error, self.result.message = exc.kind, str(exc)
        except Exception as exc:  # shown in the card as an error, never fatal
            self.result.error, self.result.message = "error", str(exc) or type(exc).__name__
            traceback.print_exc()
        finally:
            con.close()
        self.done.emit(self.result)


class SyncLink(QObject):
    changed = Signal()               # the state changed: the card draws again
    progress = Signal(int, int)      # the first upload: rows sent, rows to send
    gamesArrived = Signal(list)      # new games a round brought by itself
    gamesSynced = Signal(list, int, str)  # Sync games through the backend: new ids, already here, the fetch's error
    gamesFailed = Signal(str)        # Sync games couldn't use the backend: fetch directly instead
    pulled = Signal()                # rows came in: the screen on show draws again
    copySaved = Signal(object)       # Path of a copy saved in the backups folder
    copyFailed = Signal(str)
    codeMade = Signal(dict)          # a setup code for another device: {"code", "expires"}
    codeFailed = Signal(str, str)    # why no code was made (a SyncError's kind), and its message
    devicesListed = Signal(list)     # the devices the backend knows

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = OK if sync.connected(db.db()) else OFF
        self.connect_error = ""      # why Connect this PC didn't work: a SyncError's kind
        self.removed = False         # the backend no longer knows this device
        self.message = ""            # the last error's own words (a tooltip)
        self.status: dict | None = None
        self.sending = 0             # changes going out in the round that runs
        self.upload = (0, 0)         # the first upload: rows sent, rows to send
        self.job: Job | None = None
        self._queued: tuple[str, JobFn, str | None] | None = None
        self._status_at = 0.0
        self._copy_failed: float | None = None
        self._waiting = False       # after a failed round: the next try is the 5-minute one (or Try now)
        self._every = QTimer(self)
        self._every.timeout.connect(lambda: self.round())
        self._changes = QTimer(self)
        self._changes.timeout.connect(self._check_changes)

    # ------------------------------------------------------------------ state
    def connected(self) -> bool:
        return sync.connected(db.db())

    def busy(self) -> bool:
        return self.job is not None and self.job.isRunning()

    def last_sync(self) -> dt.datetime | None:
        try:
            return dt.datetime.fromisoformat(db.get(sync.LAST_SYNC))
        except ValueError:
            return None

    def start(self) -> None:
        """While connected: the timers, and a round now."""
        if not self.connected():
            return
        self._every.start(ROUND_EVERY_MS)
        self._changes.start(CHANGE_CHECK_MS)
        self.round()

    def shutdown(self) -> None:
        self._every.stop()
        self._changes.stop()
        self._queued = None
        if self.busy():
            assert self.job is not None
            self.job.wait(3000)

    def _check_changes(self) -> None:
        self.changed.emit()  # "Synced 2 minutes ago" moves on
        if not self._waiting and not self.busy() and sync.pending(db.db()):
            self.round()

    # ------------------------------------------------------------------ jobs
    def _run(self, name: str, fn: JobFn, state: str | None = None) -> None:
        if self.busy():
            if name == "devices" and self._queued is not None:
                return  # a waiting poll doesn't push out a round or another job that's queued
            self._queued = (name, fn, state)  # the newest wish waits for the job that runs
            return
        if state:
            self.state = state
        self.job = job = Job(name, fn, self)
        job.progress.connect(self._progress)
        job.done.connect(self._done)
        job.start()
        self.changed.emit()

    def round(self, manual: bool = False) -> None:
        """Push, pull, import new games; the day's copy when it's due; the status when the card wants it."""
        if not self.connected():
            return
        self._waiting = False
        if self.busy() and not manual:
            return
        self.sending = sync.pending(db.db())
        copy = self._copy_failed is None or time.monotonic() - self._copy_failed > COPY_RETRY_S
        status = self._status_stale()

        def fn(con: sqlite3.Connection, res: Result, progress: Progress) -> None:
            remote = _remote(con)
            res.round = sync.run(con, remote, progress)
            if copy and sync.copy_due(con):
                _send_copy(con, remote, res)
            if status or res.copy:
                res.status = remote.status()
        self._run("round", fn, UPLOADING if self.state == UPLOADING else SYNCING)

    def sync_games(self) -> None:
        """Sync games: the backend fetches now, then a round brings the new games here."""
        self.sending = sync.pending(db.db())

        def fn(con: sqlite3.Connection, res: Result, _progress: Progress) -> None:
            remote = _remote(con)
            res.fetch = remote.fetch()
            res.round = sync.run(con, remote)
        self._run("games", fn, SYNCING)

    def connect_device(self, address: str, code: str) -> None:
        """Connect this PC with a setup code, then send the library."""
        self.connect_error = ""
        self.removed = False
        self.upload = (0, 0)

        def fn(con: sqlite3.Connection, res: Result, progress: Progress) -> None:
            remote = sync.connect(con, address, code)
            res.notes.append("connected")
            res.round = sync.run(con, remote, progress)
            _send_copy(con, remote, res)
            res.status = remote.status()
        self._run("connect", fn, CONNECTING)

    def stop(self) -> None:
        """Stop syncing on this PC: its token stops working, the backend keeps the library."""
        self._every.stop()
        self._changes.stop()

        def fn(con: sqlite3.Connection, _res: Result, _progress: Progress) -> None:
            sync.disconnect(con)
        self._run("stop", fn, SYNCING)

    def make_code(self) -> None:
        """A setup code for another device: the Add a device window shows it as a QR code and as words."""
        def fn(con: sqlite3.Connection, res: Result, _progress: Progress) -> None:
            res.code_made = _remote(con).make_code()
        self._run("code", fn)

    def list_devices(self) -> None:
        """The devices the backend knows, for Add a device…: it polls until a new one shows up."""
        def fn(con: sqlite3.Connection, res: Result, _progress: Progress) -> None:
            res.devices = _remote(con).devices()
        self._run("devices", fn)

    def remove_device(self, device_id: str) -> None:
        """Remove another device from the backend; the status after it is what the card shows."""
        def fn(con: sqlite3.Connection, res: Result, _progress: Progress) -> None:
            remote = _remote(con)
            remote.remove(device_id)
            res.status = remote.status()
        self._run("remove", fn)

    def want_status(self) -> None:
        """The card is on screen: the backend's status, if the one we have is older than a minute."""
        if self.connected() and self._status_stale() and not self.busy():
            def fn(con: sqlite3.Connection, res: Result, _progress: Progress) -> None:
                res.status = _remote(con).status()
            self._run("status", fn)

    def make_copy(self) -> None:
        def fn(con: sqlite3.Connection, res: Result, _progress: Progress) -> None:
            remote = _remote(con)
            res.copy = sync.upload_copy(con, remote)
            res.status = remote.status()
        self._run("copy", fn)

    def download(self, copy: dict) -> None:
        def fn(con: sqlite3.Connection, res: Result, _progress: Progress) -> None:
            res.path = sync.download_copy(_remote(con), copy)
        self._run("download", fn)

    def _status_stale(self) -> bool:
        return self.status is None or time.monotonic() - self._status_at > STATUS_EVERY_S

    # ------------------------------------------------------------------ results
    def _progress(self, sent: int, total: int) -> None:
        if self.state in (CONNECTING, UPLOADING) or total > sync.CHUNK:
            self.state = UPLOADING
            self.upload = (sent, total)
            self.progress.emit(sent, total)
            self.changed.emit()

    def _done(self, res: Result) -> None:
        self.job = None
        if any(n.startswith("copy:") for n in res.notes):
            self._copy_failed = time.monotonic()
        elif res.copy:
            self._copy_failed = None
        if res.status is not None:
            self.status = res.status
            self._status_at = time.monotonic()
            self._note_fetch(res.status.get("fetch"))
        if res.job == "connect" and "connected" not in res.notes:
            self.state = OFF
            self.connect_error = res.error or "error"
            self.message = res.message
        elif res.job == "stop":
            self.state = OFF
            self.status = None
        elif res.job == "download":
            if res.path is not None:
                self.copySaved.emit(res.path)
            else:
                self.copyFailed.emit(res.message)
        elif res.job in ("code", "devices") and res.error != "auth":  # these don't change the card's state
            if res.job == "devices" and not res.error:
                if self.status is not None:  # the card's list follows too: a phone that just joined shows at once
                    self.status = {**self.status, "devices": res.devices or []}
                self.devicesListed.emit(res.devices or [])
            elif res.job == "code" and res.error:
                self.codeFailed.emit(res.error, res.message)
            elif res.job == "code":
                self.codeMade.emit(res.code_made or {})
        elif res.error:
            self._failed(res)
        elif res.job in ("round", "games", "connect", "copy", "status"):
            if res.job != "status" or self.state not in (OFFLINE, UNREACHABLE, LIMIT):
                self.state = OK
        if res.job == "connect" and "connected" in res.notes and not self._every.isActive():
            self._every.start(ROUND_EVERY_MS)
            self._changes.start(CHANGE_CHECK_MS)
        if res.round is not None:
            if res.round.pulled:
                self.pulled.emit()
            if res.job == "games":
                self.gamesSynced.emit(res.round.new_games, res.round.known, str((res.fetch or {}).get("error") or ""))
            elif res.round.new_games:
                self.gamesArrived.emit(res.round.new_games)
        elif res.job == "games":
            self.gamesFailed.emit(res.message or res.error)
        self.changed.emit()
        if self._queued is not None:
            name, fn, state = self._queued
            self._queued = None
            self._run(name, fn, state)

    def _failed(self, res: Result) -> None:
        self.message = res.message
        if res.error == "auth":  # removed from the backend: sync stops here, without asking the backend again
            con = db.db()
            sync.uninstall(con)
            db.put(sync.TOKEN, "", con)
            db.put(sync.DEVICE, "", con)
            self._every.stop()
            self._changes.stop()
            self.state, self.removed, self.status = OFF, True, None
            return
        self.state = {"offline": OFFLINE, "limit": LIMIT}.get(res.error, UNREACHABLE)
        self._waiting = True

    def _note_fetch(self, fetch: dict | None) -> None:
        """The backend's last game fetch is when each source was synced, as Where your games come from shows it."""
        if not fetch or not fetch.get("at"):
            return
        at = dt.datetime.fromtimestamp(int(fetch["at"]) / 1000).isoformat(timespec="minutes")
        failed = failed_sources(str(fetch.get("error") or ""))
        for site, _word in SOURCE_WORDS:
            if site not in failed:
                db.put(f"last_sync_{site.replace('.', '')}", at)


SOURCE_WORDS = (("chess.com", "Chess.com:"), ("lichess", "Lichess:"))


def failed_sources(error: str) -> list[str]:
    """The sources the backend's fetch couldn't get games from, by its error ("Lichess: too many requests; …")."""
    return [site for site, word in SOURCE_WORDS if word in error]


def _remote(con: sqlite3.Connection) -> sync.Backend:
    remote = sync.backend(con)
    if remote is None:
        raise sync.SyncError("auth", "This PC isn't connected.")
    return remote


def _send_copy(con: sqlite3.Connection, remote: sync.Backend, res: Result) -> None:
    """The day's copy. A copy that doesn't go out doesn't fail the round: it's tried again in an hour."""
    try:
        res.copy = sync.upload_copy(con, remote)
    except sync.SyncError as exc:
        res.notes.append(f"copy: {exc.kind} {exc}")
