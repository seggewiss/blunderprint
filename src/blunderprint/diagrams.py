"""Reading chess diagrams from a photographed book page.

A page photo goes in; out come its diagrams in reading order, each as a placement of pieces with how sure the
reader is of every square. The steps:

1. find_boards: every diagram's outline (a nearly square frame with a checkerboard inside), traced side by side,
   so a page bending towards the binding bends the outline with it;
2. board_image: the board inside the frame, unbent to a square, its lighting evened out;
3. square_features: per square, a gradient histogram (HOG), a small thumbnail and whether it is a dark square;
4. SquareModel: a small neural network that names each square's piece. tools/train_diagrams.py trains it on
   diagrams drawn from many piece sets, put through the same steps as a photo;
5. read_page: all of it, plus the squares to check: the unsure ones and those that make the position impossible.

Boards are read with White at the bottom, as books print them. The module needs the optional `books` extra
(numpy and Pillow, no OpenCV); nothing in the desktop app imports it.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import chess
import numpy as np

from . import cvlite as cv2

PIECES = ".PNBRQKpnbrqk"   # a class number is an index into this; "." is an empty square
SURE = 0.97                # a square the network gives less than this is shown to you to check (on Stappen
                           # pages: about one square per diagram, and every wrong one among them)

WORK_SIDE = 2000           # pages are searched for boards at this size (long side, pixels)
INK_C = 10                 # how much darker than its surroundings a pixel must be to count as ink
CLOSE_PX = 3               # gaps in a line up to about this wide are closed before outlines are traced
MIN_BOARD_AREA = 0.004     # of the page: anything smaller is a figure or a letter, not a diagram
SCAN = 0.12                # of a board's side: how far out and in from a rough edge its frame is looked for
OUTLINE_POINTS = 32        # each side of an outline is traced in this many stretches and kept as this many points
MAX_BEND = 0.08            # of a side: a page bends a board's side at most this far from straight
UNBENT_PX = 400            # a board is unbent to this size, the frame's line found ...
FRAME_BAND = 0.08          # ... within this much of the side from each edge, and cut off;
BOARD_PX = 320             # then the board is scaled to 8 x 40 px squares
SQUARE_PX = 32             # each square is described at this size
SQUARE_MARGIN = 0.06       # of a square, left out at each side so grid lines and neighbours don't leak in
UNIT = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32)
BENDS = np.linspace(-0.4, 0.4, 33)   # how unevenly a curved page may spread the squares (see _squares)


# ------------------------------------------------------------------ pictures in, boards out

def load_image(path: str | Path) -> np.ndarray:
    """A photo as a BGR array. np.fromfile keeps paths with umlauts working on Windows."""
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"{Path(path).name} isn't a picture this reader can open. Use JPEG or PNG.")
    return np.asarray(image)


def find_boards(image: np.ndarray) -> list[np.ndarray]:
    """Every diagram on the page as its outline, the outer edge of its frame, in the image's pixels: an array of
    four sides (top, right, bottom, left) of OUTLINE_POINTS points each, top and bottom running left to right, the
    left and right sides top to bottom, neighbouring sides sharing their corner. Sides may bend with the page.
    In reading order: row by row from the top, left to right within a row."""
    gray = _gray(image)
    scale = min(1.0, WORK_SIDE / max(gray.shape[:2]))
    small = gray if scale == 1.0 else np.asarray(cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA))
    block = max(15, (min(small.shape[:2]) // 40) | 1)
    ink = cv2.adaptiveThreshold(small, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, INK_C)
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((CLOSE_PX, CLOSE_PX), np.uint8))
    # Every point of each outline, not only where it turns: _outline lets the points along each side vote.
    contours, _ = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    smallest = small.shape[0] * small.shape[1] * MIN_BOARD_AREA
    candidates: list[tuple[float, np.ndarray]] = []
    for contour in contours:
        area = float(cv2.contourArea(cv2.convexHull(contour)))
        if area >= smallest and (quad := _quad(np.asarray(contour))) is not None:
            candidates.append((area, _outline(np.asarray(contour), quad)))
    candidates.sort(key=lambda c: -c[0])
    boards: list[np.ndarray] = []
    for _, outline in candidates:   # biggest first, so a frame's outer edge wins over its inner edge
        cx, cy = outline.reshape(-1, 2).mean(axis=0)
        if any(cv2.pointPolygonTest(polygon(b), (float(cx), float(cy)), False) >= 0 for b in boards):
            continue
        if _looks_like_board(_unbend(small, outline, 200)):
            boards.append(outline)
    if boards:
        biggest = max(float(cv2.contourArea(polygon(b))) for b in boards)
        boards = [b for b in boards if cv2.contourArea(polygon(b)) >= biggest * 0.3]
    return [b / scale for b in _reading_order(boards)]


def corners(outline: np.ndarray) -> np.ndarray:
    """An outline's corners: top-left, top-right, bottom-right, bottom-left."""
    return np.array([outline[0][0], outline[0][-1], outline[2][-1], outline[2][0]], np.float32)


def polygon(outline: np.ndarray) -> np.ndarray:
    """An outline as one closed polygon, clockwise from the top-left corner."""
    top, right, bottom, left = outline
    return np.concatenate([top, right[1:], bottom[::-1][1:], left[::-1][1:-1]]).astype(np.float32)


def board_image(image: np.ndarray, outline: np.ndarray) -> np.ndarray:
    """The board inside `outline`'s frame: unbent, evenly lit, BOARD_PX square, a8 at the top left."""
    squares, _ = _squares(_flatten(_unbend(_gray(image), outline, UNBENT_PX)))
    return np.asarray(cv2.resize(squares, (BOARD_PX, BOARD_PX), interpolation=cv2.INTER_AREA))


def square_features(board: np.ndarray) -> np.ndarray:
    """One row per square, a8, b8 ... h1: what the network sees of it."""
    cell = board.shape[0] / 8
    margin = cell * SQUARE_MARGIN
    squares = []
    for i in range(64):
        r, c = divmod(i, 8)
        y0, y1 = round(r * cell + margin), round((r + 1) * cell - margin)
        x0, x1 = round(c * cell + margin), round((c + 1) * cell - margin)
        squares.append(cv2.resize(board[y0:y1, x0:x1], (SQUARE_PX, SQUARE_PX), interpolation=cv2.INTER_AREA))
    pixels = np.asarray(squares, np.float32) / 255
    thumbs = pixels.reshape(64, 8, SQUARE_PX // 8, 8, SQUARE_PX // 8).mean(axis=(2, 4)).reshape(64, 64)
    dark = (np.add.outer(np.arange(8), np.arange(8)) % 2).reshape(64, 1).astype(np.float32)
    return np.concatenate([_hog(pixels), thumbs, dark], axis=1).astype(np.float32)


# ------------------------------------------------------------------ the network

@dataclass
class SquareModel:
    """A one-hidden-layer network over square_features: standardise, ReLU, softmax over PIECES."""

    mean: np.ndarray
    scale: np.ndarray
    w1: np.ndarray
    b1: np.ndarray
    w2: np.ndarray
    b2: np.ndarray

    def probabilities(self, features: np.ndarray) -> np.ndarray:
        hidden = np.maximum(((features - self.mean) * self.scale) @ self.w1 + self.b1, 0)
        return _softmax(hidden @ self.w2 + self.b2)

    def predict(self, features: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Each square's class number and the network's probability for it."""
        p = self.probabilities(features)
        best = p.argmax(axis=1)
        return best, p[np.arange(len(best)), best]

    @classmethod
    def train(cls, features: np.ndarray, labels: np.ndarray, *, hidden: int = 128, epochs: int = 20,
              seed: int = 0, progress: Callable[[int, float], None] | None = None) -> SquareModel:
        """Adam on mini-batches of the softmax loss. `progress(epoch, loss)` is told after each epoch."""
        rng = np.random.default_rng(seed)
        x = features.astype(np.float32)
        y = labels.astype(np.int64)
        mean = x.mean(axis=0)
        scale = (1.0 / np.maximum(x.std(axis=0), 1e-3)).astype(np.float32)
        x = (x - mean) * scale
        n, d = x.shape
        k = len(PIECES)
        params = [rng.normal(0, np.sqrt(2 / d), (d, hidden)).astype(np.float32), np.zeros(hidden, np.float32),
                  rng.normal(0, np.sqrt(1 / hidden), (hidden, k)).astype(np.float32), np.zeros(k, np.float32)]
        moment = [np.zeros_like(p) for p in params]
        velocity = [np.zeros_like(p) for p in params]
        batch, rate, decay, step = 256, 2e-3, 1e-4, 0
        for epoch in range(epochs):
            order = rng.permutation(n)
            total = 0.0
            for start in range(0, n, batch):
                idx = order[start:start + batch]
                xb, yb = x[idx], y[idx]
                w1, b1, w2, b2 = params
                pre = xb @ w1 + b1
                h = np.maximum(pre, 0)
                p = _softmax(h @ w2 + b2)
                total += float(-np.log(p[np.arange(len(yb)), yb] + 1e-9).sum())
                g = p
                g[np.arange(len(yb)), yb] -= 1
                g /= len(yb)
                gh = g @ w2.T
                gh[pre <= 0] = 0
                grads = [xb.T @ gh + decay * w1, gh.sum(axis=0), h.T @ g + decay * w2, g.sum(axis=0)]
                step += 1
                lr = rate * 0.5 * (1 + np.cos(np.pi * epoch / epochs))
                for i, grad in enumerate(grads):
                    moment[i] = 0.9 * moment[i] + 0.1 * grad
                    velocity[i] = 0.999 * velocity[i] + 0.001 * grad * grad
                    m_hat = moment[i] / (1 - 0.9 ** step)
                    v_hat = velocity[i] / (1 - 0.999 ** step)
                    params[i] = (params[i] - lr * m_hat / (np.sqrt(v_hat) + 1e-8)).astype(np.float32)
            if progress:
                progress(epoch + 1, total / n)
        return cls(mean.astype(np.float32), scale, *params)

    def save(self, path: str | Path) -> None:
        np.savez_compressed(path, mean=self.mean, scale=self.scale, w1=self.w1, b1=self.b1, w2=self.w2, b2=self.b2,
                            pieces=np.array(PIECES))

    @classmethod
    def load(cls, path: str | Path) -> SquareModel:
        with np.load(path) as f:
            if str(f["pieces"]) != PIECES:
                raise ValueError(f"{Path(path).name} was trained for other piece classes. Train it again.")
            return cls(f["mean"], f["scale"], f["w1"], f["b1"], f["w2"], f["b2"])


# ------------------------------------------------------------------ a page, read

@dataclass
class Diagram:
    outline: np.ndarray        # on the page, as find_boards gives it
    pieces: list[str]          # 64 symbols from PIECES, a8, b8 ... h1
    confidence: list[float]    # the network's probability for each
    unsure: list[int] = field(default_factory=list)     # squares (same numbering) to show you
    problems: list[str] = field(default_factory=list)   # why the position can't be right, in words
    black_to_move: bool = False   # a dot printed beside the top-right corner, as Stappen's books mark it

    def board_fen(self) -> str:
        board = chess.BaseBoard(None)
        for i, symbol in enumerate(self.pieces):
            if symbol != ".":
                board.set_piece_at(square_at(i), chess.Piece.from_symbol(symbol))
        return board.board_fen()


def read_page(image: np.ndarray, model: SquareModel, sure: float = SURE) -> list[Diagram]:
    diagrams = []
    gray = _gray(image)  # once per page: everything below reads only the grey picture (slow on a phone's 12 MP)
    for outline in find_boards(gray):
        best, confidence = model.predict(square_features(board_image(gray, outline)))
        pieces = [PIECES[int(b)] for b in best]
        conf = [float(c) for c in confidence]
        impossible, problems = position_problems(pieces, conf)
        unsure = sorted({i for i, c in enumerate(conf) if c < sure} | impossible)
        diagrams.append(Diagram(outline, pieces, conf, unsure, problems, black_to_move(gray, outline)))
    return diagrams


def black_to_move(image: np.ndarray, outline: np.ndarray) -> bool:
    """Whether a filled dot is printed just right of the board's top-right corner: Black to move, in Stappen's
    books (and others). Only ink counts: a dot printed on the back of the page that shows through is too faint."""
    gray = _gray(image)
    tl, tr, br, _ = corners(outline)
    side = float(np.linalg.norm(tr - tl) + np.linalg.norm(br - tr)) / 2
    x0, x1 = round(tr[0] + 0.01 * side), round(tr[0] + 0.2 * side)
    y0, y1 = round(tr[1] - 0.12 * side), round(tr[1] + 0.15 * side)
    x0, y0 = max(x0, 0), max(y0, 0)
    region = gray[y0:y1, x0:x1]
    if region.size == 0:
        return False
    paper = float(np.percentile(region, 90))
    ink = (region < paper * 0.5).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink)
    for x, y, w, h, area in stats[1:count]:
        if not (0.03 * side) ** 2 <= area <= (0.12 * side) ** 2 or not 0.35 <= w / h <= 2.5:
            continue
        if area >= 0.6 * w * h and x > 0 and y > 0 and x + w < region.shape[1] and y + h < region.shape[0]:
            return True   # round or oval (a page curving away squeezes it), filled, clear of the edges
    return False


def square_at(i: int) -> chess.Square:
    """Square number i (0 = a8, 1 = b8 ... 63 = h1) as a python-chess square."""
    return chess.square(i % 8, 7 - i // 8)


def position_problems(pieces: list[str], confidence: list[float]) -> tuple[set[int], list[str]]:
    """Squares that make the position impossible, and what is wrong, in words.

    Where a side has too many of something, the least sure of them are the ones shown."""
    flagged: set[int] = set()
    problems: list[str] = []
    for i, symbol in enumerate(pieces):
        if symbol in "Pp" and i // 8 in (0, 7):
            flagged.add(i)
            problems.append(f"A pawn can't stand on {chess.square_name(square_at(i))}.")
    for colour, king, pawn, name in (("white", "K", "P", "White"), ("black", "k", "p", "Black")):
        mine = [i for i, s in enumerate(pieces) if s != "." and s.isupper() == (colour == "white")]
        for symbol, limit, words in ((king, 1, "kings"), (pawn, 8, "pawns"), (None, 16, "pieces")):
            found = [i for i in mine if symbol is None or pieces[i] == symbol]
            if len(found) > limit:
                found.sort(key=lambda i: confidence[i])
                flagged.update(found[:len(found) - limit])
                problems.append(f"{name} has {len(found)} {words}.")
        if not any(pieces[i] == king for i in mine):
            problems.append(f"{name} has no king.")
    return flagged, problems


# ------------------------------------------------------------------ helpers

def _gray(image: np.ndarray) -> np.ndarray:
    return np.asarray(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)) if image.ndim == 3 else image


def _softmax(z: np.ndarray) -> np.ndarray:
    e = np.exp(z - z.max(axis=1, keepdims=True))
    return e / e.sum(axis=1, keepdims=True)


def _hog(pixels: np.ndarray, cell: int = 8, bins: int = 9) -> np.ndarray:
    """Histograms of oriented gradients for a stack of square pictures (n, size, size), the classic recipe:
    unsigned directions in `bins` bins per `cell` x `cell` cell, blocks of 2 x 2 cells normalised (L2-Hys)."""
    n, size, _ = pixels.shape
    gx = np.zeros_like(pixels)
    gy = np.zeros_like(pixels)
    gx[:, :, 1:-1] = pixels[:, :, 2:] - pixels[:, :, :-2]
    gy[:, 1:-1, :] = pixels[:, 2:, :] - pixels[:, :-2, :]
    magnitude = np.hypot(gx, gy)
    position = (np.degrees(np.arctan2(gy, gx)) % 180) / (180 / bins) - 0.5
    low = np.floor(position)
    upper = position - low
    votes = np.zeros(pixels.shape + (bins,), np.float32)
    np.put_along_axis(votes, (low.astype(np.int64) % bins)[..., None], (magnitude * (1 - upper))[..., None], axis=-1)
    np.put_along_axis(votes, ((low.astype(np.int64) + 1) % bins)[..., None], (magnitude * upper)[..., None], axis=-1)
    k = size // cell
    cells = votes.reshape(n, k, cell, k, cell, bins).sum(axis=(2, 4))
    blocks = []
    for by in range(k - 1):
        for bx in range(k - 1):
            v = cells[:, by:by + 2, bx:bx + 2, :].reshape(n, -1)
            v = v / np.sqrt((v * v).sum(axis=1, keepdims=True) + 1e-6)
            v = np.minimum(v, 0.2)
            blocks.append(v / np.sqrt((v * v).sum(axis=1, keepdims=True) + 1e-6))
    return np.concatenate(blocks, axis=1)


def _order(points: np.ndarray) -> np.ndarray:
    """Four corners as top-left, top-right, bottom-right, bottom-left (for boards turned less than 45 degrees)."""
    s = points.sum(axis=1)
    d = points[:, 1] - points[:, 0]
    return np.array([points[np.argmin(s)], points[np.argmin(d)], points[np.argmax(s)], points[np.argmax(d)]],
                    np.float32)


def _sides(quad: np.ndarray) -> list[float]:
    return [float(np.linalg.norm(quad[i] - quad[(i + 1) % 4])) for i in range(4)]


def _quad(contour: np.ndarray) -> np.ndarray | None:
    """The four corners of a contour whose outline is a nearly square quadrilateral, or None.

    The convex hull is judged, not the contour itself: a frame broken by shadow or a curved page is still a
    board's outline. A page bending towards the binding bends the edges too; then the hull's four outermost points
    are the corners. Whether there's a board inside is _looks_like_board's question."""
    hull = cv2.convexHull(contour)
    approx = np.asarray(cv2.approxPolyDP(hull, 0.04 * cv2.arcLength(hull, True), True))
    points = approx if len(approx) == 4 else hull
    quad = _order(points.reshape(-1, 2).astype(np.float32))
    top, right, bottom, left = _sides(quad)
    if min(top, right, bottom, left) < 8 or not 0.8 <= (top + bottom) / (left + right) <= 1.25:
        return None
    if cv2.contourArea(quad) < 0.85 * cv2.contourArea(hull):
        return None
    return quad


def _outline(contour: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """The outer edge of the frame that `contour` traces, side by side (as find_boards gives it).

    The rough `quad` is mapped onto a unit square. Per side, the contour's outermost point at each pixel along it
    is a vote for where the edge runs; the gentle curve (a parabola) that most votes lie on is the side, so letters
    or marks touching the frame and gaps in it are outvoted. Corners are where neighbouring sides meet. A side
    without a clear curve stays the quad's straight side."""
    to_unit = cv2.getPerspectiveTransform(quad, UNIT)
    points = cv2.perspectiveTransform(contour.reshape(-1, 1, 2).astype(np.float32), to_unit).reshape(-1, 2)
    side = max(float(np.mean(_sides(quad))), 1.0)
    tolerance, stretches = 2.0 / side, max(OUTLINE_POINTS, round(side))   # two pixels; one vote per pixel
    curves = []   # per side, a parabola: across = f(along)
    for across_axis, edge in ((1, 0.0), (0, 1.0), (1, 1.0), (0, 0.0)):   # top, right, bottom, left
        along, across = points[:, 1 - across_axis], points[:, across_axis]
        near = (np.abs(across - edge) < SCAN) & (along >= 0) & (along < 1)
        along, across = along[near], across[near]
        stretch = (along * stretches).astype(int)
        order = np.lexsort((-(across if edge else -across), stretch))   # per stretch, the outermost first
        first = order[np.r_[True, np.diff(stretch[order]) != 0]] if len(order) else order
        curve = _parabola(np.stack([along[first], across[first]], axis=1), tolerance, stretches)
        curves.append(np.array([0.0, 0.0, edge]) if curve is None else curve)
    top, right, bottom, left = curves

    def meet(row: np.ndarray, column: np.ndarray, start: tuple[float, float]) -> np.ndarray:
        x, y = start   # the point on both: y = row(x) and x = column(y)
        for _ in range(8):
            x = float(np.polyval(column, y))
            y = float(np.polyval(row, x))
        return np.array([x, y])

    tl, tr = meet(top, left, (0, 0)), meet(top, right, (1, 0))
    br, bl = meet(bottom, right, (1, 1)), meet(bottom, left, (0, 1))
    if np.abs(np.array([tl, tr, br, bl]) - UNIT).max() > SCAN:
        return _straight(quad)
    unit = np.empty((4, OUTLINE_POINTS, 2), np.float32)
    for i, (row, start, end) in enumerate(((top, tl, tr), (bottom, bl, br))):
        x = np.linspace(start[0], end[0], OUTLINE_POINTS)
        unit[2 * i] = np.stack([x, np.polyval(row, x)], axis=1)
    for i, (column, start, end) in enumerate(((right, tr, br), (left, tl, bl))):
        y = np.linspace(start[1], end[1], OUTLINE_POINTS)
        unit[2 * i + 1] = np.stack([np.polyval(column, y), y], axis=1)
    for side, (first, last) in zip(unit, ((tl, tr), (tr, br), (bl, br), (tl, bl)), strict=True):
        side[0], side[-1] = first, last   # neighbouring sides share their corners exactly
    back = np.linalg.inv(to_unit)
    return cv2.perspectiveTransform(unit.reshape(-1, 1, 2), back).reshape(4, OUTLINE_POINTS, 2).astype(np.float32)


def _parabola(votes: np.ndarray, tolerance: float, stretches: int) -> np.ndarray | None:
    """The parabola (coefficients, highest power first) through the most votes (along, across), within
    `tolerance`, refitted to those; None if it doesn't carry a third of the side's stretches or bends more than a
    page does."""
    n, enough = len(votes), stretches // 3
    if n < enough:
        return None
    x, y = votes[:, 0].astype(np.float64), votes[:, 1].astype(np.float64)
    picks = np.random.default_rng(0).integers(0, n, size=(300, 3))
    xs, ys = x[picks], y[picks]
    spread = np.sort(xs, axis=1)
    usable = (np.diff(spread, axis=1).min(axis=1) > 0.15)   # three points well apart pin down a parabola
    if not usable.any():
        return None
    systems = np.stack([xs[usable] ** 2, xs[usable], np.ones_like(xs[usable])], axis=-1)
    tries = np.linalg.solve(systems, ys[usable][..., None])[..., 0]
    misses = np.abs(tries[:, :1] * x ** 2 + tries[:, 1:2] * x + tries[:, 2:3] - y)
    inliers = misses[np.argmax((misses < tolerance).sum(axis=1))] < tolerance
    curve = tries[0]
    for _ in range(2):   # refit to the votes the best try carries, then to those the refit carries
        if inliers.sum() < enough:
            return None
        curve = np.polyfit(x[inliers], y[inliers], 2)
        inliers = np.abs(np.polyval(curve, x) - y) < tolerance
    if abs(curve[0]) / 4 > MAX_BEND:   # how far the middle of the side leaves the straight line between its ends
        return None
    return curve


def _straight(quad: np.ndarray) -> np.ndarray:
    """A quadrilateral as an outline with straight sides."""
    t = np.linspace(0, 1, OUTLINE_POINTS, dtype=np.float32)[:, None]
    tl, tr, br, bl = quad
    return np.stack([tl + t * (tr - tl), tr + t * (br - tr), bl + t * (br - bl), tl + t * (bl - tl)]).astype(np.float32)


def _length(points: np.ndarray) -> float:
    return float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())


def _unbend(gray: np.ndarray, outline: np.ndarray, side: int) -> np.ndarray:
    """The board inside `outline` as a square image of `side` pixels, its sides straightened. A perspective
    transform puts the corners in place; the bending left over is spread evenly between opposite sides (a Coons
    patch). Sampled at the board's own size, then scaled, so fine hatching is averaged rather than skipped."""
    work = max(side, 8, round(max(_length(s) for s in outline)))
    to_unit = cv2.getPerspectiveTransform(corners(outline), UNIT)
    unit = cv2.perspectiveTransform(outline.reshape(-1, 1, 2).astype(np.float32), to_unit)
    top, right, bottom, left = unit.reshape(4, -1, 2).astype(np.float64)
    t = (np.arange(work) + 0.5) / work
    y_top, y_bottom = np.interp(t, top[:, 0], top[:, 1]), np.interp(t, bottom[:, 0], bottom[:, 1])
    x_left, x_right = np.interp(t, left[:, 1], left[:, 0]), np.interp(t, right[:, 1], right[:, 0])
    u, v = t[None, :], t[:, None]
    x = (1 - u) * x_left[:, None] + u * x_right[:, None]
    y = (1 - v) * y_top[None, :] + v * y_bottom[None, :]
    grid = np.stack([x, y], axis=-1).reshape(-1, 1, 2).astype(np.float32)
    page = cv2.perspectiveTransform(grid, np.linalg.inv(to_unit)).reshape(work, work, 2)
    unbent = cv2.remap(gray, page[..., 0], page[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if work > side:
        unbent = cv2.resize(unbent, (side, side), interpolation=cv2.INTER_AREA)
    return np.asarray(unbent)


def _flatten(gray: np.ndarray) -> np.ndarray:
    """Divide out the light: the paper's brightness, taken from the brightest pixels within a bit more than a
    square, becomes white everywhere."""
    k = (gray.shape[0] // 6) | 1
    paper = cv2.dilate(gray, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    paper = cv2.GaussianBlur(paper, (0, 0), k / 4)
    flat = gray.astype(np.float32) * 255 / np.maximum(paper.astype(np.float32), 1)
    return np.clip(flat, 0, 255).astype(np.uint8)


def _inside_frame(flat: np.ndarray) -> tuple[int, int, int, int]:
    """Where the squares are in an unbent board, its outline at the image's edges: top, bottom, left, right
    (bottom and right exclusive). From each edge inward, the frame's line (the first row or column nearly as full
    of ink as the fullest near that edge) is passed through its thickness, and a second line just inside it (a
    double frame) too. Without a clear line, the squares start at the edge."""
    n = flat.shape[0]
    ink = flat < 128
    band = max(4, round(n * FRAME_BAND))

    def inner(profile: np.ndarray) -> int:
        strongest = float(profile[:band].max())
        if strongest < 0.5:
            return 0
        line = int(np.nonzero(profile[:band] >= 0.8 * strongest)[0][0])
        strength = float(profile[line])
        edge = line
        while edge + 1 < band and profile[edge + 1] > 0.5 * strength:
            edge += 1
        for k in range(edge + 1, min(band, edge + 1 + max(2, round(0.04 * n)))):
            if profile[k] > 0.8:
                edge = k
                while edge + 1 < band and profile[edge + 1] > 0.5 * strength:
                    edge += 1
                break
        return edge + 1

    rows, cols = ink.mean(axis=1), ink.mean(axis=0)
    return inner(rows), n - inner(rows[::-1]), inner(cols), n - inner(cols[::-1])


def _squares(flat: np.ndarray) -> tuple[np.ndarray, float]:
    """The squares of an unbent, evenly lit board: the inside of its frame, with every square made the same size,
    and how much lighter its light squares are than its dark ones (typically on a 0-255 scale).

    Where the page curves away towards the binding, the squares on that side look narrower. Per axis, square k
    of 8 is taken to start at g(k/8) of the side, g(s) = s + bend * s * (1 - s); the bends chosen are those under
    which the light and dark squares differ most."""
    top, bottom, left, right = _inside_frame(flat)
    inner = np.ascontiguousarray(flat[top:bottom, left:right])
    height, width = inner.shape[:2]
    total = cv2.integral(inner.astype(np.float32))
    dark = (np.add.outer(np.arange(8), np.arange(8)) % 2) == 1
    edges = np.arange(9) / 8

    def spread(bend: float, size: int) -> np.ndarray:
        return np.round((edges + bend * edges * (1 - edges)) * size).astype(int)

    def contrast(bend_x: float, bend_y: float) -> float:
        xs, ys = spread(bend_x, width), spread(bend_y, height)
        y0, y1, x0, x1 = ys[:-1, None], ys[1:, None], xs[None, :-1], xs[None, 1:]
        sums = total[y1, x1] - total[y0, x1] - total[y1, x0] + total[y0, x0]
        means = sums / np.maximum((y1 - y0) * (x1 - x0), 1)
        return float(np.median(means[~dark]) - np.median(means[dark]))   # medians, so pieces count less

    def best(scores: list[float]) -> int:   # of the near-best, the bend closest to none
        top_score = max(scores)
        near = [i for i, s in enumerate(scores) if s >= top_score - 0.005 * abs(top_score)]
        return min(near, key=lambda i: abs(float(BENDS[i])))

    bend_x = bend_y = 0.0
    for _ in range(2):
        bend_x = float(BENDS[best([contrast(b, bend_y) for b in BENDS])])
        bend_y = float(BENDS[best([contrast(bend_x, b) for b in BENDS])])
    score = contrast(bend_x, bend_y)
    if bend_x == bend_y == 0.0:
        return inner, score
    s_x, s_y = (np.arange(width) + 0.5) / width, (np.arange(height) + 0.5) / height
    map_x = np.broadcast_to((s_x + bend_x * s_x * (1 - s_x)) * width - 0.5, (height, width)).astype(np.float32)
    map_y = np.broadcast_to(((s_y + bend_y * s_y * (1 - s_y)) * height - 0.5)[:, None], (height, width)).astype(np.float32)
    return np.asarray(cv2.remap(inner, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)), score


def _looks_like_board(unbent: np.ndarray) -> bool:
    """A checkerboard inside: the dark squares are darker than the light ones."""
    return _squares(_flatten(unbent))[1] > 6


def _reading_order(boards: list[np.ndarray]) -> list[np.ndarray]:
    def ys(b: np.ndarray) -> np.ndarray:
        return b.reshape(-1, 2)[:, 1]

    rows: list[list[np.ndarray]] = []
    for board in sorted(boards, key=lambda b: float(ys(b).mean())):
        height = float(ys(board).max() - ys(board).min())
        if rows and abs(float(ys(board).mean()) - float(ys(rows[-1][0]).mean())) < height / 2:
            rows[-1].append(board)
        else:
            rows.append([board])
    return [b for row in rows for b in sorted(row, key=lambda b: float(b.reshape(-1, 2)[:, 0].mean()))]
