"""Which games count for training: the sources you use (Settings) and Games that count (Plan).

A game drops out in three ways, coarse to fine: its source is off in Settings (the game is hidden everywhere), it is
outside Games that count (its source, clock or date isn't ticked), or you left it out by hand (games.excluded). A game
whose side isn't set never counts, as before. Nothing is deleted: the drill cards of a game that doesn't count are
only left out of the drill's queries, so they come back with their history when the game counts again.

Everything that learns from games (Progress, this week's focus, the drill, the coach, the drill solutions' rating,
automatic analysis) asks `Scope.where()`; the Games list asks `Scope.reason()` per game. The two must agree: the tests
check that they do.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import sqlite3
from dataclasses import dataclass, field

import chess.pgn

from . import db

ORIGINS = ("chess.com", "lichess", "otb")
ORIGIN_NAMES = {"chess.com": "chess.com", "lichess": "Lichess", "otb": "Over the board"}
USE_KEYS = {"chess.com": "use_chesscom", "lichess": "use_lichess", "otb": "use_otb"}
SCOPE_KEY = "scope"
TIME_CLASSES = ("bullet", "blitz", "rapid", "classical", "daily")


# ---------------------------------------------------------------------------------------------- one game

def origin_of(source: str | None, url: str | None = None, site: str | None = None) -> str:
    """chess.com, lichess or otb (over the board: pasted or opened PGN without a chess.com or Lichess link)."""
    text = " ".join(x for x in (source, url, site) if x).lower()
    if "chess.com" in text:
        return "chess.com"
    if "lichess" in text:
        return "lichess"
    return "otb"


def _minutes(seconds: int) -> str:
    whole, part = divmod(seconds, 60)
    frac = {0: "", 15: "¼", 30: "½", 45: "¾"}.get(part)
    if frac is None:
        return f"{seconds / 60:.1f}".rstrip("0").rstrip(".")
    return f"{whole or ''}{frac}" or "0"


def clock_label(tc: str | None) -> str:
    """A PGN TimeControl as players say it: '900+10' -> '15+10', '600' -> '10+0', '1/86400' -> '1 day',
    '40/5400:1800+30' -> '90+30'. No clock: ''."""
    if not tc or tc in ("-", "?"):
        return ""
    first = tc.split(":")[0]
    if first.startswith("1/"):  # daily: seconds per move
        try:
            days = round(int(first[2:]) / 86400)
        except ValueError:
            return ""
        return f"{days} day{'s' if days != 1 else ''}"
    from .pgnio import base_and_inc
    base, inc = base_and_inc(tc)
    if base is None:
        return ""
    last = tc.split(":")[-1]
    if ":" in tc and "+" in last:  # FIDE classical: the increment is on the last period
        try:
            inc = int(float(last.partition("+")[2]))
        except ValueError:
            pass
    return f"{_minutes(base)}+{inc}"


def clock_sort_key(label: str) -> tuple:
    """Shortest clock first; daily clocks last."""
    if not label:
        return (2, 0, 0)
    if "day" in label:
        return (1, int(label.split()[0]), 0)
    base, _, inc = label.partition("+")
    minutes = {"¼": 0.25, "½": 0.5, "¾": 0.75}
    value = 0.0
    for ch in base:
        if ch in minutes:
            value += minutes[ch]
    digits = "".join(ch for ch in base if ch.isdigit() or ch == ".")
    value += float(digits) if digits else 0
    return (0, value + 40 * int(inc or 0) / 60, int(inc or 0))


def backfill(con: sqlite3.Connection) -> int:
    """Give games imported before origins and clocks were stored their origin and clock."""
    rows = con.execute("SELECT id, source, url, time_control, pgn FROM games WHERE origin IS NULL").fetchall()
    for r in rows:
        try:
            headers = chess.pgn.read_headers(io.StringIO(r["pgn"] or ""))
        except Exception:  # pragma: no cover - python-chess is lenient
            headers = None
        site = headers.get("Site", "") if headers is not None else ""
        con.execute("UPDATE games SET origin=?, clock=? WHERE id=?",
                    (origin_of(r["source"], r["url"], site), clock_label(r["time_control"]), r["id"]))
    return len(rows)


def short_day(iso: str) -> str:
    try:
        d = dt.date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{d.day} {d.strftime('%b')}" + ("" if d.year == dt.date.today().year else f" {d.year}")


# ---------------------------------------------------------------------------------------------- the scope

@dataclass
class Scope:
    """use: the sources on in Settings. origins: the sources ticked in Games that count. clocks: the clocks ticked
    (None: any clock); over-the-board games count with any clock. since: the first day that counts (None: any)."""
    use: dict[str, bool] = field(default_factory=lambda: dict.fromkeys(ORIGINS, True))
    origins: set[str] = field(default_factory=lambda: set(ORIGINS))
    clocks: set[str] | None = None
    since: str | None = None
    picked: set[str] = field(default_factory=set)  # the clocks ticked last time, kept while Any clock is on

    # ---------------------------------------------------------------- storage
    @classmethod
    def load(cls, con: sqlite3.Connection | None = None) -> Scope:
        use = {o: db.get(USE_KEYS[o], con) != "0" for o in ORIGINS}
        try:
            raw = json.loads(db.get(SCOPE_KEY, con) or "{}")
        except ValueError:
            raw = {}
        origins = set(raw.get("origins", ORIGINS)) & set(ORIGINS)
        clocks = raw.get("clocks")
        since = raw.get("since") or None
        if since:
            try:
                dt.date.fromisoformat(since)
            except ValueError:
                since = None
        return cls(use, origins, None if clocks is None else set(clocks), since, set(raw.get("picked") or []))

    def save(self, con: sqlite3.Connection | None = None) -> None:
        for o in ORIGINS:
            db.put(USE_KEYS[o], "1" if self.use[o] else "0", con)
        if self.clocks is not None:
            self.picked = set(self.clocks)
        db.put(SCOPE_KEY, json.dumps({"origins": sorted(self.origins),
                                      "clocks": None if self.clocks is None else sorted(self.clocks, key=clock_sort_key),
                                      "picked": sorted(self.picked, key=clock_sort_key),
                                      "since": self.since}), con)

    # ---------------------------------------------------------------- questions
    def used(self) -> list[str]:
        return [o for o in ORIGINS if self.use[o]]

    def counting_origins(self) -> list[str]:
        return [o for o in ORIGINS if self.use[o] and o in self.origins]

    def everything(self) -> bool:
        """Every game of a source that's on counts (apart from the ones left out by hand)."""
        return set(self.used()) <= self.origins and self.clocks is None and self.since is None

    def visible(self, alias: str = "g") -> tuple[str, list]:
        """SQL for the games whose source is on."""
        a = f"{alias}." if alias else ""
        used = self.used()
        if not used:
            return "0", []
        return f"COALESCE({a}origin, 'otb') IN ({','.join('?' * len(used))})", list(used)

    def where(self, alias: str = "g") -> tuple[str, list]:
        """SQL for the games that count."""
        a = f"{alias}." if alias else ""
        origins = self.counting_origins()
        if not origins:
            return "0", []
        conds = [f"{a}user_color IS NOT NULL", f"COALESCE({a}excluded, 0) = 0",
                 f"COALESCE({a}origin, 'otb') IN ({','.join('?' * len(origins))})"]
        params: list = list(origins)
        if self.clocks is not None:
            clocks = sorted(self.clocks)
            if clocks:
                conds.append(f"(COALESCE({a}origin, 'otb') = 'otb' OR COALESCE({a}clock, '') IN "
                             f"({','.join('?' * len(clocks))}))")
                params += clocks
            else:
                conds.append(f"COALESCE({a}origin, 'otb') = 'otb'")
        if self.since:
            conds.append(f"{a}date >= ?")
            params.append(self.since)
        return " AND ".join(conds), params

    def hidden(self, row) -> bool:
        return not self.use.get(row["origin"] or "otb", True)

    def kind(self, row) -> str | None:
        """Why a game doesn't count: hidden, side, excluded, origin, clock or date (the first that applies);
        None when it counts. The same rules as where()."""
        origin = row["origin"] or "otb"
        if not self.use.get(origin, True):
            return "hidden"
        if row["user_color"] is None:
            return "side"
        if row["excluded"]:
            return "excluded"
        if origin not in self.origins:
            return "origin"
        if origin != "otb" and self.clocks is not None and (row["clock"] or "") not in self.clocks:
            return "clock"
        if self.since and (row["date"] or "") < self.since:
            return "date"
        return None

    def reason(self, row) -> str | None:
        """Why a game doesn't count, in a few words for the Games list; None when it counts."""
        kind = self.kind(row)
        name = ORIGIN_NAMES[row["origin"] or "otb"]
        return {None: None,
                "hidden": f"Hidden ({name} is off)",
                "side": "Set your side",
                "excluded": "Left out by you",
                "origin": f"Doesn't count ({name})",
                "clock": f"Doesn't count ({row['clock'] or 'no clock'})",
                "date": f"Doesn't count (before {short_day(self.since or '')})"}[kind]

    def not_counting_label(self, kind: str, origin: str) -> str:
        """A line of 'Not counting' in Plan › Games that count."""
        name = ORIGIN_NAMES[origin]
        return {"hidden": f"{name}: off in Settings",
                "side": "Your side isn't set",
                "excluded": "Left out by you",
                "origin": f"{name}: not ticked",
                "clock": f"{name}: clocks not ticked",
                "date": f"Played before {short_day(self.since or '')}"}[kind]

    def counts(self, row) -> bool:
        return self.reason(row) is None

    def describe(self) -> str:
        """The games that count, in a few words: 'Lichess 15+10 and over the board'."""
        origins = self.counting_origins()
        if not origins:
            return "no source ticked"
        online = [ORIGIN_NAMES[o] for o in origins if o != "otb"]
        items: list[str] = []
        if online and self.clocks is None:
            items += online
        elif online and self.clocks:
            clocks = ", ".join(sorted(self.clocks, key=clock_sort_key))
            items.append(f"{online[0]} {clocks}" if len(online) == 1 else f"{' and '.join(online)} at {clocks}")
        if "otb" in origins:
            items.append("over the board")
        if not items:
            return "no clock ticked"
        text = items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
        if self.since:
            text += f", from {short_day(self.since)}"
        return text


def where(con: sqlite3.Connection | None = None, alias: str = "g") -> tuple[str, list]:
    return Scope.load(con).where(alias)


def counting_ids(con: sqlite3.Connection, ids: list[int]) -> list[int]:
    """Those of these games that count, in the order given (for automatic analysis)."""
    if not ids:
        return []
    cond, params = where(con)
    marks = ",".join("?" * len(ids))
    ok = {r[0] for r in con.execute(f"SELECT g.id FROM games g WHERE g.id IN ({marks}) AND {cond}", [*ids, *params])}
    return [i for i in ids if i in ok]


def played_clocks(con: sqlite3.Connection, sc: Scope | None = None) -> list[tuple[str, str, int]]:
    """(clock, time class, games) of the online games of the sources that are on, shortest clock first. Clocks
    ticked in the scope but not played (any more) are in it too, with 0 games, so they can be unticked."""
    sc = sc or Scope.load(con)
    online = [o for o in ("chess.com", "lichess") if sc.use[o]]
    found: dict[str, list] = {}
    if online:
        for clock, tclass, n in con.execute(
                f"""SELECT clock, time_class, COUNT(*) FROM games
                    WHERE COALESCE(origin, 'otb') IN ({','.join('?' * len(online))}) AND COALESCE(clock, '') != ''
                      AND user_color IS NOT NULL
                    GROUP BY clock, time_class""", online):
            entry = found.setdefault(clock, [tclass, 0, 0])
            if n > entry[2]:  # the class most games of this clock have
                entry[0], entry[2] = tclass, n
            entry[1] += n
    for clock in (sc.clocks or set()) | sc.picked:
        if clock not in found:
            from .pgnio import time_class_for
            found[clock] = [_class_of_label(clock, time_class_for), 0, 0]
    return sorted(((c, e[0] or "", e[1]) for c, e in found.items()), key=lambda t: clock_sort_key(t[0]))


def _class_of_label(label: str, time_class_for) -> str:
    """bullet, blitz, rapid, classical or daily for a clock label like '15+10' (no games to ask)."""
    if "day" in label:
        return "daily"
    key = clock_sort_key(label)
    try:
        return time_class_for(f"{int(key[1] * 60 - 40 * key[2])}+{key[2]}") or ""
    except Exception:
        return ""


def summary(con: sqlite3.Connection) -> tuple[str, str]:
    """The line above Progress: (what counts, what doesn't), as HTML-free text."""
    sc = Scope.load(con)
    cond, params = sc.where("")
    counting = con.execute(f"SELECT COUNT(*) FROM games WHERE {cond}", params).fetchone()[0]
    shown, sparams = sc.visible("")
    visible = con.execute(f"SELECT COUNT(*) FROM games WHERE {shown}", sparams).fetchone()[0]
    hidden = [(o, con.execute("SELECT COUNT(*) FROM games WHERE COALESCE(origin, 'otb')=?", (o,)).fetchone()[0])
              for o in ORIGINS if not sc.use[o]]
    hidden = [(o, n) for o, n in hidden if n]
    plural = "s" if counting != 1 else ""
    if counting == visible and not hidden:
        return (f"All {counting} game{plural} count.",
                "To leave out bullet or other clocks, choose the games that count in Plan.")
    head = f"{counting} game{plural} count{'' if plural else 's'}: {sc.describe()}."
    parts = []
    if visible - counting:
        parts.append(f"{visible - counting} other{'s' if visible - counting != 1 else ''}")
    for o, n in hidden:
        parts.append(f"{n} {ORIGIN_NAMES[o] if o != 'otb' else 'over-the-board'} game{'s' if n != 1 else ''}")
    if not parts:
        return head, ""
    joined = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    single = len(parts) == 1 and joined.startswith("1 ")
    return head, f"{joined} {'isn' if single else 'aren'}'t in these numbers."


def drill_split(con: sqlite3.Connection) -> tuple[int, int]:
    """(drill cards from games that count, cards paused because their game doesn't count). Suspended cards aside."""
    cond, params = where(con)
    counted = con.execute(f"SELECT COUNT(*) FROM drill d JOIN games g ON g.id = d.game_id "
                          f"WHERE d.suspended IS NULL AND {cond}", params).fetchone()[0]
    total = con.execute("SELECT COUNT(*) FROM drill d JOIN games g ON g.id = d.game_id "
                        "WHERE d.suspended IS NULL AND g.user_color IS NOT NULL").fetchone()[0]
    return counted, total - counted


def origin_numbers(con: sqlite3.Connection, origin: str) -> tuple[int, int]:
    """(games, drill cards) of one source: what switching it off hides and pauses."""
    games = con.execute("SELECT COUNT(*) FROM games WHERE COALESCE(origin, 'otb')=?", (origin,)).fetchone()[0]
    cards = con.execute("""SELECT COUNT(*) FROM drill d JOIN games g ON g.id = d.game_id
                           WHERE COALESCE(g.origin, 'otb')=? AND d.suspended IS NULL""", (origin,)).fetchone()[0]
    return games, cards
