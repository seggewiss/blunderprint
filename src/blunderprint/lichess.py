"""Lichess: connect the player's account, fetch puzzles, send results, play games.

Connecting uses OAuth with PKCE: the player approves the app on lichess.org in their browser and the app never
sees their password. It asks for puzzle:read and puzzle:write (puzzles), board:play (play your own games with
the moves you make in the app) and challenge:write (challenge a friend or the Lichess computer). The token is
stored encrypted with Windows DPAPI (see secret.py). Without a connection, puzzles still work, but results stay
in this app; games need the connection.

Lichess asks API clients to make one request at a time and to wait a minute after HTTP 429; _request does both.
Streams (events, a game, a seek) stay open while they last, so they run beside it (see Stream).
"""
from __future__ import annotations

import _socket
import base64
import datetime as dt
import hashlib
import http.client
import http.server
import json
import os
import re
import secrets
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import chess

from . import db, pgnio

BASE = os.environ.get("BLUNDERPRINT_LICHESS", "https://lichess.org").rstrip("/")  # a test server in self-tests
CLIENT_ID = "blunderprint-desktop"
PUZZLE_SCOPES = ("puzzle:read", "puzzle:write")
PLAY_SCOPE = "board:play"
SCOPES = PUZZLE_SCOPES + (PLAY_SCOPE, "challenge:write")
DIFFICULTIES = ["easiest", "easier", "normal", "harder", "hardest"]

# (group, key, name) as on lichess.org/training/themes (December 2026)
THEMES: list[tuple[str, str, str]] = [
    ("Recommended", "mix", "Healthy mix"),
    ("Phases", "opening", "Opening"),
    ("Phases", "middlegame", "Middlegame"),
    ("Phases", "endgame", "Endgame"),
    ("Phases", "rookEndgame", "Rook endgame"),
    ("Phases", "bishopEndgame", "Bishop endgame"),
    ("Phases", "pawnEndgame", "Pawn endgame"),
    ("Phases", "knightEndgame", "Knight endgame"),
    ("Phases", "queenEndgame", "Queen endgame"),
    ("Phases", "queenRookEndgame", "Queen and Rook"),
    ("Motifs", "advancedPawn", "Advanced pawn"),
    ("Motifs", "attackingF2F7", "Attacking f2 or f7"),
    ("Motifs", "capturingDefender", "Capture the defender"),
    ("Motifs", "discoveredAttack", "Discovered attack"),
    ("Motifs", "doubleCheck", "Double check"),
    ("Motifs", "exposedKing", "Exposed king"),
    ("Motifs", "fork", "Fork"),
    ("Motifs", "hangingPiece", "Hanging piece"),
    ("Motifs", "kingsideAttack", "Kingside attack"),
    ("Motifs", "pin", "Pin"),
    ("Motifs", "queensideAttack", "Queenside attack"),
    ("Motifs", "sacrifice", "Sacrifice"),
    ("Motifs", "skewer", "Skewer"),
    ("Motifs", "trappedPiece", "Trapped piece"),
    ("Advanced", "attraction", "Attraction"),
    ("Advanced", "clearance", "Clearance"),
    ("Advanced", "collinearMove", "Collinear move"),
    ("Advanced", "discoveredCheck", "Discovered check"),
    ("Advanced", "defensiveMove", "Defensive move"),
    ("Advanced", "deflection", "Deflection"),
    ("Advanced", "interference", "Interference"),
    ("Advanced", "intermezzo", "Intermezzo"),
    ("Advanced", "quietMove", "Quiet move"),
    ("Advanced", "xRayAttack", "X-Ray attack"),
    ("Advanced", "zugzwang", "Zugzwang"),
    ("Mates", "mate", "Checkmate"),
    ("Mates", "mateIn1", "Mate in 1"),
    ("Mates", "mateIn2", "Mate in 2"),
    ("Mates", "mateIn3", "Mate in 3"),
    ("Mates", "mateIn4", "Mate in 4"),
    ("Mates", "mateIn5", "Mate in 5 or more"),
    ("Mate patterns", "anastasiaMate", "Anastasia's mate"),
    ("Mate patterns", "arabianMate", "Arabian mate"),
    ("Mate patterns", "backRankMate", "Back rank mate"),
    ("Mate patterns", "balestraMate", "Balestra mate"),
    ("Mate patterns", "blindSwineMate", "Blind Swine mate"),
    ("Mate patterns", "bodenMate", "Boden's mate"),
    ("Mate patterns", "cornerMate", "Corner mate"),
    ("Mate patterns", "doubleBishopMate", "Double bishop mate"),
    ("Mate patterns", "dovetailMate", "Dovetail mate"),
    ("Mate patterns", "epauletteMate", "Epaulette mate"),
    ("Mate patterns", "hookMate", "Hook mate"),
    ("Mate patterns", "killBoxMate", "Kill box mate"),
    ("Mate patterns", "pillsburysMate", "Pillsbury's mate"),
    ("Mate patterns", "morphysMate", "Morphy's mate"),
    ("Mate patterns", "operaMate", "Opera mate"),
    ("Mate patterns", "swallowstailMate", "Swallow's tail mate"),
    ("Mate patterns", "triangleMate", "Triangle mate"),
    ("Mate patterns", "vukovicMate", "Vuković mate"),
    ("Mate patterns", "smotheredMate", "Smothered mate"),
    ("Special moves", "castling", "Castling"),
    ("Special moves", "enPassant", "En passant"),
    ("Special moves", "promotion", "Promotion"),
    ("Special moves", "underPromotion", "Underpromotion"),
    ("Goals", "equality", "Equality"),
    ("Goals", "advantage", "Advantage"),
    ("Goals", "crushing", "Crushing"),
    ("Lengths", "oneMove", "One-move puzzle"),
    ("Lengths", "short", "Short puzzle"),
    ("Lengths", "long", "Long puzzle"),
    ("Lengths", "veryLong", "Very long puzzle"),
    ("Origin", "master", "Master games"),
    ("Origin", "masterVsMaster", "Master vs Master games"),
    ("Origin", "superGM", "Super GM games"),
]
NAMES = {key: name for _g, key, name in THEMES}

# Other ways people (and the coach) name a theme
_SYNONYMS = {
    "back-rank mate": "backRankMate", "back rank": "backRankMate", "mate in one": "mateIn1",
    "mate in two": "mateIn2", "mate in three": "mateIn3", "double attack": "fork", "discovery": "discoveredAttack",
    "x-ray": "xRayAttack", "removing the defender": "capturingDefender", "remove the defender": "capturingDefender",
    "removal of the defender": "capturingDefender", "zwischenzug": "intermezzo", "decoy": "attraction",
    "hanging pieces": "hangingPiece", "free piece": "hangingPiece", "f2 or f7": "attackingF2F7",
    "smothered": "smotheredMate", "underpromotion": "underPromotion",
}


def theme_name(key: str) -> str:
    return NAMES.get(key, key)


_IN_WORD = re.compile(r"(?<=\w)['’](?=\w)")  # don't, Anastasia's: an apostrophe, not a quote


def _plain(text: str) -> str:
    return _IN_WORD.sub("ʼ", text)


def themes_in(text: str) -> list[str]:
    """Lichess theme keys named in free text, in order. Quoted names win: "themes 'Fork', 'Pin'" -> fork, pin."""
    text = _plain(text or "")
    quoted = re.findall(r"['‘’\"“”]([^'‘’\"“”]{2,40})['‘’\"“”]", text)
    for part in (quoted, [text]):
        found = _match(" | ".join(part))
        if found:
            return found
    return []


def _match(text: str) -> list[str]:
    low = text.lower()
    names = [(_plain(name.lower()), key) for key, name in NAMES.items()] + [(k.lower(), k) for k in NAMES]
    names += list(_SYNONYMS.items())
    hits: list[tuple[int, str]] = []
    taken = [False] * len(low)
    for name, key in sorted(names, key=lambda nk: -len(nk[0])):  # longest first: "Mate in 2" before "mate"
        for m in re.finditer(r"(?<![\w-])" + re.escape(name) + r"(?:s|es)?(?![\w-])", low):
            if any(taken[m.start():m.end()]):
                continue
            for i in range(m.start(), m.end()):
                taken[i] = True
            hits.append((m.start(), key))
    out: list[str] = []
    for _pos, key in sorted(hits):
        if key not in out:
            out.append(key)
    return out


# ---------------------------------------------------------------------------------------------- HTTP

class LichessError(Exception):
    pass


class NotConnected(LichessError):
    pass


class RateLimited(LichessError):
    pass


class Refused(LichessError):
    """Lichess rejected the request itself (HTTP 4xx): sending it again won't help."""


class MissingScope(LichessError):
    """The connection was approved without the permission this needs (e.g. puzzles only): connect again."""


class Closed(LichessError):
    """A stream was closed by the app."""


_lock = threading.Lock()  # one request at a time, as Lichess asks
_blocked_until = 0.0


def _error(code: int, raw: bytes) -> LichessError:
    """The exception for an HTTP error answer."""
    global _blocked_until
    detail = ""
    try:
        body = json.loads(raw or b"{}")
        detail = body.get("error", "") if isinstance(body, dict) else ""
        if isinstance(detail, dict):  # form errors: {"error": {"time": ["..."]}}
            detail = "; ".join(f"{k}: {' '.join(v) if isinstance(v, list) else v}" for k, v in detail.items())
    except (ValueError, AttributeError):
        pass
    if code == 429:
        _blocked_until = time.time() + 60
        return RateLimited("Lichess asked the app to slow down. Try again in a minute.")
    if code == 401:
        return NotConnected("Lichess didn't accept the app's connection any more. Connect again in Settings.")
    if code == 403 and "scope" in str(detail).lower():
        return MissingScope("Your Lichess connection doesn't allow this yet. Press Connect again in Settings and "
                            "approve it on Lichess.")
    kind = Refused if 400 <= code < 500 else LichessError
    return kind(f"Lichess answered {code}" + (f": {detail}" if detail else "."))


def _request(method: str, path: str, token: str | None = None, data=None, form: dict | None = None,
             timeout: float = 30, accept: str = "application/json"):
    """One request. JSON answers come back parsed, others (accept=PGN) as text."""
    url = path if path.startswith("http") else BASE + path
    headers = {"User-Agent": pgnio.USER_AGENT, "Accept": accept}
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif form is not None:
        body = urllib.parse.urlencode(form).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with _lock:
        wait = _blocked_until - time.time()
        if wait > 0:
            raise RateLimited(f"Lichess asked the app to slow down. Try again in {int(wait) + 1} seconds.")
        try:
            with pgnio._opener.open(req, timeout=timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            try:
                raw_err = exc.read()
            except OSError:
                raw_err = b""
            raise _error(exc.code, raw_err) from None
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise LichessError(f"Couldn't reach Lichess ({reason}). Check your internet connection.") from None
    if accept != "application/json":
        return raw.decode("utf-8", "replace")
    return json.loads(raw) if raw.strip() else {}


class Stream:
    """A long-lived ndjson answer: the event stream, a game, a seek or a challenge waiting to be accepted.

    Lichess keeps it open (sending an empty line every few seconds) until the thing ends. Iterating yields each
    JSON object, and None for a keep-alive line. close() works from any thread and ends it at once: closing the
    connection is what cancels a seek or a challenge on Lichess. Use open() and the iteration from one worker thread.
    """

    def __init__(self, method: str, path: str, tok: str | None = None, form: dict | None = None,
                 read_timeout: float = 75):
        self.method, self.path, self.tok, self.form, self.read_timeout = method, path, tok, form, read_timeout
        self._conn: http.client.HTTPConnection | None = None
        self._sock = None
        self._resp: http.client.HTTPResponse | None = None
        self._closed = False
        self._guard = threading.Lock()

    @property
    def closed(self) -> bool:
        return self._closed

    def open(self) -> None:
        wait = _blocked_until - time.time()
        if wait > 0:
            raise RateLimited(f"Lichess asked the app to slow down. Try again in {int(wait) + 1} seconds.")
        u = urllib.parse.urlsplit(BASE + self.path)
        if u.scheme == "https":
            conn = pgnio._IPv4FirstHTTPS(u.hostname, u.port or 443, timeout=self.read_timeout,
                                         context=ssl.create_default_context())
        else:
            conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=self.read_timeout)
        headers = {"User-Agent": pgnio.USER_AGENT, "Accept": "application/x-ndjson"}
        if self.tok:
            headers["Authorization"] = f"Bearer {self.tok}"
        body = None
        if self.form is not None:
            body = urllib.parse.urlencode(self.form).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        with self._guard:
            if self._closed:
                raise Closed("Closed.")
            self._conn = conn
        try:
            conn.connect()
            with self._guard:
                self._sock = conn.sock
                closed = self._closed
            if closed:
                raise Closed("Closed.")
            conn.request(self.method, u.path + (f"?{u.query}" if u.query else ""), body=body, headers=headers)
            resp = conn.getresponse()
        except (OSError, http.client.HTTPException) as exc:
            self._finish()
            if self._closed:
                raise Closed("Closed.") from None
            reason = getattr(exc, "reason", None) or exc
            raise LichessError(f"Couldn't reach Lichess ({reason}). Check your internet connection.") from None
        if resp.status >= 400:
            try:
                raw = resp.read()
            except (OSError, http.client.HTTPException):
                raw = b""
            self._finish()
            raise _error(resp.status, raw)
        self._resp = resp

    def __iter__(self):
        try:
            while True:
                line = self._resp.readline() if self._resp is not None else b""
                if not line:
                    return  # Lichess ended it
                line = line.strip()
                yield json.loads(line) if line else None
        except (OSError, ValueError, http.client.HTTPException, AttributeError):
            if self._closed:
                return
            raise LichessError("The connection to Lichess broke off.") from None
        finally:
            self._finish()

    def close(self) -> None:
        """End the stream now, from any thread. (A plain shutdown doesn't wake a blocked read on Windows.)"""
        with self._guard:
            self._closed = True
            sock = self._sock
        if sock is not None:
            try:
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                _socket.socket.close(sock)  # the OS-level close, even while the reader holds the socket
            except OSError:
                pass

    def _finish(self) -> None:
        try:
            if self._conn is not None:
                self._conn.close()
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------- token

def token(con=None) -> str:
    stored = db.get("lichess_token", con)
    if not stored:
        return ""
    from . import secret
    try:
        return secret.unprotect(stored)
    except OSError:
        return ""  # encrypted by another Windows account or PC


def connected(con=None) -> bool:
    return bool(db.get("lichess_token", con))


def account_name(con=None) -> str:
    return db.get("lichess_account", con)


def scopes(con=None) -> set[str]:
    """What the stored connection was approved for. Connections made before 1.4 asked for puzzles only."""
    if not connected(con):
        return set()
    stored = db.get("lichess_scopes", con).split()
    return set(stored) if stored else set(PUZZLE_SCOPES)


def can_play(con=None) -> bool:
    return PLAY_SCOPE in scopes(con)


def lost_play_scope(con=None) -> None:
    """Lichess said the token can't play games: keep it for puzzles, ask to connect again for games."""
    db.put("lichess_scopes", " ".join(sorted(scopes(con) - {PLAY_SCOPE, "challenge:write"})) or " ".join(PUZZLE_SCOPES),
           con)


def save_token(con, tok: str, username: str, expires_in: int | None) -> None:
    from . import secret
    db.put("lichess_token", secret.protect(tok), con)
    db.put("lichess_account", username, con)
    db.put("lichess_scopes", " ".join(SCOPES), con)
    if expires_in:
        db.put("lichess_token_expires", (dt.date.today() + dt.timedelta(seconds=int(expires_in))).isoformat(), con)
    if not db.get("lichess_user", con).strip():
        db.put("lichess_user", username, con)


def forget(con=None) -> None:
    for key in ("lichess_token", "lichess_account", "lichess_token_expires", "lichess_scopes", "lichess_perfs"):
        db.put(key, "", con)


def disconnect(con=None) -> None:
    """Revoke the token on Lichess (best effort) and forget it here."""
    tok = token(con)
    if tok:
        try:
            _request("DELETE", "/api/token", tok, timeout=15)
        except LichessError:
            pass
    forget(con)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class Login:
    """One connection attempt: a small local web server waits for Lichess to send the browser back with a code.

    Use from a worker thread: url -> open it in the browser -> wait() -> finish() returns (token, username, expires).
    """

    def __init__(self):
        self.verifier = _b64(secrets.token_bytes(48))
        challenge = _b64(hashlib.sha256(self.verifier.encode("ascii")).digest())
        self.state = secrets.token_urlsafe(18)
        self.code: str | None = None
        self.error: str | None = None
        self._done = threading.Event()
        login = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if "code" not in q and "error" not in q:
                    self.send_response(404)
                    self.end_headers()
                    return
                if q.get("state", [""])[0] != login.state:
                    login.error = "The answer from Lichess didn't match this sign-in. Try again."
                elif "error" in q:
                    login.error = ("You didn't allow the connection on Lichess." if q["error"][0] == "access_denied"
                                   else f"Lichess reported: {q['error'][0]}")
                else:
                    login.code = q["code"][0]
                ok = login.code is not None
                page = (f"<!doctype html><meta charset='utf-8'><title>Blunderprint</title>"
                        f"<body style='font-family:Segoe UI,sans-serif;background:#161512;color:#bababa;"
                        f"padding:48px'><h2>{'Blunderprint is connected to Lichess.' if ok else 'Not connected.'}"
                        f"</h2><p>{'You can close this tab and go back to the app.' if ok else login.error}</p>")
                data = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                login._done.set()

            def log_message(self, *_args):
                pass

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.server.timeout = 0.5
        self.redirect = f"http://127.0.0.1:{self.server.server_address[1]}/"
        self.url = f"{BASE}/oauth?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": CLIENT_ID, "redirect_uri": self.redirect,
            "code_challenge_method": "S256", "code_challenge": challenge, "scope": " ".join(SCOPES),
            "state": self.state,
        }, quote_via=urllib.parse.quote)

    def wait(self, timeout: float = 600, cancelled=lambda: False) -> bool:
        """Serve until Lichess sends the browser back, the time runs out or `cancelled()` says stop."""
        end = time.time() + timeout
        try:
            while not self._done.is_set() and time.time() < end and not cancelled():
                self.server.handle_request()
        finally:
            self.server.server_close()
        return self._done.is_set()

    def finish(self) -> tuple[str, str, int | None]:
        if self.error:
            raise LichessError(self.error)
        if not self.code:
            raise LichessError("No answer from Lichess. Press Connect to try again.")
        res = _request("POST", "/api/token", form={
            "grant_type": "authorization_code", "code": self.code, "code_verifier": self.verifier,
            "redirect_uri": self.redirect, "client_id": CLIENT_ID,
        })
        tok = res.get("access_token")
        if not tok:
            raise LichessError("Lichess didn't send a token.")
        acc = _request("GET", "/api/account", tok)
        return tok, acc.get("username") or acc.get("id") or "", res.get("expires_in")


# ---------------------------------------------------------------------------------------------- puzzles

def account(tok: str) -> dict:
    return _request("GET", "/api/account", tok)


def puzzle_rating(acc: dict) -> int | None:
    perf = (acc.get("perfs") or {}).get("puzzle") or {}
    return perf.get("rating")


def normalize(item: dict) -> dict:
    """An API puzzle as stored here: `fen` + `moves` (UCI). With setup=1 the first move is the opponent's move
    that leads into the puzzle, played on the board before the player moves (as on lichess.org).

    /api/puzzle/next sends the puzzle position (`fen`, after `lastMove`); the batch endpoints send only the game's
    moves up to and including the opponent's move that starts the puzzle."""
    p, g = item["puzzle"], item.get("game") or {}
    solution = list(p["solution"])
    fen, last = p.get("fen"), p.get("lastMove")
    start, setup = fen, 0
    if fen is None:
        board = _replay(g.get("pgn", ""))
        if board is None or not board.move_stack:
            raise LichessError(f"Puzzle {p.get('id')} came without a position.")
        last = board.pop().uci()
        start, setup = board.fen(), 1
        check = board.copy(stack=False)
        check.push_uci(last)
        if chess.Move.from_uci(solution[0]) not in check.legal_moves:
            raise LichessError(f"Puzzle {p.get('id')}: the solution doesn't fit the position.")
    elif last and g.get("pgn"):
        before = _before_last_move(g["pgn"], fen, last)
        if before is not None:
            start, setup = before, 1
    color = "white" if chess.Board(start).turn == (chess.BLACK if setup else chess.WHITE) else "black"
    ply = p.get("initialPly")
    url = f"https://lichess.org/training/{p['id']}"
    game_url = f"https://lichess.org/{g['id']}/{color}" + (f"#{ply}" if ply is not None else "") if g.get("id") else ""
    return {"id": p["id"], "fen": start, "moves": " ".join(([last] if setup else []) + solution), "setup": setup,
            "rating": p.get("rating"), "themes": " ".join(p.get("themes") or []), "url": url, "game_url": game_url}


def _replay(pgn: str) -> chess.Board | None:
    board = chess.Board()
    try:
        for san in pgn.split():
            board.push_san(san)
    except ValueError:
        return None
    return board


def _before_last_move(pgn: str, fen: str, last: str) -> str | None:
    """The position before `last`, from the game's moves; None when they don't lead to `fen`."""
    target = fen.split()[0]
    board = _replay(pgn)
    if board is None:
        return None
    move = chess.Move.from_uci(last)
    if board.board_fen() == target and board.move_stack and board.peek() == move:
        board.pop()
        return board.fen()
    if move in board.legal_moves:  # the moves stop just before the last one
        after = board.copy(stack=False)
        after.push(move)
        if after.board_fen() == target:
            return board.fen()
    return None


def fetch(angle: str, difficulty: str, nb: int, tok: str = "") -> tuple[list[dict], dict | None]:
    """New puzzles for one theme. Signed in, Lichess only sends puzzles the player hasn't seen."""
    q = urllib.parse.urlencode({"nb": max(1, min(50, nb)), "difficulty": difficulty})
    res = _request("GET", f"/api/puzzle/batch/{urllib.parse.quote(angle)}?{q}", tok or None)
    return [normalize(x) for x in res.get("puzzles", [])], res.get("glicko")


def submit(angle: str, results: list[tuple[str, bool]], tok: str) -> tuple[dict[str, int], dict | None]:
    """Send rated results ((puzzle id, solved first try), ...) for one theme. Returns ({id: rating change}, glicko)."""
    body = {"solutions": [{"id": pid, "win": bool(win), "rated": True} for pid, win in results]}
    res = _request("POST", f"/api/puzzle/batch/{urllib.parse.quote(angle)}?nb=0", tok, data=body)
    diffs = {r["id"]: r.get("ratingDiff", 0) for r in res.get("rounds", []) if "id" in r}
    return diffs, res.get("glicko")


# ---------------------------------------------------------------------------------------------- games (Board API)

SEEK_SPEEDS = ("rapid", "classical")  # what apps may seek; blitz only against a friend or the computer
AI_LEVELS = range(1, 9)
MAX_CHALLENGE_INCREMENT = 60          # seconds; seeks allow up to 180


def speed(minutes: float, increment: int) -> str:
    """Lichess's speed for a clock: the estimated game length is the initial time + 40 increments."""
    est = minutes * 60 + 40 * increment
    if est < 30:
        return "ultraBullet"
    if est < 180:
        return "bullet"
    if est < 480:
        return "blitz"
    if est < 1500:
        return "rapid"
    return "classical"


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def playable(g: dict) -> bool:
    """A game (from the event stream or /api/account/playing) that this app can play: standard chess, real time,
    and a speed Lichess lets apps play."""
    variant = g.get("variant")
    key = variant.get("key") if isinstance(variant, dict) else variant
    if key not in (None, "standard"):
        return False
    compat = g.get("compat")
    if isinstance(compat, dict) and compat.get("board") is False:
        return False
    sp = g.get("speed")
    return sp in (None, "rapid", "classical") or (sp == "blitz" and g.get("source") in ("friend", "ai"))


def event_stream(tok: str) -> Stream:
    """Games starting and ending, challenges. When it opens, Lichess first sends every game still going on."""
    return Stream("GET", "/api/stream/event", tok)


def seek_stream(tok: str, minutes: float, increment: int, rated: bool, color: str = "random") -> Stream:
    """A public seek: it waits in the lobby while the stream is open. Lichess closes it when someone accepts."""
    form = {"rated": "true" if rated else "false", "time": _num(minutes), "increment": str(int(increment)),
            "variant": "standard"}
    if color in ("white", "black"):
        form["color"] = color
    return Stream("POST", "/api/board/seek", tok, form=form)


def challenge_stream(tok: str, username: str, minutes: float, increment: int, rated: bool,
                     color: str = "random") -> Stream:
    """Challenge one player; it stays open while the stream is. Ends with {"done": "accepted"|"declined"|...}."""
    form = {"rated": "true" if rated else "false", "clock.limit": str(int(minutes * 60)),
            "clock.increment": str(int(increment)), "color": color, "variant": "standard", "keepAliveStream": "true"}
    return Stream("POST", f"/api/challenge/{urllib.parse.quote(username.strip())}", tok, form=form)


def challenge_ai(tok: str, level: int, minutes: float, increment: int, color: str = "random") -> dict:
    """A game against Lichess's computer (Stockfish, level 1-8). It starts at once; returns the game (with `id`)."""
    return _request("POST", "/api/challenge/ai", tok, timeout=20, form={
        "level": str(int(level)), "clock.limit": str(int(minutes * 60)), "clock.increment": str(int(increment)),
        "color": color, "variant": "standard"})


def game_stream(tok: str, game_id: str) -> Stream:
    """gameFull first, then a gameState after every move, offer and the end; also chatLine and opponentGone."""
    return Stream("GET", f"/api/board/game/stream/{urllib.parse.quote(game_id)}", tok)


def send_move(tok: str, game_id: str, uci: str) -> dict:
    return _request("POST", f"/api/board/game/{urllib.parse.quote(game_id)}/move/{uci}", tok, timeout=15)


GAME_ACTIONS = ("abort", "resign", "draw/yes", "draw/no", "takeback/yes", "takeback/no", "claim-victory")


def game_action(tok: str, game_id: str, action: str) -> dict:
    if action not in GAME_ACTIONS:
        raise ValueError(action)
    return _request("POST", f"/api/board/game/{urllib.parse.quote(game_id)}/{action}", tok, timeout=15)


def send_chat(tok: str, game_id: str, text: str) -> dict:
    return _request("POST", f"/api/board/game/{urllib.parse.quote(game_id)}/chat", tok, timeout=15,
                    form={"room": "player", "text": text[:140]})


def export_pgn(game_id: str, tok: str = "") -> str:
    """The finished game as PGN, with clock times."""
    return _request("GET", f"/game/export/{urllib.parse.quote(game_id)}?clocks=true&opening=true&evals=false",
                    tok or None, accept="application/x-chess-pgn")


def playing(tok: str) -> list[dict]:
    """The player's games going on now, the most urgent first."""
    return list(_request("GET", "/api/account/playing?nb=20", tok).get("nowPlaying") or [])


def play_ratings(acc: dict) -> dict[str, str]:
    """{'rapid': '1520', 'classical': '1500?'} from /api/account ('?' = provisional)."""
    out = {}
    for sp in SEEK_SPEEDS:
        perf = (acc.get("perfs") or {}).get(sp) or {}
        if perf.get("rating"):
            out[sp] = f"{perf['rating']}{'?' if perf.get('prov') else ''}"
    return out
