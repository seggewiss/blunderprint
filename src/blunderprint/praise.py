"""What you did well, from the analysis that's already stored: your good moves in a game, and what was good about the whole
game. The phone shows it beside the mistakes (mobile_games, mobile_progress, mobile). No engine runs for this and nothing
is stored. No Qt here.

Every line names a move or a number. Simply taking back, the only legal move and moves in a lost position aren't praised,
and a game can have nothing: the screens say so then."""
from __future__ import annotations

import dataclasses
import datetime as dt
import sqlite3

import chess

from . import analysis, explain, stats

SLIP = "Caught a slip"        # the opponent's mistake, answered
MATERIAL = "Won material"
STOPPED = "Stopped mate"
MATE = "Checkmate"

ERRORS = ("mistake", "blunder")
GAIN = 10          # an answer to a slip raises your winning chances by at least this (percentage points)
NET = 2            # won material: at least this many pawns' worth
LOST = 20          # winning chances (%) of a lost position
UNDECIDED = (10, 95)  # winning chances with something still to lose or to win
FAITHFUL = 2       # a good move costs less than this (%) against the engine's first choice
STRETCH = 6        # a clean stretch: at least this many of your moves
WINDOW = 10        # the games "most accurate" and "getting better" look at
ACCURATE_FROM = 5  # the most accurate game is named from this many games on
FELL = 3           # a mistake type is getting better when it fell by this many…
ROSE = 3           # …and accuracy when it rose by this many points
NAMED = 4          # a session names this many of the moves you found


@dataclasses.dataclass(frozen=True)
class Good:
    """One good move. ply is its index in the game (0 is White's first move), as in the moves table."""
    ply: int
    label: str    # '13...Nxg4'
    mark: str     # '!' ('' for checkmate: the # says it)
    kind: str
    does: str     # 'wins a bishop'
    line: str     # 'Wins a bishop after 13.Bg4'
    reason: str   # "takes White's bishop on g4 and ends the attack on your queen on e6"; '' when there's no concrete point
    before: int   # your winning chances (%) before the opponent's move…
    after: int    # …and after yours
    wins: bool    # it mates or wins material

    @property
    def gain(self) -> int:
        return self.after - self.before

    @property
    def text(self) -> str:
        """Why it's good, in sentences: 'it takes White's bishop on g4. Your winning chances went from 51% to 93%.'"""
        if self.kind == MATE:
            return "it ends the game."
        out = f"it {self.reason or self.does}."
        piece = self.does.removeprefix("wins a ")
        if self.reason and self.does.startswith("wins ") and f"{piece} on" not in self.reason.split(",")[0]:
            out += f" It {self.does}."
        if self.gain >= GAIN:
            out += f" Your winning chances went from {self.before}% to {self.after}%."
        return out


@dataclasses.dataclass(frozen=True)
class Fact:
    """Something good about the whole game. short: its line in the Games list."""
    title: str
    line: str
    short: str


_cache: dict[int, tuple[tuple, list[Good]]] = {}  # game id -> (its analysis's signature, its good moves)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _line(board: chess.Board, move: chess.Move, reply_line: str | None) -> list[chess.Move]:
    """The move and the stored line after it ('14. c4 dxc4 15. dxc4'), as far as it's legal."""
    b = board.copy(stack=False)
    b.push(move)
    out = [move]
    for token in (reply_line or "").replace("...", ". ").split():
        if token.rstrip(".").isdigit():
            continue
        try:
            reply = b.parse_san(token)
        except ValueError:
            break
        out.append(reply)
        b.push(reply)
    return out


def _taken(board: chess.Board, move: chess.Move) -> int:
    """What a move takes, in pawns."""
    if not board.is_capture(move):
        return 0
    return analysis.VAL[board.piece_type_at(explain.captured_square(board, move)) or chess.PAWN]


def _free_piece(points: explain.Points) -> str:
    """The piece (not a pawn) the move takes for free: 'knight', or ''."""
    for clause in points.good:
        if clause.startswith("takes ") and clause.endswith(" for free"):
            piece = clause.split(" on ")[0].split()[-1]
            return "" if piece == "pawn" else piece
    return ""


def _does(points: explain.Points, story: str, stops: bool) -> str:
    """What the move does, in a few words, for the lists. '' when there's nothing concrete to name. stops: it's shown
    for the mate it stops."""
    if story:
        return "wins " + story.removeprefix("you win ")
    if _free_piece(points):
        return f"wins a {_free_piece(points)}"
    for clause in points.good:
        if stops and "threat of mate with " in clause:
            return "stops mate with " + clause.split("threat of mate with ")[1]
    if points.fork:
        return "is a fork"
    for clause in points.good:
        if clause.startswith("castles"):
            return "castles to safety"
        if clause.startswith("gets the ") and clause.endswith(" out of danger"):
            return "saves the " + clause.removeprefix("gets the ").removesuffix(" out of danger")
        if clause.startswith("takes "):
            piece = clause.split(" on ")[0].split()[-1]
            return f"takes the {piece}"
    return points.good[0] if points.good else ""


def _good(r: sqlite3.Row, prev: sqlite3.Row | None, may_stop: bool) -> Good | None:
    """The move of row r as a good move, or None. prev: the opponent's move before it. may_stop: 'Stopped mate' is still
    free (a threat that stays on the board is stopped again by every move)."""
    if r["judgement"] or r["win_before"] is None or r["win_after"] is None or (r["win_drop"] or 0) >= FAITHFUL:
        return None
    board, move = chess.Board(r["fen_before"]), chess.Move.from_uci(r["uci"])
    label = explain.label(board, move)
    after = round(r["win_after"])
    before = round(r["win_before"])
    if prev is not None and prev["win_before"] is not None:
        before = round(100 - prev["win_before"])
    if r["san"].endswith("#"):
        return Good(r["ply"], label, "", MATE, "is checkmate", "Ends the game", "", before, after, True)
    if board.legal_moves.count() == 1:
        return None
    taken_before = 0
    if prev is not None:
        was, reply = chess.Board(prev["fen_before"]), chess.Move.from_uci(prev["uci"])
        taken_before = _taken(was, reply)
        if taken_before and board.is_capture(move) and move.to_square == reply.to_square:
            return None  # simply taking back
    slip = prev is not None and prev["judgement"] in ERRORS and after - before >= GAIN and after > LOST
    undecided = UNDECIDED[0] <= r["win_before"] <= UNDECIDED[1]
    if not slip and not undecided:
        return None
    story, net = explain.counted(board, _line(board, move, r["reply_line"]), analysis.pov(r["eval_after"], board.turn))
    # What the opponent just took is part of the same exchange: winning it back isn't winning material
    won = net - taken_before >= NET and story.startswith("you win ")
    if not slip and not won and not (may_stop and explain.mate_threat(board) is not None):
        return None
    points = explain.describe(board, move, board.turn)
    stops = may_stop and undecided and any("threat of mate with " in g for g in points.good)
    if not (points.fork or _taken(board, move) >= 3 or board.gives_check(move)
            or any(c.startswith(("attacks ", "pins ")) for c in points.good)):
        won = False  # the material comes later in the engine's line: this move alone doesn't win it
    if slip:
        kind = STOPPED if stops and not won else SLIP
    elif won:
        kind = MATERIAL
    elif stops:
        kind = STOPPED
    else:
        return None
    does = _does(points, story if won else "", kind == STOPPED)
    if not does:  # a quiet answer to a slip: it names the slip
        assert prev is not None
        side = explain.side(not board.turn)
        does = line = f"uses {side}'s slip {explain.label(chess.Board(prev['fen_before']), chess.Move.from_uci(prev['uci']))}"
    elif slip and kind == SLIP and prev is not None:
        line = f"{does} after {explain.label(chess.Board(prev['fen_before']), chess.Move.from_uci(prev['uci']))}"
    else:
        line = does
    reason = explain.sentence(board, move, board.turn).removeprefix(board.san(move)).strip()
    return Good(r["ply"], label, "!", kind, does, _cap(line), reason, before, after, won or bool(_free_piece(points)))


def _rank(good: Good) -> tuple:
    """Best first: checkmate, moves that win material, then the biggest gain in winning chances."""
    return good.kind == MATE, good.wins, good.gain, -good.ply


def _signature(con: sqlite3.Connection, g: sqlite3.Row) -> tuple:
    """Changes with the game's analysis and with your side."""
    return (g["hash"], g["user_color"],
            *con.execute("SELECT COUNT(*), TOTAL(eval_after), TOTAL(win_drop) FROM moves WHERE game_id=?",
                         (g["id"],)).fetchone())


def good_moves(con: sqlite3.Connection, g: sqlite3.Row) -> list[Good]:
    """Your good moves in the game g (a row of games), the best first. Empty when it isn't analysed or has no side of
    yours. Kept in memory until the game's analysis changes."""
    if not g["analyzed"] or not g["user_color"]:
        return []
    key = _signature(con, g)
    kept = _cache.get(g["id"])
    if kept is not None and kept[0] == key:
        return kept[1]
    rows = {r["ply"]: r for r in con.execute("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (g["id"],))}
    out: list[Good] = []
    for ply, r in rows.items():
        if r["color"] == g["user_color"] and r["fen_before"] and r["uci"]:
            prev = rows.get(ply - 1)
            found = _good(r, prev if prev is not None and prev["fen_before"] and prev["uci"] else None,
                          not any(x.kind == STOPPED for x in out))
            if found is not None:
                out.append(found)
    out.sort(key=_rank, reverse=True)
    _cache[g["id"]] = (key, out)
    return out


# ------------------------------------------------------------------ the whole game

def _came_back(con: sqlite3.Connection, g: sqlite3.Row) -> Fact | None:
    if g["user_result"] not in ("win", "draw"):
        return None
    low = con.execute("SELECT MIN(MIN(win_before, win_after)) FROM moves WHERE game_id=? AND color=?",
                      (g["id"], g["user_color"])).fetchone()[0]
    if low is None or low > LOST:
        return None
    return Fact("You came back", f"From {low:.0f}% winning chances to a {g['user_result']}",
                "You came back from a lost position")


def _stretch(con: sqlite3.Connection, g: sqlite3.Row) -> Fact | None:
    """Your longest run of moves without a mistake, while there was still something to lose."""
    best: list[int] = []
    run: list[int] = []
    for r in con.execute("SELECT ply, judgement, win_before FROM moves WHERE game_id=? AND color=? ORDER BY ply",
                         (g["id"], g["user_color"])):
        if r["win_before"] is None or r["win_before"] < UNDECIDED[0] or r["judgement"] in ERRORS:
            run = []
            continue
        run.append(r["ply"] // 2 + 1)
        if len(run) > len(best):
            best = list(run)
    if len(best) < STRETCH:
        return None
    line = f"Moves {best[0]}–{best[-1]} without a mistake"
    return Fact("Clean stretch", line, line)


def most_accurate(con: sqlite3.Connection) -> tuple[int, Fact] | None:
    """The most accurate of your last games that count, with its game id; None with too few games."""
    games = [g for g in stats.user_games(con, analyzed_only=True) if g["accuracy"] is not None]
    last = games[-WINDOW:]
    if len(last) < ACCURATE_FROM:
        return None
    best = max(last, key=lambda g: g["accuracy"])
    if len(games) > len(last):
        title, among = f"The most accurate of your last {WINDOW} games", f"the best of your last {WINDOW} that count"
    else:
        title, among = "Your most accurate game so far", "the best of your games that count"
    return best["id"], Fact(title, f"{best['accuracy']:.0f}%, {among}", title)


def facts(con: sqlite3.Connection, g: sqlite3.Row, accurate: tuple[int, Fact] | None) -> list[Fact]:
    """What was good about the whole game. accurate: most_accurate(con), asked once for a list of games."""
    if not g["analyzed"] or not g["user_color"]:
        return []
    found = [_came_back(con, g), accurate[1] if accurate is not None and accurate[0] == g["id"] else None,
             _stretch(con, g)]
    return [f for f in found if f is not None]


def highlight(con: sqlite3.Connection, g: sqlite3.Row, accurate: tuple[int, Fact] | None) -> str:
    """The best thing in the game in one line, for the Games list; '' when nothing stands out."""
    came_back = _came_back(con, g) if g["analyzed"] and g["user_color"] else None
    if came_back is not None:
        return came_back.short
    moves = good_moves(con, g)
    if moves:
        return f"{moves[0].label} {moves[0].does}"
    whole = facts(con, g, accurate)
    return whole[0].short if whole else ""


# ------------------------------------------------------------------ over several games

def best_moves(con: sqlite3.Connection, games: list[sqlite3.Row], limit: int) -> list[tuple[sqlite3.Row, Good]]:
    """The best move of each game that has a checkmate or a move that won material; the last games of the list first."""
    out: list[tuple[sqlite3.Row, Good]] = []
    for g in reversed(games):
        if len(out) >= limit:
            break
        moves = good_moves(con, g)
        if moves and moves[0].wins:
            out.append((g, moves[0]))
    return out


def best_of_week(con: sqlite3.Connection, day: dt.date) -> tuple[sqlite3.Row, Good] | None:
    """The best move of the games that count, played in the 7 days up to day."""
    first, last = (day - dt.timedelta(days=6)).isoformat(), day.isoformat()
    found = [(g, moves[0]) for g in stats.user_games(con, analyzed_only=True)
             if first <= (g["date"] or "") <= last and (moves := good_moves(con, g))]
    return max(found, key=lambda x: (_rank(x[1])[:3], x[0]["date"], x[0]["id"]), default=None)


def day_text(iso: str | None) -> str:
    """'17 Dec'."""
    try:
        d = dt.date.fromisoformat((iso or "")[:10])
    except ValueError:
        return iso or ""
    return f"{d.day} {d:%b}"


def put_right(found: list[tuple[str, str]]) -> dict | None:
    """The mistakes of your games that a training session put right, as a card's title and text; None for none. found:
    each solved card's move ('8...Be6') and the opponent of its game."""
    if not found:
        return None
    n, one = len(found), len(found) == 1
    shown = found if n <= NAMED else found[:NAMED - 1]
    more = [f"{n - len(shown)} more"] if n > len(shown) else []
    them, title = ("it", "1 of your mistakes put right") if one else ("them", f"{n} of your mistakes put right")
    if len({opponent for _m, opponent in found}) == 1:
        moves = explain.join([m for m, _o in shown] + more)
        text = f"{moves}: you missed {them} against {found[0][1]} and found {them} now."
    else:
        moves = explain.join([f"{m} against {o}" for m, o in shown] + more)
        text = f"{moves}: you missed them in your games and found them now."
    return {"title": title, "text": text}


def _times(n: int) -> str:
    return "not once" if n == 0 else "once" if n == 1 else f"{n} times"


def getting_better(con: sqlite3.Connection) -> tuple[int, list[tuple[str, str]]]:
    """How many analysed games count, and what clearly improved in your last WINDOW of them against the WINDOW before:
    up to three (name, 'was and is'), the biggest first. Nothing before there are twice WINDOW games."""
    games = stats.user_games(con, analyzed_only=True)
    if len(games) < 2 * WINDOW:
        return len(games), []
    before, last = games[-2 * WINDOW:-WINDOW], games[-WINDOW:]
    was = stats.category_counts(stats.mistake_rows(con, [g["id"] for g in before]))
    now = stats.category_counts(stats.mistake_rows(con, [g["id"] for g in last]))
    fell = sorted(((n - now[cat], cat, n) for cat, n in was.items() if n - now[cat] >= FELL), reverse=True)
    out = [(cat, f"{_times(now[cat])}, down from {n}") for _d, cat, n in fell]
    acc = [[g["accuracy"] for g in part if g["accuracy"] is not None] for part in (before, last)]
    if all(acc):
        a, b = (sum(x) / len(x) for x in acc)
        if b - a >= ROSE:
            out = [*out[:2], ("Accuracy", f"{b:.0f}%, up from {a:.0f}%")]
    return len(games), out[:3]
