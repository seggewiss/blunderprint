"""Reading PGN (pasted, files, chess.com and Lichess) into the games table."""
from __future__ import annotations

import datetime as dt
import hashlib
import http.client
import io
import json
import re
import socket
import sqlite3
import ssl
import urllib.parse
import urllib.request

import chess
import chess.pgn

from . import __version__

USER_AGENT = f"Blunderprint/{__version__} (desktop training app; +https://github.com/seggewiss/blunderprint)"


# ------------------------------------------------------------------ parsing

def read_games(text: str) -> list[chess.pgn.Game]:
    """Every game with at least one legal move from a PGN string."""
    games = []
    stream = io.StringIO(text.lstrip("﻿"))
    while True:
        try:
            g = chess.pgn.read_game(stream)
        except Exception:  # pragma: no cover - python-chess is lenient already
            break
        if g is None:
            break
        if g.next() is None:
            continue
        games.append(g)
    return games


def base_and_inc(tc: str | None) -> tuple[int | None, int]:
    """'600' -> (600, 0); '900+10' -> (900, 10); '40/5400:1800+30' -> (5400, 30)."""
    if not tc or tc in ("-", "?"):
        return None, 0
    first = tc.split(":")[0]
    if "/" in first:
        moves, _, first = first.partition("/")
        if moves == "1":  # chess.com daily: "1/86400"
            return None, 0
    base, _, inc = first.partition("+")
    try:
        return int(float(base)), int(float(inc)) if inc else 0
    except ValueError:
        return None, 0


def time_class_for(tc: str | None) -> str:
    if tc and tc.startswith("1/"):
        return "daily"
    base, inc = base_and_inc(tc)
    if base is None:
        return "classical"  # over-the-board games typed in by hand
    est = base + 40 * inc
    if est < 180:
        return "bullet"
    if est < 600:
        return "blitz"
    if est < 3600:
        return "rapid"
    return "classical"


def _date(h: chess.pgn.Headers) -> str:
    raw = h.get("UTCDate") or h.get("Date") or ""
    m = re.match(r"(\d{4})[.\-/](\d{2})[.\-/](\d{2})", raw)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return dt.date.today().isoformat()


def _opening(h: chess.pgn.Headers, sans: list[str]) -> str:
    if h.get("Opening") and h.get("Opening") != "?":
        return h["Opening"]
    url = h.get("ECOUrl", "")
    if "/openings/" in url:
        slug = url.rsplit("/openings/", 1)[1]
        slug = re.sub(r"(?:\.{3}|-)\d+\..*$", "", slug)  # drop the move suffix ("-4.Bc4", "...3.Bd3-g6")
        name = slug.replace("-", " ").strip()
        if name:
            return name
    first = []
    for i, san in enumerate(sans[:4]):
        first.append(f"{i // 2 + 1}.{san}" if i % 2 == 0 else san)
    return " ".join(first)


def _int(v: str | None) -> int | None:
    try:
        return int(v) if v not in (None, "", "?") else None
    except ValueError:
        return None


def record(game: chess.pgn.Game, names: list[str], source: str, url: str | None = None,
           time_class: str | None = None, forced_color: str | None = None) -> dict:
    h = game.headers
    white, black = h.get("White", "?"), h.get("Black", "?")
    lowered = {n.lower() for n in names}
    color = forced_color
    if color is None:
        if white.lower() in lowered:
            color = "white"
        elif black.lower() in lowered:
            color = "black"
    board = game.board()
    sans = []
    for move in game.mainline_moves():
        sans.append(board.san(move))
        board.push(move)
    result = h.get("Result", "*")
    user_result = None
    if color and result in ("1-0", "0-1", "1/2-1/2"):
        if result == "1/2-1/2":
            user_result = "draw"
        elif (result == "1-0") == (color == "white"):
            user_result = "win"
        else:
            user_result = "loss"
    url = url or (h.get("Link") or (h.get("Site") if str(h.get("Site", "")).startswith("http") else None))
    if url:
        url = url.split("?")[0].rstrip("/")
    date = _date(h)
    key = url or hashlib.sha1(f"{date}|{white}|{black}|{' '.join(sans)}".encode()).hexdigest()
    welo, belo = _int(h.get("WhiteElo")), _int(h.get("BlackElo"))
    tc = h.get("TimeControl")
    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
    from .scope import clock_label, origin_of  # late import: scope reads this module's base_and_inc
    return {
        "hash": key,
        "source": source,
        "origin": origin_of(source, url, h.get("Site")),
        "clock": clock_label(tc),
        "url": url,
        "date": date,
        "end_time": h.get("EndTime") or h.get("UTCTime") or "",
        "white": white,
        "black": black,
        "user_color": color,
        "result": result,
        "user_result": user_result,
        "user_elo": (welo if color == "white" else belo) if color else None,
        "opp_elo": (belo if color == "white" else welo) if color else None,
        "opponent": (black if color == "white" else white) if color else None,
        "time_control": tc,
        "time_class": time_class or time_class_for(tc),
        "eco": h.get("ECO"),
        "opening": _opening(h, sans),
        "termination": h.get("Termination"),
        "plies": len(sans),
        "pgn": game.accept(exporter),
        "imported_at": dt.datetime.now().isoformat(timespec="seconds"),
    }


COLUMNS = [
    "hash", "source", "url", "date", "end_time", "white", "black", "user_color", "result",
    "user_result", "user_elo", "opp_elo", "opponent", "time_control", "time_class", "eco",
    "opening", "termination", "plies", "pgn", "imported_at", "origin", "clock",
]


def store(con: sqlite3.Connection, rec: dict) -> int | None:
    """Insert a game; returns its new id, or None if it was already there."""
    cur = con.execute(
        f"INSERT OR IGNORE INTO games({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
        [rec[c] for c in COLUMNS],
    )
    return cur.lastrowid if cur.rowcount else None


def import_text(con: sqlite3.Connection, text: str, names: list[str], source: str = "pgn",
                forced_color: str | None = None) -> tuple[list[int], int, int]:
    """Returns (new game ids, duplicates, games without a matching player name)."""
    new, dupes, unmatched = [], 0, 0
    for g in read_games(text):
        rec = record(g, names, source, forced_color=forced_color)
        if rec["user_color"] is None:
            unmatched += 1
        gid = store(con, rec)
        if gid:
            new.append(gid)
        else:
            dupes += 1
    con.commit()
    return new, dupes, unmatched


def update_color(con: sqlite3.Connection, game_id: int, color: str | None) -> None:
    """Set which side the user played, and recompute the derived columns."""
    row = con.execute("SELECT pgn, source, url, time_class FROM games WHERE id=?", (game_id,)).fetchone()
    g = read_games(row["pgn"])[0]
    rec = record(g, [], row["source"], url=row["url"], time_class=row["time_class"], forced_color=color)
    con.execute(
        "UPDATE games SET user_color=?, user_result=?, user_elo=?, opp_elo=?, opponent=? WHERE id=?",
        (rec["user_color"], rec["user_result"], rec["user_elo"], rec["opp_elo"], rec["opponent"], game_id),
    )
    con.commit()
    from . import analysis  # late import: analysis imports this module

    analysis.resummarize(con, game_id)


# ------------------------------------------------------------------ online sync

class _IPv4FirstHTTPS(http.client.HTTPSConnection):
    """Try IPv4 addresses first, a few seconds each. Browsers race IPv4/IPv6; Python tries them in
    order, so a network with broken IPv6 makes every request hang for ~100 s without this."""

    def connect(self):
        infos = socket.getaddrinfo(self.host, self.port, 0, socket.SOCK_STREAM)
        infos.sort(key=lambda i: 0 if i[0] == socket.AF_INET else 1)
        last: OSError | None = None
        for family, kind, proto, _name, addr in infos:
            sock = socket.socket(family, kind, proto)
            sock.settimeout(5)
            try:
                sock.connect(addr)
            except OSError as exc:
                last = exc
                sock.close()
                continue
            sock.settimeout(self.timeout)
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
            return
        raise last or OSError(f"could not connect to {self.host}")


class _Handler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_IPv4FirstHTTPS, req, context=self._context)


_opener = urllib.request.build_opener(_Handler(context=ssl.create_default_context()))


def urlopen(req: urllib.request.Request, timeout: float = 60):
    """Open a request, IPv4 first (see _IPv4FirstHTTPS); plain http too, for a backend on this PC."""
    return _opener.open(req, timeout=timeout)


def _get(url: str, accept: str = "application/json") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with _opener.open(req, timeout=60) as resp:
        return resp.read()


def fetch_chesscom(username: str, months: int, progress=None) -> list[dict]:
    """Game dicts from chess.com's public API for the last `months` monthly archives."""
    user = urllib.parse.quote(username.strip().lower())
    archives = json.loads(_get(f"https://api.chess.com/pub/player/{user}/games/archives"))["archives"]
    if months > 0:
        archives = archives[-months:]
    games = []
    for i, url in enumerate(archives):
        if progress:
            progress(f"chess.com: month {i + 1} of {len(archives)}")
        for g in json.loads(_get(url)).get("games", []):
            if g.get("rules") == "chess" and g.get("pgn"):
                games.append(g)
    return games


def import_chesscom(con: sqlite3.Connection, username: str, months: int, names: list[str], progress=None):
    new, dupes = [], 0
    for g in fetch_chesscom(username, months, progress):
        parsed = read_games(g["pgn"])
        if not parsed:
            continue
        rec = record(parsed[0], names + [username], "chess.com", url=g.get("url"), time_class=g.get("time_class"))
        gid = store(con, rec)
        if gid:
            new.append(gid)
        else:
            dupes += 1
    con.commit()
    return new, dupes


def import_lichess(con: sqlite3.Connection, username: str, max_games: int, names: list[str], progress=None):
    if progress:
        progress("Lichess: downloading games")
    user = urllib.parse.quote(username.strip())
    text = _get(
        f"https://lichess.org/api/games/user/{user}?max={max_games}&clocks=true&opening=true&perfType="
        "ultraBullet,bullet,blitz,rapid,classical,correspondence",
        accept="application/x-chess-pgn",
    ).decode("utf-8", "replace")
    new, dupes = [], 0
    for g in read_games(text):
        if g.headers.get("Variant", "Standard") != "Standard":
            continue
        rec = record(g, names + [username], "lichess")
        gid = store(con, rec)
        if gid:
            new.append(gid)
        else:
            dupes += 1
    con.commit()
    return new, dupes
