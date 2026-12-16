"""Plain-language reasons for the Drill: why a move fails or works, in chess terms, not in winning chances.

Everything here is read off the board and the engine's line with python-chess: what a move takes, attacks, defends or
leaves hanging, whether it's a fork, a pin or a mate threat, what the opponent answers and what that line wins.
Nothing is guessed: when a move has no concrete point, the text says so.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

import chess

from .analysis import MATE, NAME, VAL, material_name, score_text, win_pct

PLURAL = {chess.PAWN: "pawns", chess.KNIGHT: "knights", chess.BISHOP: "bishops", chess.ROOK: "rooks",
          chess.QUEEN: "queens"}


def side(color: chess.Color) -> str:
    return "White" if color == chess.WHITE else "Black"


def join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def name(board: chess.Board, square: chess.Square, me: chess.Color, adjective: str = "") -> str:
    """'your rook on h1', "Black's undefended bishop on a5"."""
    piece = board.piece_at(square)
    if piece is None:
        return chess.square_name(square)
    owner = "your" if piece.color == me else f"{side(piece.color)}'s"
    return f"{owner} {adjective + ' ' if adjective else ''}{NAME[piece.piece_type]} on {chess.square_name(square)}"


def loose(board: chess.Board, color: chess.Color) -> dict[chess.Square, str]:
    """This side's pieces (not the king) that can be won: attacked and either undefended or attacked by a cheaper
    piece. Square -> 'undefended' or 'attacked by a pawn'."""
    out: dict[chess.Square, str] = {}
    for square, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type == chess.KING:
            continue
        attackers = board.attackers(not color, square)
        if not attackers:
            continue
        if not board.attackers(color, square):
            out[square] = "undefended"
            continue
        kinds = [t for a in attackers if (t := board.piece_type_at(a)) is not None and t != chess.KING]
        cheapest = min(kinds, key=VAL.__getitem__) if kinds else None
        if cheapest is not None and VAL[cheapest] < VAL[piece.piece_type]:
            out[square] = f"attacked by a {NAME[cheapest]}"
    return out


def mate_in_one(board: chess.Board) -> chess.Move | None:
    """A move that mates right away for the side to move."""
    for move in board.legal_moves:
        board.push(move)
        mate = board.is_checkmate()
        board.pop()
        if mate:
            return move
    return None


def mate_threat(board: chess.Board) -> tuple[chess.Board, chess.Move] | None:
    """The mate in one the side NOT to move would have if it were its turn (the threat to see), with the board to
    write it from."""
    if board.is_check():
        return None
    b = board.copy(stack=False)
    b.turn = not b.turn
    b.ep_square = None
    if b.is_check():  # the side to move gives check already: not a position to ask about
        return None
    move = mate_in_one(b)
    return (b, move) if move is not None else None


def captured_square(board: chess.Board, move: chess.Move) -> chess.Square:
    if board.is_en_passant(move):
        return move.to_square + (-8 if board.turn == chess.WHITE else 8)
    return move.to_square


@dataclass
class Points:
    """What a move does, as clauses whose subject is the move: 'takes your pawn on g2', 'gives check'."""
    good: list[str] = field(default_factory=list)
    fork: list[str] = field(default_factory=list)  # the clauses of a double attack, when the move is one
    bad: list[str] = field(default_factory=list)
    mate: bool = False


def describe(board: chess.Board, move: chess.Move, me: chess.Color, recapture_on: chess.Square | None = None) -> Points:
    """What a move does. recapture_on: where the move before it captured, to tell a recapture from a capture."""
    mover, opp = board.turn, not board.turn
    after = board.copy(stack=False)
    after.push(move)
    p = Points()
    if after.is_checkmate():
        p.mate = True
        p.good.append("is checkmate")
        return p
    moved = board.piece_type_at(move.from_square) or chess.PAWN
    if board.is_castling(move):
        p.good.append("castles: the king gets to safety and the rook comes into play")
    captured_value = 0
    if board.is_capture(move):
        sq = captured_square(board, move)
        captured_value = VAL[board.piece_type_at(sq) or chess.PAWN]
        if recapture_on == sq:
            p.good.append(f"takes back on {chess.square_name(sq)}")
        else:
            free = not after.is_attacked_by(opp, move.to_square)
            p.good.append(f"takes {name(board, sq, me)}" + (" for free" if free else ""))
    check = "gives check" if after.is_check() else ""

    # Mate: threatened by the opponent before, allowed now, or threatened by this move
    threat = mate_threat(board)
    allows = mate_in_one(after)
    if allows is not None:
        p.bad.append(f"allows mate: {after.san(allows)}")
    elif not check and (own := mate_threat(after)) is not None:
        p.good.append(f"threatens mate with {own[0].san(own[1])}")

    # New attacks on pieces that can be won: by the moved piece, or uncovered behind it
    was_loose, now_loose = loose(board, opp), loose(after, opp)
    new = [sq for sq in now_loose if sq not in was_loose and sq != move.to_square]
    direct = [sq for sq in new if move.to_square in after.attackers(mover, sq)]
    other = [sq for sq in new if sq not in direct]
    attack = ""
    if direct:
        attack = "attacks " + join([name(after, sq, me, "undefended" if now_loose[sq] == "undefended" else "")
                                    for sq in direct])
    # A fork: two targets worth naming at once (the king counts; a pawn doesn't)
    targets = [after.piece_type_at(sq) for sq in direct] + ([chess.KING] if check else [])
    if attack and len([t for t in targets if t != chess.PAWN]) >= 2:
        p.fork = [c for c in (check, attack) if c]
    else:
        p.good += [c for c in (check, attack) if c]
    if threat is not None and allows is None:
        p.good.append(f"stops {side(opp)}'s threat of mate with {threat[0].san(threat[1])}")
    if other:
        p.good.append("opens an attack on " + join([name(after, sq, me) for sq in other]))
    pinned = [sq for sq, piece in after.piece_map().items()
              if piece.color == opp and piece.piece_type not in (chess.PAWN, chess.KING)
              and after.is_pinned(opp, sq) and not board.is_pinned(opp, sq)]
    if pinned:
        p.good.append("pins " + join([name(after, sq, me) for sq in pinned]) + " to the king")

    # The mover's own pieces: rescued, protected, or left hanging
    mine_before, mine_after = loose(board, mover), loose(after, mover)
    if move.from_square in mine_before and move.to_square not in mine_after and not board.is_capture(move):
        p.good.append(f"gets the {NAME[moved]} out of danger")
    saved = [sq for sq in mine_before if sq != move.from_square and sq not in mine_after
             and after.piece_at(sq) == board.piece_at(sq)]
    taken = captured_square(board, move) if board.is_capture(move) else None
    ended = [sq for sq in saved if taken is not None and taken in board.attackers(opp, sq)]
    guarded = [sq for sq in saved if sq not in ended and move.to_square in after.attackers(mover, sq)]
    shielded = [sq for sq in saved if sq not in ended and sq not in guarded]
    if ended:
        p.good.append("ends the attack on " + join([name(after, sq, me) for sq in ended]))
    if guarded:
        p.good.append("protects " + join([name(after, sq, me) for sq in guarded]))
    if shielded:
        p.good.append("blocks the attack on " + join([name(after, sq, me) for sq in shielded]))
    for sq, reason in mine_after.items():
        if sq in mine_before:
            continue
        if sq == move.to_square:
            if captured_value < VAL[moved]:  # taking something at least as valuable is a trade, not a blunder
                p.bad.append(f"puts the {NAME[moved]} where it can be taken"
                             + (" for free" if reason == "undefended" else f" ({reason})"))
            continue
        text = f"leaves {name(after, sq, me)} " + ("without a defender" if reason == "undefended" else reason)
        if move.from_square in board.attackers(mover, sq):
            text += f" (the {NAME[moved]} on {chess.square_name(move.from_square)} was guarding it)"
        p.bad.append(text)
    if (moved == chess.KING and not board.is_castling(move) and board.has_castling_rights(mover)
            and not after.has_castling_rights(mover)):
        p.bad.append("gives up castling")
    return p


def _does(p: Points, bad: bool = True) -> str:
    """The predicate of a sentence about a move: 'is a fork: it gives check and attacks ... at the same time',
    'attacks ..., but it leaves ...'; '' when the move does nothing concrete."""
    worse = p.bad if bad else []
    if p.fork:
        text = f"is a fork: it {join(p.fork)} at the same time"
        if p.good:
            text += f"; it also {join(p.good)}"
    elif p.good:
        text = join(p.good)
    elif worse:
        return join(worse)
    else:
        return ""
    if worse:
        text += ", but it " + join(worse)
    return text


def sentence(board: chess.Board, move: chess.Move, me: chess.Color) -> str:
    """One sentence on what the move does, starting with its SAN (no full stop), or ''."""
    does = _does(describe(board, move, me))
    return f"{board.san(move)} {does}" if does else ""


# Winning chances: 75 % is about +3 (a piece up), 58 % about +0.9
STANDINGS = [(75, "winning"), (58, "better"), (42, "about equal"), (25, "worse"), (0, "losing")]


def standing(cp: int, past: bool = False, still: bool = False) -> str:
    """The position for the player, in words (cp from the player's point of view): "you're worse",
    "you were better", "it's still about equal"."""
    w = win_pct(cp)
    word = next(word for floor, word in STANDINGS if w >= floor)
    if word == "about equal":
        return ("it was" if past else "it's") + (" still" if still else "") + " about equal"
    return ("you were" if past else "you're") + (" still" if still else "") + f" {word}"


def _names(c: Counter) -> str:
    """'a knight', 'two pawns', 'a rook and a pawn', strongest first."""
    return join([f"two {PLURAL[t]}" if c[t] == 2 else f"{c[t]} {PLURAL[t]}" if c[t] > 2 else f"a {NAME[t]}"
                 for t in sorted(c, key=lambda t: -VAL[t])])


def material_on_board(board: chess.Board, me: chess.Color) -> tuple[str, int]:
    """The material on the board, net, and the net in pawns: ("you're a knight down for two pawns", -1),
    ("you're a pawn up", 1), ('material is level', 0), ('material is even (a bishop against a knight)', 0)."""
    diff = {t: len(board.pieces(t, me)) - len(board.pieces(t, not me))
            for t in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN)}
    up = Counter({t: n for t, n in diff.items() if n > 0})
    down = Counter({t: -n for t, n in diff.items() if n < 0})
    net = sum(VAL[t] * n for t, n in up.items()) - sum(VAL[t] * n for t, n in down.items())
    if not up and not down:
        return "material is level", 0
    if net < 0:
        return f"you're {_names(down)} down" + (f" for {_names(up)}" if up else ""), net
    if net > 0:
        return f"you're {_names(up)} up" + (f" for {_names(down)}" if down else ""), net
    return f"material is even ({_names(up)} against {_names(down)})", 0


def balance(board: chess.Board, me: chess.Color) -> str:
    return material_on_board(board, me)[0]


def before_move(board: chess.Board, before_cp: int) -> str:
    """How things stood before the player's move: "You were already worse before your move (-1.9): you're a
    knight down for two pawns." When the score and the material disagree, it says which way."""
    w = win_pct(before_cp)
    text = standing(before_cp, past=True)
    if text.startswith("you were") and w < 42:
        text = "you were already" + text.removeprefix("you were")
    material, net = material_on_board(board, board.turn)
    if net <= -2 and w >= 58:
        material += ", but there's a tactic or an attack that makes up for it"
    elif net >= 2 and w <= 42:
        material += f", but {side(not board.turn)} has a tactic or an attack that makes up for it"
    return _cap(f"{text} before your move ({score_text(before_cp)}): {material}.")


def material(board: chess.Board, line: list[chess.Move], me: chess.Color) -> tuple[str, int]:
    """What the line does to the material, net of exchanges, and the net in pawns: ('you win a bishop', 3),
    ('you lose a rook and a pawn for a knight', -3), ('you get checkmated', -MATE). Follows the line for at least
    6 moves, then until the captures stop."""
    b = board.copy(stack=False)
    lost: dict[chess.Color, list[int]] = {chess.WHITE: [], chess.BLACK: []}
    played, last_capture = 0, False
    for move in line[:12]:
        if played >= 6 and not last_capture:
            break
        if not b.is_legal(move):
            break
        last_capture = b.is_capture(move)
        if last_capture:
            lost[not b.turn].append(b.piece_type_at(captured_square(b, move)) or chess.PAWN)
        b.push(move)
        played += 1
    if b.is_checkmate():
        return ("you get checkmated", -MATE) if b.turn == me else ("you checkmate", MATE)
    mine, theirs = Counter(lost[me]), Counter(lost[not me])
    common = mine & theirs
    mine, theirs = mine - common, theirs - common
    net = sum(VAL[t] * n for t, n in theirs.items()) - sum(VAL[t] * n for t, n in mine.items())
    if net > 0:
        return "you win " + _names(theirs) + (f" for {_names(mine)}" if mine else ""), net
    if net < 0:
        return "you lose " + _names(mine) + (f" for {_names(theirs)}" if theirs else ""), net
    return "", 0


def material_story(board: chess.Board, line: list[chess.Move], me: chess.Color) -> str:
    return material(board, line, me)[0]


def counted(board: chess.Board, line: list[chess.Move], cp: int) -> tuple[str, int]:
    """The material story of a line, only when the score agrees with it (a gambit pawn isn't 'lost')."""
    story, net = material(board, line, board.turn)
    w = win_pct(cp)
    if (net < 0 and w >= 40) or (net > 0 and w <= 60):
        return "", 0
    return story, net


def outcome(board: chess.Board, line: list[chess.Move], cp: int, before: int | None = None) -> str:
    """'In that line you lose a bishop (-8.8): 8. f3 Qxe3+ ...', "Afterwards you're still worse (-1.9): ...",
    'You get mated in 1: 3... d6 4. Qxf7#.' before: the score before the move, to say 'still'."""
    shown = f": {board.variation_san(line[:8])}." if line else "."
    if cp >= MATE - 1000:
        return f"You have a forced {score_text(cp)}{shown}"
    if cp <= -(MATE - 1000):
        return f"You get {score_text(cp).removeprefix('getting ')}{shown}"
    story, _ = counted(board, line, cp)
    same = before is not None and standing(before) == standing(cp)
    text = f"In that line {story}" if story else f"Afterwards {standing(cp, still=same)}"
    return f"{text} ({score_text(cp)}){shown}"


def _cap(text: str) -> str:
    """Capitalise a sentence that doesn't start with a move (SAN keeps its case: 'f3', 'exd5')."""
    return text if not text or text.split()[0][0] in "abcdefghKQRBNO" else text[0].upper() + text[1:]


def _reply(board: chess.Board, line: list[chess.Move], me: chess.Color) -> str:
    """'Black answers 8... Qxg2: it takes your pawn on g2 for free and attacks your undefended rook on h1.'"""
    after = board.copy(stack=False)
    after.push(line[0])
    if len(line) < 2 or not after.is_legal(line[1]):
        return ""
    p = describe(after, line[1], me, captured_square(board, line[0]) if board.is_capture(line[0]) else None)
    # Not 'for free' when the line takes back something as valuable right away (Nxg4 Bxd8: queens are traded)
    if len(line) > 2 and after.is_capture(line[1]):
        then = after.copy(stack=False)
        then.push(line[1])
        taken = VAL[after.piece_type_at(captured_square(after, line[1])) or chess.PAWN]
        if then.is_legal(line[2]) and then.is_capture(line[2]) and \
                VAL[then.piece_type_at(captured_square(then, line[2])) or chess.PAWN] >= taken:
            p.good = [g.removesuffix(" for free") for g in p.good]
    head = f"{side(after.turn)} answers {after.variation_san([line[1]])}"
    if p.mate:
        return head + ", checkmate."
    does = _does(p, bad=False)
    if not does:
        return head + "."
    if p.fork:
        return f"{head}, a fork: it {does.removeprefix('is a fork: it ')}."
    return f"{head}: it {does}."


def _pressure(board: chess.Board, move: chess.Move, me: chess.Color) -> str:
    """Opponent pieces that were loose before the move and still are after it: "Black's knight on e5 is still
    attacked by a pawn, and pinned to the king." """
    after = board.copy(stack=False)
    after.push(move)
    opp = not board.turn
    before, now = loose(board, opp), loose(after, opp)
    parts = []
    for sq in now:
        if sq in before and after.piece_at(sq) == board.piece_at(sq):
            text = f"{name(after, sq, me)} is still {now[sq]}"
            if after.is_pinned(opp, sq):
                text += ", and pinned to the king"
            parts.append(text)
    return _cap("; ".join(parts) + ".") if parts else ""


def _still_loose(board: chess.Board, move: chess.Move, me: chess.Color) -> list[chess.Square]:
    """The player's pieces that were already loose before the move and still are after it."""
    after = board.copy(stack=False)
    after.push(move)
    before, now = loose(board, me), loose(after, me)
    return [sq for sq in before if sq != move.from_square and sq in now]


def _got_away(board: chess.Board, line: list[chess.Move], me: chess.Color, best: chess.Move) -> list[str]:
    """The opponent piece the solution takes, when it could be won before the player's move and can't any more
    after the reply. Only the solution's capture: a loose piece can be poisoned."""
    if len(line) < 2 or not board.is_capture(best):
        return []
    b = board.copy(stack=False)
    target = captured_square(b, best)
    before = {sq: r for sq, r in loose(b, not me).items() if sq == target}
    taken = captured_square(b, line[0]) if b.is_capture(line[0]) else None
    for move in line[:2]:
        if not b.is_legal(move):
            return []
        b.push(move)
    now = loose(b, not me)
    out = []
    for sq, reason in before.items():
        if sq == taken or (sq in now and b.piece_at(sq) == board.piece_at(sq)):
            continue
        how = "was undefended" if reason == "undefended" else \
            f"could be taken by a {reason.removeprefix('attacked by a ')}"
        out.append(f"{name(board, sq, me)} {how}")
    return out


def why_miss(board: chess.Board, move: chess.Move, line: list[chess.Move], cp: int,
             best: chess.Move | None = None, before: int | None = None) -> str:
    """Why the player's move fails: what it does wrong, the opponent's answer, and what that line costs.
    line starts with the move; cp is the score after it, from the player's point of view. best: the solution,
    once it's shown, to name the capture the move let go of. before: the score before the move."""
    me = board.turn
    parts = []
    first = sentence(board, move, me)
    if first:
        parts.append(first + ".")
    already = _still_loose(board, move, me)
    if already:
        was = loose(board, me)
        parts.append("It doesn't help " + join([f"{name(board, sq, me)} ({was[sq]})" for sq in already]) + ".")
    if not parts:
        parts.append(f"{board.san(move)} makes no direct threat.")
    line = line if line and line[0] == move else [move]
    missed = _got_away(board, line, me, best) if best is not None else []
    if missed:
        parts.append(_cap(join(missed)) + f", and after {board.san(move)} that chance is gone.")
    reply = _reply(board, line, me)
    if reply:
        parts.append(reply)
    parts.append(outcome(board, line, cp, before))
    return _cap(" ".join(parts))


def _develops(board: chess.Board, move: chess.Move) -> bool:
    """A knight or bishop leaving its own back rank."""
    home = 0 if board.turn == chess.WHITE else 7
    return (board.piece_type_at(move.from_square) in (chess.KNIGHT, chess.BISHOP)
            and chess.square_rank(move.from_square) == home)


def why_move(board: chess.Board, line: list[chess.Move], cp: int, before: int | None = None) -> str:
    """Why a (good) move works: what it does, the answer, and what its line wins. line starts with the move;
    before: the score before it, to say 'still'."""
    if not line:
        return ""
    me = board.turn
    san = board.san(line[0])
    first = sentence(board, line[0], me)
    pressure = _pressure(board, line[0], me)
    if first:
        parts = [first + "."]
    elif counted(board, line, cp)[1] > 0:
        parts = [f"{san} is a quiet move; the gain comes a few moves later."]
    elif pressure:
        parts = [f"{san} is a quiet move that keeps up the pressure."]
    elif _develops(board, line[0]):
        piece = NAME[board.piece_type_at(line[0].from_square) or chess.KNIGHT]
        after = board.copy(stack=False)
        after.push(line[0])
        safe = " and leaves nothing loose" if not loose(after, me) else ""
        parts = [f"{san} develops the {piece}: there's no tactic, it brings another piece into play{safe}."]
    else:
        parts = [f"{san} is a quiet move: there's no tactic, the point is the position."]
    if pressure:
        parts.append(pressure)
    already = _still_loose(board, line[0], me)
    if already:
        was = loose(board, me)
        parts.append(_cap(join([f"{name(board, sq, me)} stays {was[sq]}" for sq in already])) + ".")
    reply = _reply(board, line, me)
    if reply:
        parts.append(reply)
    parts.append(outcome(board, line, cp, before))
    return _cap(" ".join(parts))


def why_better(board: chess.Board, best_line: list[chess.Move], best_cp: int, played_line: list[chess.Move],
               played_cp: int, before: int | None = None) -> str:
    """Why the solution beats the player's acceptable move: the solution's point, then what happens after the
    player's move instead."""
    text = why_move(board, best_line, best_cp, before)
    if played_line:
        reply = _reply(board, played_line, board.turn)
        text += f" After {board.san(played_line[0])} instead: " + (reply + " " if reply else "") \
            + outcome(board, played_line, played_cp, before)
    return text


def hint(board: chess.Board, best_line: list[chess.Move], best_cp: int, played_line: list[chess.Move],
         played_cp: int) -> str:
    """A nudge toward the solution that doesn't give it away."""
    me = board.turn
    threat = mate_threat(board)
    if threat is not None:
        return f"{side(not me)} threatens mate with {threat[0].san(threat[1])}. Find a move that stops it."
    if best_cp >= MATE - 1000:
        return "There's a forced mate here: look at every check."
    first = best_line[0] if best_line else None
    where = "Start with your checks." if first is not None and board.gives_check(first) else \
        "Look at checks, captures and threats first."
    story, net = counted(board, best_line, best_cp)
    _, played_net = counted(board, played_line, played_cp)
    if net > 0 and net - played_net >= 1:
        what = story.removeprefix("you win ") if " for " not in story else material_name(net)
        return f"There's a move here that wins {what}. {where}"
    if first is not None and board.is_capture(first) and captured_square(board, first) in loose(board, not me):
        return f"Something of {side(not me)}'s can be taken. Look at every capture."
    attacked =_still_loose(board, played_line[0], me) if played_line else list(loose(board, me))
    if attacked:
        names = [name(board, sq, me) for sq in attacked]
        return _cap(join(names)) + (" are" if len(names) > 1 else " is") + " under attack. Deal with that first."
    if played_line and describe(board, played_line[0], me).bad:
        return "Look for a move that leaves nothing of yours loose."
    return ""
