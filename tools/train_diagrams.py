"""Train the square reader (src/blunderprint/diagrams.py) on diagrams drawn from many piece sets.

    python tools/train_diagrams.py [--out models/diagrams.npz] [--boards 150] [--pages PHOTOS] [--hold-out]
                                   [--sheet sheet.png]

Piece sets: python-chess's own (cburnett), the chess symbols of Segoe UI Symbol, and every ChessBase diagram font
installed on this PC (DiagramTT Habsburg, Crystals, Fritz, Oldstyle, Smooth, USCF). The fonts are only read to
draw training pictures; neither they nor the trained model go into the repo (models/ is ignored).

Every training diagram goes through what a photographed page does: drawn with a frame, coordinates and text nearby,
and on thin paper the diagram printed on the back showing through, then shrunk, tilted, unevenly lit, blurred and
JPEG-compressed, and found, straightened and cut by the reader itself.
--pages adds the squares of your own photographed pages, as checked in the folder's truth.txt (see
tools/read_pages.py), counted PAGE_WEIGHT times: a book prints every diagram in one piece set, so a page or two
teaches the reader that book. --hold-out first trains once per piece set with that set left out and reports how the
reader does on a set it has never seen, the situation with a new book. --sheet saves training pictures to look at.
"""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.svg
import cv2
import numpy as np
from PySide6.QtCore import QByteArray, QPointF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import read_pages
from blunderprint import diagrams
from blunderprint.diagrams import PIECES

PAGE_WEIGHT = 5               # each square of your own checked pages counts this many times
CELL = 64                    # squares are drawn this big, then shrunk to what a photo gives
FONT_DIRS = [Path(r"C:\Windows\Fonts"), Path.home() / "AppData/Local/Microsoft/Windows/Fonts"]
DIAGRAM_TT = "KQRLNPkqrlnp"   # the ChessBase diagram fonts' letters for KQRBNP kqrbnp ("L" is the bishop)
UNICODE = "♔♕♖♗♘♙♚♛♜♝♞♟"
SYMBOLS = "KQRBNPkqrbnp"
WEIGHTS = {"P": 3, "p": 3, "N": 1.5, "n": 1.5, "B": 1.5, "b": 1.5, "R": 1.5, "r": 1.5, "Q": 1, "q": 1, "K": 1, "k": 1}


@dataclass
class PieceSet:
    name: str
    ink: dict[str, np.ndarray]    # symbol -> how dark each pixel is, 0..1, CELL square
    body: dict[str, np.ndarray]   # symbol -> the area the piece covers; paper inside it stays white
    dark: np.ndarray | None       # the set's own dark-square pattern (ink), if it has one


# ------------------------------------------------------------------ piece sets

def _alpha(image: QImage) -> np.ndarray:
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    data = np.frombuffer(image.constBits(), np.uint8, count=image.sizeInBytes())
    return data.reshape(image.height(), image.bytesPerLine() // 4, 4)[:, :image.width()].astype(np.float32) / 255


def _body(ink: np.ndarray) -> np.ndarray:
    """The piece's silhouette: its ink with the holes inside filled."""
    solid = cv2.dilate((ink > 0.3).astype(np.uint8), np.ones((3, 3), np.uint8))
    outside = np.zeros((solid.shape[0] + 2, solid.shape[1] + 2), np.uint8)
    flood = solid.copy()
    cv2.floodFill(flood, outside, (0, 0), 1)
    body = (solid | (flood == 0)).astype(np.float32)
    return np.maximum(cv2.GaussianBlur(body, (0, 0), 0.8), ink)


def _glyphs(family: str, chars: str, *, square: str | None) -> dict[str, np.ndarray]:
    """Each character as ink, CELL square. With `square`, that glyph's box is the board square (diagram fonts);
    without, each character is centred and scaled to fill most of the square (symbol fonts)."""
    size = 4 * CELL
    font = QFont(family)
    font.setPixelSize(size)
    metrics = QFontMetricsF(font)
    width, height = int(size * 1.6), int(metrics.ascent() + metrics.descent()) + 4

    def render(ch: str) -> np.ndarray:
        image = QImage(width, height, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(font)
        painter.setPen(QColor("black"))
        painter.drawText(QPointF(size * 0.2, metrics.ascent() + 2), ch)
        painter.end()
        return _alpha(image)[:, :, 3]

    out: dict[str, np.ndarray] = {}
    if square is not None:
        rendered = {ch: render(ch) for ch in chars}
        ys, xs = np.nonzero(rendered[square] > 0.2)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        ys, xs = np.nonzero(np.max([rendered[ch] for ch in chars if ch != square], axis=0) > 0.2)
        slack = 0.05 * (y1 - y0)
        if ys.min() < y0 - slack or ys.max() >= y1 + slack or xs.min() < x0 - slack or xs.max() >= x1 + slack:
            # The font's square glyph isn't its board square (Smooth draws a cross): frame all pieces instead.
            cy, cx = (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2
            half = max(ys.max() - ys.min(), xs.max() - xs.min()) * 0.55
            y0, y1, x0, x1 = round(cy - half), round(cy + half), round(cx - half), round(cx + half)
            rendered.pop(square)
        for ch, ink in rendered.items():
            pad = max(0, -y0, -x0, y1 - ink.shape[0], x1 - ink.shape[1])
            crop = np.pad(ink, pad)[y0 + pad:y1 + pad, x0 + pad:x1 + pad]
            out[ch] = cv2.resize(crop, (CELL, CELL), interpolation=cv2.INTER_AREA)
        return out
    for ch in chars:
        ink = render(ch)
        ys, xs = np.nonzero(ink > 0.2)
        crop = ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        fit = 0.84 * CELL / max(crop.shape)
        crop = cv2.resize(crop, (max(1, round(crop.shape[1] * fit)), max(1, round(crop.shape[0] * fit))),
                          interpolation=cv2.INTER_AREA)
        cell = np.zeros((CELL, CELL), np.float32)
        top, left = (CELL - crop.shape[0]) // 2, (CELL - crop.shape[1]) // 2
        cell[top:top + crop.shape[0], left:left + crop.shape[1]] = crop
        out[ch] = cell
    return out


def _cburnett() -> PieceSet:
    ink, body = {}, {}
    for symbol in SYMBOLS:
        svg = chess.svg.piece(chess.Piece.from_symbol(symbol))
        image = QImage(CELL * 4, CELL * 4, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        QSvgRenderer(QByteArray(svg.encode())).render(painter)
        painter.end()
        rgba = cv2.resize(_alpha(image), (CELL, CELL), interpolation=cv2.INTER_AREA)
        luminance = rgba[:, :, :3].mean(axis=2)
        body[symbol] = rgba[:, :, 3]
        ink[symbol] = rgba[:, :, 3] * (1 - luminance)
    return PieceSet("cburnett", ink, body, None)


def piece_sets() -> list[PieceSet]:
    sets = [_cburnett()]
    families: dict[str, Path] = {}
    for folder in FONT_DIRS:
        for path in sorted(folder.glob("*")):
            if path.suffix.lower() in (".ttf", ".otf") and (path.name.startswith("DiaTT") or path.name == "seguisym.ttf"):
                font_id = QFontDatabase.addApplicationFont(str(path))
                for family in QFontDatabase.applicationFontFamilies(font_id):
                    families.setdefault(family, path)
    for family in sorted(families):
        if family.startswith("DiagramTT"):
            glyphs = _glyphs(family, DIAGRAM_TT + "+", square="+")
            ink = {s: glyphs[c] for s, c in zip(SYMBOLS, DIAGRAM_TT, strict=True)}
            sets.append(PieceSet(family.removeprefix("DiagramTT"), ink, {s: _body(i) for s, i in ink.items()},
                                 glyphs.get("+")))
        elif family == "Segoe UI Symbol":
            glyphs = _glyphs(family, UNICODE, square=None)
            ink = {s: glyphs[c] for s, c in zip(SYMBOLS, UNICODE, strict=True)}
            sets.append(PieceSet("Segoe", ink, {s: _body(i) for s, i in ink.items()}, None))
    return sets


# ------------------------------------------------------------------ drawing and photographing a diagram

def random_placement(rng: np.random.Generator) -> str:
    symbols, weights = list(WEIGHTS), np.array(list(WEIGHTS.values()))
    density = rng.uniform(0.1, 0.6)
    return "".join(str(rng.choice(symbols, p=weights / weights.sum())) if rng.random() < density else "."
                   for _ in range(64))


def _hatch(size: int, rng: np.random.Generator) -> np.ndarray:
    spacing, width = rng.uniform(3.0, 7.0), rng.uniform(0.8, 2.2)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    t = (xx + yy if rng.random() < 0.7 else xx - yy) / np.sqrt(2)
    distance = np.abs((t / spacing) % 1 - 0.5) * spacing
    return np.clip(width / 2 + 0.5 - distance, 0, 1)


def draw_page(placement: str, pieces: PieceSet, rng: np.random.Generator) -> np.ndarray:
    """A diagram on a bit of page: 1 is paper, 0 is ink."""
    framed = _framed_board(placement, pieces, rng)
    margin = int(rng.integers(CELL, 2 * CELL))
    page = np.pad(framed, margin, constant_values=1)
    if rng.random() < 0.5:
        page = _show_through(page, margin, pieces, rng)
    text = np.zeros(page.shape, np.uint8)   # OpenCV writes text on 8-bit pictures only
    inner = margin + (framed.shape[0] - 8 * CELL) // 2
    if rng.random() < 0.6:    # coordinates along the left and the bottom
        scale = rng.uniform(0.8, 1.4)
        for k in range(8):
            cv2.putText(text, str(8 - k), (margin - 42, inner + k * CELL + CELL // 2 + 10),
                        cv2.FONT_HERSHEY_SIMPLEX, scale, 255, 2, cv2.LINE_AA)
            cv2.putText(text, "abcdefgh"[k], (inner + k * CELL + CELL // 2 - 10, margin + framed.shape[0] + 34),
                        cv2.FONT_HERSHEY_SIMPLEX, scale, 255, 2, cv2.LINE_AA)
    if rng.random() < 0.7:    # the exercise number above the board
        cv2.putText(text, str(rng.integers(1, 13)), (margin, margin - 16), cv2.FONT_HERSHEY_DUPLEX, 1.4, 255, 2,
                    cv2.LINE_AA)
    return np.minimum(page, 1 - text.astype(np.float32) / 255)


def _show_through(page: np.ndarray, margin: int, pieces: PieceSet, rng: np.random.Generator) -> np.ndarray:
    """Thin paper: the diagram printed on the back of the page shows through, mirrored, faint and soft, about
    where this one is (books print both sides of a sheet in the same grid)."""
    back = _framed_board(random_placement(rng), pieces, rng)[:, ::-1]
    ghost = np.ones_like(page)
    shift = rng.integers(-CELL // 2, CELL // 2 + 1, size=2)
    y0, x0 = np.clip(margin + shift, 0, np.array(page.shape) - 1)
    h, w = min(back.shape[0], page.shape[0] - y0), min(back.shape[1], page.shape[1] - x0)
    ghost[y0:y0 + h, x0:x0 + w] = back[:h, :w]
    ghost = cv2.GaussianBlur(ghost, (0, 0), rng.uniform(1.0, 4.0))
    return page * (1 - rng.uniform(0.04, 0.2) * (1 - ghost))


def _framed_board(placement: str, pieces: PieceSet, rng: np.random.Generator) -> np.ndarray:
    """The board with its pieces, in a frame: 1 is paper, 0 is ink."""
    side = 8 * CELL
    styles = ["hatch", "hatch", "grey"] + (["font", "font"] if pieces.dark is not None else [])
    style = styles[rng.integers(len(styles))]
    if style == "hatch":
        dark_ink = _hatch(side, rng)
    elif style == "grey":
        dark_ink = np.full((side, side), rng.uniform(0.12, 0.45), np.float32)
    else:
        assert pieces.dark is not None
        # The fonts' hatching is hairline-thin: drawn at photo size it all but disappears, unlike print.
        weight = rng.uniform(0.18, 0.35) / max(float(pieces.dark.mean()), 1e-3)
        dark_ink = np.tile(np.clip(pieces.dark * weight, 0, 1), (8, 8))
    board = np.ones((side, side), np.float32)
    for i, symbol in enumerate(placement):
        r, c = divmod(i, 8)
        ys, xs = slice(r * CELL, (r + 1) * CELL), slice(c * CELL, (c + 1) * CELL)
        paper = 1 - dark_ink[ys, xs] if (r + c) % 2 else np.ones((CELL, CELL), np.float32)
        if symbol != ".":
            body, ink = pieces.body[symbol], pieces.ink[symbol]
            paper = (paper * (1 - body) + body) * (1 - ink)
        board[ys, xs] = paper

    frame = int(rng.integers(2, 12))
    framed = np.pad(board, frame, constant_values=0)
    if rng.random() < 0.25:   # a double frame: a thin line, a gap, the thick one
        gap = int(rng.integers(3, 8))
        framed = np.pad(np.pad(framed, gap, constant_values=1), 2, constant_values=0)
    return framed


def photograph(page: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """What a phone makes of it: smaller, tilted, unevenly lit, soft, noisy, JPEG."""
    shrink = rng.uniform(14, 50) / CELL
    image = cv2.resize(page, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
    h, w = image.shape
    corners = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    angle = np.deg2rad(rng.uniform(-4, 4))
    rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]], np.float32)
    moved = (corners - [w / 2, h / 2]) @ rotation.T + [w / 2, h / 2]
    moved += rng.uniform(-0.03, 0.03, (4, 2)).astype(np.float32) * min(h, w)
    image = cv2.warpPerspective(image, cv2.getPerspectiveTransform(corners, moved.astype(np.float32)), (w, h),
                                borderMode=cv2.BORDER_CONSTANT, borderValue=1.0)
    ink_level = rng.uniform(0.0, 0.25)
    image = ink_level + (1 - ink_level) * image
    direction = rng.uniform(0, 2 * np.pi)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ramp = (xx * np.cos(direction) + yy * np.sin(direction)) / max(h, w)
    ramp = (ramp - ramp.min()) / max(float(np.ptp(ramp)), 1e-6)
    image = image * (1 - rng.uniform(0, 0.35) * ramp) * rng.uniform(0.7, 1.0)
    sigma = rng.uniform(0, 1.2)
    if sigma > 0.2:
        image = cv2.GaussianBlur(image, (0, 0), sigma)
    image = image + rng.normal(0, rng.uniform(0, 0.03), image.shape)
    pixels = np.clip(image * 255, 0, 255).astype(np.uint8)
    _, jpeg = cv2.imencode(".jpg", pixels, [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(40, 95))])
    return np.asarray(cv2.imdecode(jpeg, cv2.IMREAD_GRAYSCALE))


def samples(pieces: PieceSet, boards: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, int]:
    """Features and labels of `boards` diagrams' squares, and how many diagrams the reader didn't find."""
    features, labels, missed = [], [], 0
    for _ in range(boards):
        placement = random_placement(rng)
        photo = photograph(draw_page(placement, pieces, rng), rng)
        found = diagrams.find_boards(photo)
        if len(found) != 1:
            missed += 1
            continue
        features.append(diagrams.square_features(diagrams.board_image(photo, found[0])))
        labels.append([PIECES.index(s) for s in placement])
    if not features:
        return np.zeros((0, 1), np.float32), np.zeros(0, np.int64), missed
    return np.concatenate(features), np.concatenate(labels).astype(np.int64), missed


def page_samples(folder: Path) -> tuple[np.ndarray, np.ndarray]:
    """Features and labels of the diagrams on your photos that truth.txt gives the position of."""
    truth = read_pages.read_truth(folder)
    features, labels = [], []
    for path in read_pages.photos(folder):
        image = diagrams.load_image(path)
        for number, outline in enumerate(diagrams.find_boards(image), 1):
            expected = truth.get((path.name, number))
            if expected is not None:
                features.append(diagrams.square_features(diagrams.board_image(image, outline)))
                labels.append([PIECES.index(s) for s in read_pages.placement_symbols(expected.placement)])
    if not features:
        raise SystemExit(f"No diagram in {folder} has a line in its truth.txt.")
    return np.concatenate(features), np.concatenate(labels).astype(np.int64)


# ------------------------------------------------------------------ training and reporting

def report(model: diagrams.SquareModel, x: np.ndarray, y: np.ndarray, sure: float) -> str:
    best, confidence = model.predict(x)
    wrong = best != y
    flagged = confidence < sure
    missed = int((wrong & ~flagged).sum())
    return (f"{100 * (1 - wrong.mean()):.2f} % right, {int(wrong.sum())} wrong of {len(y)}, "
            f"{100 * flagged.mean():.1f} % shown to check, {missed} wrong but not shown")


def save_sheet(sets: list[PieceSet], path: Path, rng: np.random.Generator) -> None:
    tiles = []
    for pieces in sets:
        photo = photograph(draw_page(random_placement(rng), pieces, rng), rng)
        tiles.append(cv2.resize(photo, (360, 360), interpolation=cv2.INTER_AREA))
    while len(tiles) % 4:
        tiles.append(np.full((360, 360), 255, np.uint8))
    rows = [np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]
    cv2.imwrite(str(path), np.vstack(rows))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path("models/diagrams.npz"))
    parser.add_argument("--boards", type=int, default=150, help="training diagrams per piece set")
    parser.add_argument("--pages", type=Path, help="a folder of your page photos with a truth.txt to learn from")
    parser.add_argument("--hold-out", action="store_true", help="also test on each piece set left out of training")
    parser.add_argument("--sheet", type=Path, help="save a picture of training diagrams here")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])  # noqa: F841  (Qt draws the fonts)
    rng = np.random.default_rng(args.seed)
    sets = piece_sets()
    print("Piece sets:", ", ".join(s.name for s in sets))
    if args.sheet:
        save_sheet(sets, args.sheet, rng)
        print(f"Training pictures: {args.sheet}")

    started = time.monotonic()
    data = []
    for pieces in sets:
        x, y, missed = samples(pieces, args.boards, rng)
        data.append((pieces.name, x, y))
        print(f"  {pieces.name}: {len(y) // 64} diagrams read, {missed} not found")
    print(f"Drawn and cut in {time.monotonic() - started:.0f} s")
    if args.pages:
        x, y = page_samples(args.pages)
        data.append(("your pages", np.repeat(x, PAGE_WEIGHT, axis=0), np.repeat(y, PAGE_WEIGHT)))
        print(f"  your pages: {len(y) // 64} checked diagrams, each counted {PAGE_WEIGHT} times")

    if args.hold_out:
        print("Each piece set left out of training, then read:")
        for name, x_test, y_test in data:
            x = np.concatenate([d[1] for d in data if d[0] != name])
            y = np.concatenate([d[2] for d in data if d[0] != name])
            model = diagrams.SquareModel.train(x, y)
            print(f"  {name}: {report(model, x_test, y_test, diagrams.SURE)}")

    x = np.concatenate([d[1] for d in data])
    y = np.concatenate([d[2] for d in data])
    order = rng.permutation(len(y))
    check = order[: len(y) // 10]
    model = diagrams.SquareModel.train(x[order[len(y) // 10:]], y[order[len(y) // 10:]],
                                       progress=lambda e, loss: print(f"  epoch {e}: loss {loss:.4f}"))
    print(f"Unseen diagrams of the same sets: {report(model, x[check], y[check], diagrams.SURE)}")
    model = diagrams.SquareModel.train(x, y)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    model.save(args.out)
    print(f"Saved {args.out} ({args.out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
