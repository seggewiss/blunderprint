"""DGT Pegasus over Bluetooth LE: a background connection (bleak, asyncio thread) and the controller that
turns the board's lifts and placements into moves on the BoardWidget you're looking at, and lights the
board's LEDs for moves you still have to copy onto it."""
from __future__ import annotations

import asyncio
import threading
import time
import traceback
import weakref

import chess
import shiboken6
from PySide6.QtCore import QObject, QTimer, Signal

from .. import db, eboard

SETTLE_MS = 250          # a move counts once the pieces have stood still this long
BATTERY_EVERY = 120      # s between battery readings
SCAN_TIMEOUT = 12.0      # s per search for the board
RETRY_DELAY = 5.0        # s before searching again after the board was lost


def available() -> bool:
    try:
        import bleak  # noqa: F401
        return True
    except Exception:
        return False


class PegasusLink(QObject):
    """The Bluetooth connection. Lives in the GUI thread; the work runs on its own asyncio thread.
    Signals are emitted from that thread and arrive queued in the GUI thread."""
    state = Signal(str, str)      # 'off' | 'searching' | 'connecting' | 'connected' | 'error', text for the player
    occupancy = Signal(object)    # set of occupied squares (a full board reading)
    field = Signal(int, bool)     # square, True = piece placed / False = lifted
    battery = Signal(int, bool)   # percent, charging
    found = Signal(str, str)      # address, name of the board connected to

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop: asyncio.Event | None = None
        self._leds_wanted: bytes | None = None
        self._leds_event: asyncio.Event | None = None
        self._ready = threading.Event()
        self._dumped: asyncio.Event | None = None
        self.running = False

    # ------------------------------------------------------------------ GUI thread
    def start(self, address: str = "") -> None:
        if self.running:
            return
        self.running = True
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, args=(address,), name="pegasus", daemon=True)
        self._thread.start()
        self._ready.wait(2)

    def stop(self, wait: float = 3.0) -> None:
        if not self.running:
            return
        self.running = False
        loop, stop = self._loop, self._stop
        if loop is not None and stop is not None:
            try:
                loop.call_soon_threadsafe(stop.set)
            except RuntimeError:
                pass
        if self._thread is not None:
            self._thread.join(wait)
        self._thread = None

    def set_leds(self, command: bytes) -> None:
        loop = self._loop
        if loop is None or self._leds_event is None:
            return

        def put():
            self._leds_wanted = command
            self._leds_event.set()
        try:
            loop.call_soon_threadsafe(put)
        except RuntimeError:
            pass

    # ------------------------------------------------------------------ asyncio thread
    def _run(self, address: str) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._stop = asyncio.Event()
        self._leds_event = asyncio.Event()
        self._ready.set()
        try:
            loop.run_until_complete(self._main(address))
        except Exception as exc:  # never fatal for the app
            traceback.print_exc()
            self.state.emit("error", f"Board connection failed: {exc}")
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()
            self._loop = None
            self.running = False
            self.state.emit("off", "Not connected")

    async def _main(self, address: str) -> None:
        from bleak import BleakClient, BleakScanner

        tries = 0
        while not self._stop.is_set():
            self.state.emit("searching", "Looking for the board… (switch it on; it must not be connected "
                                         "to a phone or another program)")
            try:
                if address:
                    dev = await BleakScanner.find_device_by_address(address, timeout=SCAN_TIMEOUT)
                    if dev is None:  # the saved board may have a new address; take any Pegasus
                        dev = await BleakScanner.find_device_by_filter(
                            lambda d, ad: eboard.looks_like_pegasus(ad.local_name or d.name), timeout=SCAN_TIMEOUT)
                else:
                    dev = await BleakScanner.find_device_by_filter(
                        lambda d, ad: eboard.looks_like_pegasus(ad.local_name or d.name), timeout=SCAN_TIMEOUT)
            except Exception as exc:
                msg = str(exc) or type(exc).__name__
                if "radio" in msg.lower() or "turned off" in msg.lower() or "not available" in msg.lower():
                    msg = "Bluetooth is off. Switch it on in Windows Settings → Bluetooth & devices."
                self.state.emit("error", msg)
                if await self._sleep(RETRY_DELAY):
                    return
                continue
            if self._stop.is_set():
                return
            if dev is None:
                tries += 1
                if tries >= 2:
                    self.state.emit("searching", "Board not found yet. Is it switched on and not connected to "
                                                 "a phone? Still looking…")
                if await self._sleep(1.0):
                    return
                continue
            tries = 0
            self.state.emit("connecting", f"Connecting to {dev.name or dev.address}…")
            try:
                await self._session(BleakClient, dev)
            except Exception as exc:
                traceback.print_exc()
                self.state.emit("error", f"Lost the board: {exc or type(exc).__name__}. Trying again…")
            if await self._sleep(RETRY_DELAY):
                return

    async def _sleep(self, seconds: float) -> bool:
        """Wait, or return True at once when stop() was called."""
        try:
            await asyncio.wait_for(self._stop.wait(), seconds)
            return True
        except TimeoutError:
            return False

    async def _session(self, BleakClient, dev) -> None:
        lost = asyncio.Event()
        parser = eboard.Parser()

        def on_data(_char, data: bytearray) -> None:
            for msg in parser.feed(bytes(data)):
                self._message(msg)

        async with BleakClient(dev, disconnected_callback=lambda _c: lost.set()) as client:
            rx = client.services.get_characteristic(eboard.RX)
            if rx is None or client.services.get_characteristic(eboard.TX) is None:
                raise RuntimeError("this device isn't a Pegasus (no board service)")
            response = "write" in rx.properties

            async def send(data: bytes) -> None:
                await client.write_gatt_char(rx, data, response=response)

            await client.start_notify(eboard.TX, on_data)
            await send(eboard.DEVELOPER_KEY)
            await asyncio.sleep(0.3)
            await send(eboard.LEDS_OFF)
            await send(eboard.FIELD_UPDATES)
            await send(eboard.BATTERY)
            # Tested 2026-12-12: the first board dump after connecting may go unanswered; ask until it comes.
            self._dumped = asyncio.Event()
            for _ in range(5):
                await send(eboard.BOARD_DUMP)
                try:
                    await asyncio.wait_for(self._dumped.wait(), 1.5)
                    break
                except TimeoutError:
                    continue
            else:
                raise RuntimeError("the board doesn't send its position")
            self.found.emit(dev.address, dev.name or "DGT Pegasus")
            self.state.emit("connected", f"Connected to {dev.name or 'the board'}")
            last_battery = time.monotonic()
            while not self._stop.is_set() and not lost.is_set():
                waiters = [asyncio.ensure_future(e.wait()) for e in (self._stop, lost, self._leds_event)]
                _done, pending = await asyncio.wait(waiters, timeout=5.0, return_when=asyncio.FIRST_COMPLETED)
                for w in pending:
                    w.cancel()
                if self._leds_event.is_set():
                    self._leds_event.clear()
                    command, self._leds_wanted = self._leds_wanted, None
                    if command is not None and not lost.is_set():
                        await send(command)
                if time.monotonic() - last_battery > BATTERY_EVERY and not lost.is_set():
                    last_battery = time.monotonic()
                    await send(eboard.BATTERY)
            if not lost.is_set():
                try:
                    await send(eboard.LEDS_OFF)
                except Exception:
                    pass
        if lost.is_set() and not self._stop.is_set():
            self.state.emit("searching", "The board disconnected. Looking for it again…")

    def _message(self, msg: eboard.Message) -> None:
        if msg.type == eboard.MSG_BOARD:
            occ = eboard.occupancy_from_dump(msg.data)
            if occ is None:
                self.state.emit("error", "The board didn't accept the connection (it sent no position). "
                                         "Switch it off and on, then connect again.")
            else:
                if self._dumped is not None:
                    self._dumped.set()
                self.occupancy.emit(occ)
        elif msg.type == eboard.MSG_FIELD and len(msg.data) >= 2:
            if msg.data[0] < 64:
                self.field.emit(eboard.field_to_square(msg.data[0]), msg.data[1] == 1)
        elif msg.type == eboard.MSG_BATTERY:
            b = eboard.battery_percent(msg.data)
            if b:
                self.battery.emit(*b)


class EBoardController(QObject):
    """Connects the physical board to the BoardWidgets that follow it (puzzles, play, drill)."""
    status = Signal(str)  # one line for the status bar and Settings

    def __init__(self, parent=None):
        super().__init__(parent)
        self.link = PegasusLink(self)
        self.tracker = eboard.Tracker()
        self.boards: weakref.WeakSet = weakref.WeakSet()
        self.target = None
        self.conn_state, self.conn_text = "off", "Not connected"
        self.battery: tuple[int, bool] | None = None
        self._leds_sent: frozenset | None = None
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.timeout.connect(self._settled)
        self._pick = QTimer(self)
        self._pick.setSingleShot(True)
        self._pick.timeout.connect(self._choose_target)
        self.link.state.connect(self._state)
        self.link.occupancy.connect(self._occupancy)
        self.link.field.connect(self._field)
        self.link.battery.connect(self._battery)
        self.link.found.connect(self._found)

    # ------------------------------------------------------------------ connection
    @property
    def connected(self) -> bool:
        return self.conn_state == "connected"

    def connect_board(self) -> None:
        db.put("eboard_auto", "1")
        self.link.start(db.get("eboard_address"))

    def disconnect_board(self) -> None:
        db.put("eboard_auto", "0")
        self.link.stop()

    def forget_board(self) -> None:
        self.disconnect_board()
        db.put("eboard_address", "")

    def autostart(self) -> None:
        if db.get("eboard_auto") == "1" and available():
            self.link.start(db.get("eboard_address"))

    def shutdown(self) -> None:
        self.link.stop(wait=3.0)

    def _state(self, state: str, text: str) -> None:
        self.conn_state, self.conn_text = state, text
        if state != "connected":
            self.tracker.occupied = None
            self._leds_sent = None
            self.battery = None
        self._emit_status()

    def _found(self, address: str, _name: str) -> None:
        if db.get("eboard_address") != address:
            db.put("eboard_address", address)

    def _battery(self, pct: int, charging: bool) -> None:
        self.battery = (pct, charging)
        self._emit_status()

    # ------------------------------------------------------------------ boards on screen
    def register(self, widget) -> None:
        self.boards.add(widget)
        self.board_changed(widget)

    def board_changed(self, widget) -> None:
        """A following board was shown, hidden, or changed position; look again which one is in front."""
        try:
            self._pick.start(0)
        except RuntimeError:  # the app is closing and Qt already deleted the timer
            pass

    def _choose_target(self) -> None:
        # A Python wrapper can outlive its widget (a closed game window, an earlier main window): skip and forget those
        for b in [b for b in self.boards if not shiboken6.isValid(b)]:
            self.boards.discard(b)
        shown = [b for b in self.boards if b.follow_eboard and b.isVisible()]
        shown.sort(key=lambda b: not b.interactive)  # prefer the one waiting for a move
        target = shown[0] if shown else None
        self.target = target
        if target is not None:
            if target.board.fen() != self.tracker.board.fen():
                self.tracker.set_position(target.board)
                self._settle.stop()
            elif target.interactive and self.tracker.detect():
                self._settle.start(SETTLE_MS)  # became your turn with a move already on the board
        self._update_leds()
        self._emit_status()

    # ------------------------------------------------------------------ board events
    def _occupancy(self, occ: set) -> None:
        self.tracker.set_occupancy(occ)
        self._update_leds()
        self._emit_status()

    def _field(self, square: int, placed: bool) -> None:
        self.tracker.field_changed(square, placed)
        self._settle.start(SETTLE_MS)
        self._update_leds()
        self._emit_status()

    def _settled(self) -> None:
        t = self.target
        if t is None or not t.interactive or not t.isVisible():
            return
        if t.board.fen() != self.tracker.board.fen():
            self.tracker.set_position(t.board)
            return
        moves = self.tracker.detect()
        if len(moves) != 1:
            return
        t.play_move(moves[0])

    # ------------------------------------------------------------------ LEDs and status
    def _update_leds(self) -> None:
        if not self.connected or self.tracker.occupied is None:
            return
        t = self.target
        lit = self.tracker.leds(t.lastmove if t is not None else None) if t is not None else set()
        key = frozenset(lit)
        if key != self._leds_sent:
            self._leds_sent = key
            self.link.set_leds(eboard.leds_command(lit))

    def sync_text(self) -> str:
        if not self.connected:
            return ""
        if self.tracker.occupied is None:
            return "reading the board…"
        if self.target is None:
            return "open Puzzles, Play, Endgames or Drill to use it"
        diff = self.tracker.differences()
        if not diff:
            return "your move" if self.target.interactive else "board matches the screen"
        if len(diff) > 12:
            return f"set up the position shown on screen ({len(diff)} squares differ)"
        if self.tracker.detect():
            return "move seen…"
        lm = self.target.lastmove
        if lm is not None and diff & {lm.from_square, lm.to_square}:
            return f"copy the lit move onto the board ({chess.square_name(lm.from_square)}–" \
                   f"{chess.square_name(lm.to_square)})"
        names = ", ".join(chess.square_name(s) for s in sorted(diff))
        if not self.tracker.armed:
            return f"finish setting up the position ({names} still differ); moves count once it matches"
        return f"board differs from the screen on {names}"

    def status_line(self) -> str:
        if self.conn_state == "off":
            return ""
        text = "Pegasus: "
        if self.connected:
            text += self.sync_text()
            if self.battery is not None:
                pct, charging = self.battery
                text += f" · battery {pct}%" + (" (charging)" if charging else "")
        else:
            text += self.conn_text
        return text

    def _emit_status(self) -> None:
        self.status.emit(self.status_line())


_controller: EBoardController | None = None


def controller() -> EBoardController:
    global _controller
    if _controller is None:
        _controller = EBoardController()
    return _controller
