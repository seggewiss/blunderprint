"""Background threads: engine analysis and online sync."""
from __future__ import annotations

import datetime as dt
import threading
import traceback

from PySide6.QtCore import QThread, Signal

from .. import analysis, db, human, lichess, pgnio


class AnalysisWorker(QThread):
    progress = Signal(str, int)  # status text, percent of the current game
    gameDone = Signal(int)
    failed = Signal(str)

    def __init__(self, game_ids, parent=None):
        super().__init__(parent)
        self._queue = list(dict.fromkeys(game_ids))
        self._lock = threading.Lock()
        self._cancel = False
        self._maia: human.Maia | None = None
        self.done = 0

    def add(self, game_ids) -> None:
        with self._lock:
            for gid in game_ids:
                if gid not in self._queue:
                    self._queue.append(gid)

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        con = db.connect()
        try:
            path = analysis.find_engine(db.get("engine_path", con))
            if not path:
                self.failed.emit("No chess engine found. Put Stockfish into the 'engines' folder of the app or "
                                 "its data folder, or choose one in Settings.")
                return
            try:
                threads = int(db.get("threads", con) or 0) or None
            except ValueError:
                threads = None
            try:
                engine = analysis.open_engine(path, threads)
            except Exception as exc:  # engine missing or not UCI
                self.failed.emit(f"Could not start the engine ({path}): {exc}")
                return
            limit = analysis.limit_from_settings(con)
            try:
                while not self._cancel:
                    with self._lock:
                        if not self._queue:
                            break
                        gid = self._queue.pop(0)
                        total = self.done + len(self._queue) + 1
                    n = self.done + 1

                    def report(i, count, n=n, total=total):
                        self.progress.emit(f"Analysing game {n} of {total}", int(100 * i / max(1, count)))

                    try:
                        analysis.analyse_and_store(con, engine, gid, limit, report, lambda: self._cancel)
                    except analysis.Cancelled:
                        break
                    except Exception as exc:
                        self.failed.emit(f"Game {gid} could not be analysed: {exc}")
                        traceback.print_exc()
                    self.done += 1
                    self.gameDone.emit(gid)
                if not self._cancel:
                    self._prepare_drill(con, engine)
            finally:
                try:
                    engine.quit()
                except Exception:
                    pass
                if self._maia is not None:
                    self._maia.quit()
        finally:
            con.close()

    def _prepare_drill(self, con, engine) -> None:
        """Work out the human-best move of every drill card that has none yet, so the Drill tab needn't wait.
        Never fails the analysis: a card left out here is worked out when the Drill shows it."""
        level = human.level_for(con)
        if level is None:
            return
        human.forget_other_levels(con, level)
        cards = human.unprepared(con, level)
        try:
            for i, (gid, ply) in enumerate(cards):
                if self._cancel:
                    return
                self.progress.emit("Finding the moves a human would play in your drill cards",
                                   int(100 * i / len(cards)))
                if self._maia is None:
                    self._maia = human.Maia(level)
                human.prepare(con, engine, self._maia, gid, ply)
        except Exception:
            traceback.print_exc()


class SyncWorker(QThread):
    status = Signal(str)
    finishedSync = Signal(list, int, str)  # new ids, duplicates, error text

    def __init__(self, jobs: list[tuple[str, str, int]], parent=None):
        """jobs: (site, username, amount) for each source to sync, one after the other."""
        super().__init__(parent)
        self.jobs = jobs

    def run(self) -> None:
        con = db.connect()
        new: list[int] = []
        dupes = 0
        errors: list[str] = []
        try:
            names = db.usernames(con)
            for site, username, amount in self.jobs:
                try:
                    if site == "chess.com":
                        n, d = pgnio.import_chesscom(con, username, amount, names, self.status.emit)
                    else:
                        n, d = pgnio.import_lichess(con, username, amount, names, self.status.emit)
                    new += n
                    dupes += d
                    db.put(f"last_sync_{site.replace('.', '')}",
                           dt.datetime.now().isoformat(timespec="minutes"), con)  # shown in Settings
                except Exception as exc:
                    msg = str(exc)
                    if "404" in msg:
                        msg = f"User '{username}' was not found on {site}."
                    errors.append(f"{site}: {msg}" if len(self.jobs) > 1 else msg)
            self.finishedSync.emit(new, dupes, " ".join(errors))
        finally:
            con.close()


class CallWorker(QThread):
    """Runs one network call off the GUI thread. The call must not touch the GUI thread's database connection."""
    done = Signal(object)
    failed = Signal(str, str)  # message, kind: 'auth' (connect again), 'rate' (wait a minute), 'refused', 'other'

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args

    def run(self) -> None:
        try:
            self.done.emit(self.fn(*self.args))
        except Exception as exc:  # shown to the player, never fatal
            kind = error_kind(exc)
            if kind == "other":
                traceback.print_exc()
            self.failed.emit(str(exc) or type(exc).__name__, kind)


def error_kind(exc: Exception) -> str:
    """'auth' (connect again), 'scope' (connect again to allow this), 'rate' (wait a minute), 'refused', 'other'."""
    if isinstance(exc, lichess.NotConnected):
        return "auth"
    if isinstance(exc, lichess.MissingScope):
        return "scope"
    if isinstance(exc, lichess.RateLimited):
        return "rate"
    if isinstance(exc, lichess.Refused):
        return "refused"
    return "other"


class StreamWorker(QThread):
    """Reads one Lichess stream (lichess.Stream) until it ends or stop() closes it."""
    opened = Signal()
    item = Signal(object)    # each JSON object (keep-alive lines are skipped)
    ended = Signal(str, str)  # message ('' when it ended normally or was stopped), kind: '', 'stopped' or error_kind

    def __init__(self, stream, parent=None):
        super().__init__(parent)
        self.stream = stream

    def stop(self) -> None:
        self.stream.close()

    def run(self) -> None:
        try:
            self.stream.open()
            self.opened.emit()
            for obj in self.stream:
                if self.stream.closed:
                    break
                if obj is not None:
                    self.item.emit(obj)
        except Exception as exc:
            if self.stream.closed or isinstance(exc, lichess.Closed):
                self.ended.emit("", "stopped")
            else:
                self.ended.emit(str(exc) or type(exc).__name__, error_kind(exc))
            return
        self.ended.emit("", "stopped" if self.stream.closed else "")


def run_call(owner, fn, *args, on_done=None, on_failed=None) -> CallWorker:
    """Start a CallWorker and keep it alive until it finishes (owner keeps a set in `_calls`)."""
    calls = getattr(owner, "_calls", None)
    if calls is None:
        calls = owner._calls = set()
    w = CallWorker(fn, *args, parent=owner)
    if on_done:
        w.done.connect(on_done)
    if on_failed:
        w.failed.connect(on_failed)
    calls.add(w)
    w.finished.connect(lambda: calls.discard(w))
    w.start()
    return w


class LichessLoginWorker(QThread):
    """Connect to Lichess: show the approval page in the browser, wait for the answer, fetch the token."""
    urlReady = Signal(str)
    done = Signal(str, str, object)  # token, username, expires_in
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            login = lichess.Login()
            self.urlReady.emit(login.url)
            if not login.wait(600, lambda: self._cancel):
                self.failed.emit("Stopped." if self._cancel else "No answer from Lichess within 10 minutes.")
                return
            tok, user, expires = login.finish()
            self.done.emit(tok, user, expires)
        except Exception as exc:
            self.failed.emit(str(exc) or type(exc).__name__)
