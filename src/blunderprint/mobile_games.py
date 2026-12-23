"""The phone's Games: the list of your games with the desktop's filters, search and words (ui/games.py), and a game with
its board, evaluation graph, moves, your mistakes and notes, and the actions on a game. Analysing a game now runs here
on the phone's Stockfish; the phone's background analysis is mobile_analysis. Every public function returns a JSON
string (phone.answer). The words are the desktop's where it has them, and the spans are phone.spans. No Qt here.

Positions and plies: a ply is a half-move number, 1 for White's first move. 'pos' is how many moves are on the board
(game_goto(ply) shows the position after move ply). A move, a mistake, a graph mark or a category is named by its ply.
game_goto(ply, focus=True) shows a mistake the way the desktop does: the position before that move, with its arrows. A
good move (praise.py) is shown the same way, with a green arrow."""
from __future__ import annotations

import dataclasses
import io
import sqlite3
from typing import Protocol

import chess
import chess.pgn

from . import (
    analysis,
    board_svg,
    db,
    export,
    mobile,
    mobile_analysis,
    pgnio,
    phone,
    plan,
    praise,
    reasons,
    scope,
    sync,
    sync_words,
    training,
)

SHOW = ("all", "count", "other")
RESULT_TEXT = {"win": "Win", "loss": "Loss", "draw": "Draw"}
RESULT_STYLE = {"win": "good", "loss": "critical", "draw": "muted"}
SIDE = {"white": "White", "black": "Black"}
MISTAKES = ("mistake", "blunder")  # the 'My mistakes' list: not inaccuracies
NO_GAMES = ("No games yet", "Sync games asks your backend for your newest Lichess and Chess.com games.")
NOT_CONNECTED = "This phone isn't connected. Connect it in Settings › Sync and devices first."
OFFLINE = "Can't reach your backend. Try again when you're online."
NOT_ANALYSED = "This game isn't analysed yet. It's analysed while your phone charges, or tap Analyse now."
START = "Start position. Use ◀ ▶ or tap a move or the graph."
NOTES_HINT = ("Write down what you thought during the game, where you were unsure and what you'd play differently, "
              "before you look at the engine.")
HIDDEN = "Engine hidden. Write your own notes first."
NO_MISTAKES = "No mistakes or blunders in this game."
ANALYSE_FIRST = "Analyse the game to see your mistakes."
NO_GOOD = "No good move stands out in this one. Not every game has one."
ANALYSE_FOR_GOOD = "Analyse the game to see your good moves."
NO_SIDE = "Set your side first: hold the game in the list and choose I was White or I was Black."
WHOLE_GAME = "THE WHOLE GAME"
SPOT = "Where did it go wrong?"  # the menu's way into spot.py
CATEGORY_TITLE = "Category (change it if wrong)"


class Progress(Protocol):
    def report(self, text: str) -> None: ...


@dataclasses.dataclass
class _Game:
    """The game open on the phone: its position, the focused mistake, and the viewer's switches."""
    game_id: int
    pos: int = 0
    focus: int | None = None  # the move (index) a mistake or a good move is shown for, with its arrows
    tab: str = "moves"        # the tab the game opens on
    hide: bool = False
    flip: bool = False
    analysing: bool = False


_open: _Game | None = None  # the game on screen; None: none


# ------------------------------------------------------------------ helpers

def _s(n: int) -> str:
    return "" if n == 1 else "s"


def _label(ply: int, san: str, mark: str = "") -> str:
    """'12...Nxd5' for the move at index ply (0 is White's first move)."""
    return f"{ply // 2 + 1}{'.' if ply % 2 == 0 else '...'}{san}{mark}"


def _colour(judgement: str) -> str:
    """The judgement's colour word for a span or a mark: 'serious' for a mistake."""
    return training.JUDGEMENT_STYLE[judgement].split()[0]


def _mark(judgement: str | None) -> str:
    return training.JUDGEMENT_MARK.get(judgement or "", "")


def _game(con: sqlite3.Connection, game_id: int) -> sqlite3.Row:
    row = con.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
    if row is None:
        raise ValueError("That game is gone.")
    return row


def _rows(con: sqlite3.Connection, game_id: int) -> dict[int, sqlite3.Row]:
    """The analysed moves by index (0 is White's first move)."""
    return {r["ply"]: r for r in con.execute("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (game_id,))}


def _replay(pgn: str) -> tuple[list[chess.Board], list[chess.Move]]:
    """The boards (before each move, and at the end) and the moves of a game."""
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise ValueError("The game has no moves.")
    board = game.board()
    boards = [board.copy()]
    moves: list[chess.Move] = []
    for move in game.mainline_moves():
        moves.append(move)
        board.push(move)
        boards.append(board.copy())
    return boards, moves


def _current() -> _Game:
    if _open is None:
        raise ValueError("No game is open.")
    return _open


def _mistake_indexes(rows: dict[int, sqlite3.Row], user: str | None) -> list[int]:
    return [p for p in sorted(rows) if rows[p]["judgement"] in MISTAKES and (user is None or rows[p]["color"] == user)]


def _elo(n: int | None) -> str:
    return f" ({n})" if n else ""


# ------------------------------------------------------------------ the list

def _row(g: sqlite3.Row, why: str | None, good: str) -> dict:
    """One line of the list: the desktop's columns as three lines, and the best thing in the game ('' for none)."""
    opp = g["opponent"] or f"{g['white']} – {g['black']}"
    if g["opp_elo"]:
        opp = f"{opp} ({g['opp_elo']})"
    line2 = " · ".join(x for x in (training.date_text(g["date"]), SIDE.get(g["user_color"], "?"), g["time_class"] or "",
                                   scope.ORIGIN_NAMES.get(g["origin"] or "otb", "")) if x)
    if not g["analyzed"]:
        line3 = "Not analysed"
    else:
        bits = [f"Accuracy {g['accuracy']:.0f}%"] if g["accuracy"] is not None else []
        bits += [f"{n} {m}" for n, m in ((g["n_blunders"] or 0, "??"), (g["n_mistakes"] or 0, "?"),
                                         (g["n_inacc"] or 0, "?!")) if n]
        line3 = " · ".join(bits or ["No mistakes"])
    if g["user_color"] is None:
        line3 += " · set your side"
    elif why is not None:
        line3 += f" · {why}"
    return {"id": g["id"], "opponent": opp, "result": RESULT_TEXT.get(g["user_result"], ""),
            "result_style": RESULT_STYLE.get(g["user_result"], "muted"), "line2": line2, "line3": line3,
            "good": good, "dimmed": why is not None}


@phone.answer
def games_screen(show: str = "count", query: str = "") -> dict:
    """The Games list: the filter ('all', 'count' or 'other'), the search, the count and the waiting lines, and the rows."""
    con = db.db()
    show = show if show in SHOW else "count"
    sc = scope.Scope.load(con)
    shown, sparams = sc.visible("")
    total = con.execute(f"SELECT COUNT(*) FROM games WHERE {shown}", sparams).fetchone()[0]
    cond, cparams = sc.where("")
    counting = con.execute(f"SELECT COUNT(*) FROM games WHERE {cond}", cparams).fetchone()[0]
    waiting = con.execute(f"SELECT COUNT(*) FROM games WHERE analyzed=0 AND {cond}", cparams).fetchone()[0]
    q = query.strip()
    where, params = [shown], list(sparams)
    if q:
        where.append("(opponent LIKE ? OR opening LIKE ? OR white LIKE ? OR black LIKE ?)")
        params += [f"%{q}%"] * 4
    games = con.execute(f"SELECT * FROM games WHERE {' AND '.join(where)} "
                        "ORDER BY date DESC, end_time DESC, id DESC", params).fetchall()
    rows = []
    accurate = praise.most_accurate(con)
    for g in games:
        why = sc.reason(g)
        if (show == "count" and why is not None) or (show == "other" and why is None):
            continue
        rows.append(_row(g, why, praise.highlight(con, g, accurate)))
    labels = {"all": f"All games ({total})", "count": f"Games that count ({counting})",
              "other": f"Games that don't ({total - counting})"}
    if counting == total:
        count_line = f"{total} game{_s(total)}, all count for training"
    else:
        count_line = f"{total} game{_s(total)}, {counting} count for training, {total - counting} don't"
    if q and not rows:
        empty = {"heading": f'No games match "{q}".', "text": ""}
    elif not rows and total == 0:
        empty = {"heading": NO_GAMES[0], "text": NO_GAMES[1]}
    else:
        empty = None
    waiting_line = ""
    if waiting:
        waiting_line = (f"{waiting} game{_s(waiting)} wait{'s' if waiting == 1 else ''} for analysis. "
                        f"The phone analyses {'it' if waiting == 1 else 'them'} while it charges, or your PC does "
                        "when it's on.")
    return {
        "title": "Games",
        "filters": [{"id": i, "label": labels[i], "selected": i == show} for i in SHOW],
        "query": query,
        "count_line": count_line,
        "waiting_line": waiting_line,
        "rows": rows,
        "empty": empty,
    }


@phone.answer
def games_sync() -> dict:
    """Sync games: the backend fetches new games from Lichess and Chess.com now, then a round brings them here."""
    con = db.db()
    remote = sync.backend(con)
    if remote is None:
        return {"state": "not_connected", "toast": NOT_CONNECTED}
    try:
        remote.fetch()
        result = sync.run(con, remote)
    except sync.SyncError as exc:
        mobile._round_failed(con, exc)  # the Sync screen's state; a removed phone stops syncing here
        if exc.kind == "auth":
            return {"state": "not_connected", "toast": NOT_CONNECTED}
        if exc.kind in ("offline", "unreachable"):
            return {"state": exc.kind, "toast": OFFLINE}
        return {"state": "error", "toast": mobile._words(exc.kind, f"Sync didn't go through: {exc}")}
    db.put(mobile.STATE, sync_words.OK, con)
    db.put(mobile.MESSAGE, "", con)
    new = len(result.new_games)
    toast = f"Sync done: {new} new game{_s(new)}, {result.known} already here." if new else "No new games."
    return {"state": "ok", "toast": toast}


# ------------------------------------------------------------------ actions on a game

@phone.answer
def game_actions(game_id: int) -> dict:
    """The long-press sheet: Open, Leave out of training or Count it again, I was White or Black, Share PGN, and
    Open on website when the game has a URL."""
    g = _game(db.db(), game_id)
    actions = [{"id": "open", "label": "Open"}]
    if g["excluded"]:
        actions.append({"id": "count_again", "label": "Count it again"})
    else:
        actions.append({"id": "leave_out", "label": "Leave out of training"})
    actions += [{"id": "white", "label": "I was White"}, {"id": "black", "label": "I was Black"},
                {"id": "share", "label": "Share PGN…"}]
    if g["url"]:
        actions.append({"id": "website", "label": "Open on website"})
    return {"title": f"{g['white']} vs {g['black']}", "actions": actions}


@phone.answer
def game_action(game_id: int, action: str) -> dict:
    """One action from the sheet. toast: the desktop's words for it; url: the game's site; pgn: the game as PGN."""
    con = db.db()
    g = _game(con, game_id)
    out = {"toast": "", "url": "", "pgn": ""}
    if action == "leave_out":
        con.execute("UPDATE games SET excluded=1 WHERE id=?", (game_id,))
        con.commit()
        out["toast"] = "Left the game out of training. Its drill cards are paused."
    elif action == "count_again":
        con.execute("UPDATE games SET excluded=NULL WHERE id=?", (game_id,))
        con.commit()
        out["toast"] = "The game counts again."
    elif action in ("white", "black"):
        pgnio.update_color(con, game_id, action)  # also works out the accuracy and the drill cards again
        out["toast"] = f"You played {action.capitalize()} in this game."
    elif action == "share":
        out["pgn"] = export.game_pgn(con, game_id)
    elif action == "website":
        out["url"] = g["url"] or ""
    elif action != "open":
        raise ValueError(f"Unknown action: {action}")
    return out


# ------------------------------------------------------------------ a game

@phone.answer
def game_open(game_id: int, at: int = -1) -> dict:
    """Opens a game: on your best move when it has one, else at your first mistake, else at the start. at: the index of
    a move to open on instead (0 is White's first move), as Today and Progress name it; -1 for none."""
    global _open
    con = db.db()
    g = _game(con, game_id)
    st = _Game(game_id=game_id)
    _open = st
    if g["analyzed"]:
        good = [m.ply for m in praise.good_moves(con, g)]
        mine = _mistake_indexes(_rows(con, game_id), g["user_color"])
        first = at if at >= 0 else (good or mine or [None])[0]
        if first is not None:
            st.pos = st.focus = first
        if first in mine:
            st.tab = "mistakes"
        if first in good or (at < 0 and praise.facts(con, g, praise.most_accurate(con))):
            st.tab = "good"
    return _view(con)


@phone.answer
def game_view() -> dict:
    """The open game as it is now."""
    return _view(db.db())


@phone.answer
def game_step(delta: str) -> dict:
    """One step: 'start', 'back', 'forward' or 'end'. Leaves a focused mistake."""
    con = db.db()
    st = _current()
    last = len(_replay(_game(con, st.game_id)["pgn"])[1])
    steps = {"start": 0, "end": last, "back": st.pos - 1, "forward": st.pos + 1}
    if delta not in steps:
        raise ValueError("Unknown step.")
    st.pos, st.focus = max(0, min(last, steps[delta])), None
    return _view(con)


@phone.answer
def game_goto(ply: int, focus: bool = False) -> dict:
    """The position after move ply (focus=False), or the position before the move ply with its arrows (focus=True): the
    ply of a mistake or a good move, as their lists give it."""
    con = db.db()
    st = _current()
    if focus:
        st.pos = st.focus = ply - 1
    else:
        st.pos, st.focus = ply, None
    return _view(con)


@phone.answer
def game_flip() -> dict:
    """The board the other way round."""
    st = _current()
    st.flip = not st.flip
    return _view(db.db())


@phone.answer
def game_hide_engine(on: bool) -> dict:
    """Hide engine (analyse it yourself first): no graph, marks, arrows or detail, and no mistakes list."""
    st = _current()
    st.hide = bool(on)
    return _view(db.db())


@phone.answer
def game_notes(text: str) -> dict:
    """Your notes on the game, saved as they are."""
    con = db.db()
    con.execute("UPDATE games SET notes=? WHERE id=?", (text, _current().game_id))
    con.commit()
    return {"saved": "Saved"}


@phone.answer
def game_categories(ply: int) -> dict:
    """The categories to choose from for a mistake, and the current one ticked."""
    con = db.db()
    row = con.execute("SELECT * FROM moves WHERE game_id=? AND ply=?", (_current().game_id, ply - 1)).fetchone()
    if row is None:
        return {"title": CATEGORY_TITLE, "options": []}
    current = row["user_category"] or row["category"] or ""
    return {"title": CATEGORY_TITLE,
            "options": [{"id": c, "label": c, "selected": c == current} for c in plan.CATEGORIES]}


@phone.answer
def game_set_category(ply: int, category: str) -> dict:
    """Your category for a mistake. Stored only when it differs from the automatic one (NULL otherwise), as the desktop
    stores it; the mistake is shown afterwards."""
    if category not in plan.CATEGORIES:
        raise ValueError("That category isn't on the list.")
    con = db.db()
    st = _current()
    row = con.execute("SELECT * FROM moves WHERE game_id=? AND ply=?", (st.game_id, ply - 1)).fetchone()
    if row is None:
        raise ValueError("That move isn't analysed.")
    user = None if category == row["category"] else category
    con.execute("UPDATE moves SET user_category=? WHERE game_id=? AND ply=?", (user, st.game_id, ply - 1))
    con.commit()
    st.pos = st.focus = ply - 1
    return _view(con)


@phone.answer
def game_pgn() -> dict:
    """The open game as PGN, and its file name."""
    con = db.db()
    gid = _current().game_id
    return {"pgn": export.game_pgn(con, gid), "name": export.file_name(con, [gid])}


@phone.answer
def game_analyse(progress: Progress | None = None) -> dict:
    """Analyses the open game now, on the phone's Stockfish. progress.report(text) gets 'Analysing… move 14 of 62'.
    The app calls this on its analysis thread (a game takes half a minute and must not hold up the other screens),
    then game_analysed on the main one to save it. Returns {"ok": bool}."""
    st = _current()

    def report(done: int, total: int) -> None:
        if progress is not None:
            progress.report(f"Analysing… move {max(done - 1, 0)} of {max(total - 1, 0)}")
    st.analysing = True
    try:
        return {"ok": mobile_analysis.analyse_game(st.game_id, report)}
    except analysis.Cancelled:
        return {"ok": False}
    except mobile_analysis.EngineFailed:
        return {"ok": False, "error": "engine", "text": mobile_analysis.ENGINE_FAILED}
    finally:
        st.analysing = False


@phone.answer
def game_analysed() -> dict:
    """Saves what game_analyse worked out for the open game (Analyse again replaces an earlier analysis), then its
    view."""
    con = db.db()
    st = _current()
    result = mobile_analysis._results.pop(st.game_id, None)  # pyright: ignore[reportPrivateUsage]
    if result is not None:
        analysis.save(con, st.game_id, result, analysis.limit_from_settings(con).depth)
    return _view(con)


# ------------------------------------------------------------------ the view

def _view(con: sqlite3.Connection) -> dict:
    st = _current()
    g = _game(con, st.game_id)
    boards, moves = _replay(g["pgn"])
    rows = _rows(con, st.game_id)
    analysed, user, last = bool(g["analyzed"]), g["user_color"], len(moves)
    st.pos = max(0, min(last, st.pos))
    focus = st.focus if st.focus is not None and 0 <= st.focus < last else None
    hidden = st.hide
    marks_on = analysed and not hidden
    good = praise.good_moves(con, g) if marks_on else []
    good_at = {m.ply: m for m in good}
    facts = praise.facts(con, g, praise.most_accurate(con)) if marks_on else []
    orientation = chess.BLACK if (user == "black") != st.flip else chess.WHITE
    arrows: list[board_svg.Arrow] = []
    if focus is not None:
        board, played = boards[focus], moves[focus]
        last_move = moves[focus - 1] if focus > 0 else None
        r = rows.get(focus)
        if focus in good_at:
            arrows = [board_svg.Arrow(played.from_square, played.to_square, board_svg.BEST_ARROW)]
        elif marks_on and r is not None:
            best = chess.Move.from_uci(r["best_uci"]) if r["best_uci"] else None
            arrows = board_svg.move_arrows(played, best, board_svg.PLAYED_ARROW)
        label = _label(focus, board.san(played))
    else:
        board = boards[st.pos]
        last_move = moves[st.pos - 1] if st.pos > 0 else None
        r = rows.get(st.pos)
        if not hidden and st.pos < last and r is not None and r["best_uci"]:
            best = chess.Move.from_uci(r["best_uci"])
            arrows = [board_svg.Arrow(best.from_square, best.to_square, board_svg.INFO_ARROW)]
        label = _label(st.pos - 1, boards[st.pos - 1].san(moves[st.pos - 1])) if st.pos else "Start position"
    shown = focus + 1 if focus is not None else st.pos  # the move the label names
    shown_good = good_at.get(shown - 1)
    if shown_good is not None:
        label += shown_good.mark
    graph = None
    if marks_on:
        points: list[float] = []
        marks: list[dict] = []
        for p in range(last):
            row = rows.get(p)
            if row is None:
                break
            points.append(round(analysis.win_pct(row["eval_after"]), 1))  # the position after move p + 1
            if row["judgement"] and (user is None or row["color"] == user):
                marks.append({"ply": p + 1, "style": _colour(row["judgement"])})
            elif p in good_at:
                marks.append({"ply": p + 1, "style": "good"})
        graph = {"points": points, "marks": marks}
    moves_out = []
    for p in range(0, last, 2):
        moves_out.append({"no": p // 2 + 1, "white": _move_view(p, boards, moves, rows, good_at, hidden),
                          "black": _move_view(p + 1, boards, moves, rows, good_at, hidden) if p + 1 < last else None})
    mistakes = []
    if not hidden:
        for p in _mistake_indexes(rows, user):
            r = rows[p]
            cat = r["user_category"] or r["category"] or ""
            mistakes.append({"ply": p + 1, "move": _label(p, r["san"]), "mark": training.JUDGEMENT_MARK[r["judgement"]],
                             "style": _colour(r["judgement"]), "category": cat, "better": r["best_san"] or ""})
    if hidden:
        mistakes_empty = ""
    elif not analysed:
        mistakes_empty = ANALYSE_FIRST
    elif not mistakes:
        mistakes_empty = NO_MISTAKES
    else:
        mistakes_empty = ""
    if good or facts:
        good_empty = ""
    elif hidden:
        good_empty = HIDDEN
    elif not analysed:
        good_empty = ANALYSE_FOR_GOOD
    else:
        good_empty = NO_GOOD if user else NO_SIDE
    good_count = f"{len(good)} good move{_s(len(good))}" if good else ""
    menu = [{"id": "share", "label": "Share PGN…"}]
    if analysed and user:
        menu.insert(0, {"id": "spot", "label": SPOT})
    if g["url"]:
        menu.append({"id": "website", "label": "Open on website"})
    menu += [{"id": "analyse", "label": "Analyse again"}, {"id": "flip", "label": "Flip board"}]
    return {
        "id": st.game_id,
        "title": f"{g['white']} vs {g['black']}",
        "header": _header(g),
        "sub": _sub(g, hidden, good_count),
        "sub_good": good_count,  # the part of sub in green
        "analysed": analysed,
        "board": phone.board_view(board, orientation, last_move, arrows),
        "label": label,
        "label_style": "good" if shown_good is not None else "",
        "ply": st.pos,
        "shown": shown,
        "last_ply": last,
        "graph": graph,
        "detail": (_good_detail(shown_good) if shown_good is not None
                   else _detail(con, st, focus, boards, moves, rows, analysed)),
        "tab": st.tab,
        "tabs": [{"id": "moves", "label": "Moves"},
                 {"id": "good", "label": f"Good ({len(good)})" if good else "Good"},
                 {"id": "mistakes", "label": f"Mistakes ({len(mistakes)})" if mistakes else "Mistakes"},
                 {"id": "notes", "label": "Notes"}],
        "moves": moves_out,
        "good": [{"ply": m.ply + 1, "move": m.label + m.mark, "line": m.line, "kind": m.kind} for m in good],
        "good_empty": good_empty,
        "facts_title": WHOLE_GAME if facts else "",
        "facts": [{"title": f.title, "line": f.line} for f in facts],
        "mistakes": mistakes,
        "mistakes_empty": mistakes_empty,
        "notes": g["notes"] or "",
        "notes_hint": NOTES_HINT,
        "hide_engine": hidden,
        "hidden_text": HIDDEN if hidden else "",
        "menu": menu,
        "analysing": st.analysing,
    }


def _header(g: sqlite3.Row) -> str:
    user = g["user_color"]
    white_elo = g["user_elo"] if user == "white" else g["opp_elo"] if user == "black" else None
    black_elo = g["user_elo"] if user == "black" else g["opp_elo"] if user == "white" else None
    return (f"{g['white']}{_elo(white_elo)} vs {g['black']}{_elo(black_elo)} · {g['result'] or ''}")


def _sub(g: sqlite3.Row, hidden: bool = False, good: str = "") -> str:
    """The line under the header; with the engine hidden, without what the engine found (accuracy, errors)."""
    bits = [training.date_text(g["date"]), g["time_class"] or "", g["opening"] or ""]
    if g["analyzed"] and g["user_color"] and not hidden:
        if g["accuracy"] is not None:
            bits.append(f"your accuracy {g['accuracy']:.0f}%")
        blunders, mistakes, inacc = g["n_blunders"] or 0, g["n_mistakes"] or 0, g["n_inacc"] or 0
        bits.append(f"{good + ', ' if good else ''}{blunders} blunder{_s(blunders)}, {mistakes} mistake{_s(mistakes)}, "
                    f"{inacc} inaccurac{'y' if inacc == 1 else 'ies'}")
    elif not g["analyzed"]:
        bits.append("not analysed yet")
    return " · ".join(b for b in bits if b)


def _move_view(p: int, boards: list[chess.Board], moves: list[chess.Move], rows: dict[int, sqlite3.Row],
               good_at: dict[int, praise.Good], hidden: bool) -> dict:
    """One move of the move list; ply is its half-move number (game_goto takes it). Marks hide with the engine."""
    row = rows.get(p)
    judgement = "" if hidden or row is None else (row["judgement"] or "")
    if p in good_at:
        return {"ply": p + 1, "san": boards[p].san(moves[p]), "mark": good_at[p].mark, "style": "good"}
    return {"ply": p + 1, "san": boards[p].san(moves[p]), "mark": _mark(judgement),
            "style": _colour(judgement) if judgement else ""}


def _good_detail(m: praise.Good) -> phone.Spans:
    """What a good move does: '13...Nxg4! Good move, Caught a slip: it takes White's bishop on g4…'"""
    return phone.spans(("good b", f"{m.label}{m.mark} Good move"), ("", ", "), ("b", m.kind), ("", f": {m.text}"))


def _why(con: sqlite3.Connection, r: sqlite3.Row, help_text: str) -> phone.Spans:
    """A mistake in words: what it did wrong and what answers it, then the better move (the green arrow) and its point.
    Without the analysis that needs, the category's help and the stored moves."""
    reason = reasons.mistake(con, r)
    if reason is None:
        return phone.spans(f": {help_text}", f" Better was {r['best_san']}." if r["best_san"] else "")
    out = phone.spans(". ", reason.why)
    if reason.better:
        out += phone.spans("\n", ("good b", f"Better (green arrow): {reason.better}. "), f"{reason.point} {reason.line}.")
    if reason.human:
        out += phone.spans("\n", ("b", f"Easier to find: {reason.human}. "), "It's the move your drill card asks for.")
    return out


def _detail(con: sqlite3.Connection, st: _Game, focus: int | None, boards: list[chess.Board], moves: list[chess.Move],
            rows: dict[int, sqlite3.Row], analysed: bool) -> phone.Spans:
    """What the board's move says, in words (the desktop's _describe)."""
    if not analysed:
        return phone.spans(NOT_ANALYSED)
    if st.hide:
        return []
    index = focus if focus is not None else st.pos - 1
    if index < 0:
        return phone.spans(START)
    r = rows.get(index)
    if r is None:
        return []
    san = boards[index].san(moves[index])
    if focus is not None and r["judgement"]:
        cat = r["user_category"] or r["category"] or ""
        return phone.spans(
            ("b", _label(index, san, _mark(r["judgement"]))), ("", " "),
            (_colour(r["judgement"]), r["judgement"].capitalize()), ("", ", "), ("b", cat),
            *_why(con, r, plan.CATEGORY_HELP.get(cat, "")))
    ev = r["eval_after"]
    ev_text = "mate" if abs(ev) >= analysis.MATE - 1000 else f"{ev / 100:+.1f}"
    parts: list[tuple[str, str]] = [
        ("b", _label(index, san, _mark(r["judgement"]))), ("", f" · eval {ev_text} (White's view). ")]
    if r["uci"] == r["best_uci"]:
        parts.append(("", "The engine's top choice."))
    elif r["judgement"]:
        cat = r["user_category"] or r["category"] or ""
        parts += [(_colour(r["judgement"]), r["judgement"].capitalize()), ("", ", "), ("b", cat),
                  ("", ". Better was "), ("b", r["best_san"] or ""), ("", f" ({r['best_line']}).")]
        reason = reasons.mistake(con, r)
        if reason is not None:
            parts.append(("", f"\n{reason.why}"))
    else:
        parts.append(("", f"Fine. Engine preferred {r['best_san'] or ''} (cost {r['win_drop']:.0f}% winning chances)."))
    return phone.spans(*parts)
