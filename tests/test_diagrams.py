"""The book page reader: finding diagrams, cutting them into squares, naming the pieces, flagging what to check.

The pages here are drawn with plain shapes for pieces (a ring is a white pawn, a disc a black one, an open square
a white king, a filled one a black king), so no font and no trained model from tools/ is needed.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import chess
import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from blunderprint import diagrams  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAPER = 235


def draw_board(page, x: int, y: int, cell: int, pieces: str = "." * 64, *, frame: int = 3):
    """A diagram with its squares' top-left corner at (x, y); returns the frame's outer corners."""
    side = 8 * cell
    cv2.rectangle(page, (x - frame, y - frame), (x + side + frame - 1, y + side + frame - 1), 0, -1)
    cv2.rectangle(page, (x, y), (x + side - 1, y + side - 1), PAPER, -1)
    for i, symbol in enumerate(pieces):
        r, c = divmod(i, 8)
        x0, y0 = x + c * cell, y + r * cell
        if (r + c) % 2:
            cv2.rectangle(page, (x0, y0), (x0 + cell - 1, y0 + cell - 1), 160, -1)
        centre, size, line = (x0 + cell // 2, y0 + cell // 2), cell // 3, max(2, cell // 10)
        if symbol in "Pp":
            cv2.circle(page, centre, size, 0 if symbol == "p" else 255, -1)
            cv2.circle(page, centre, size, 0, line)
        elif symbol in "Kk":
            corner1, corner2 = (centre[0] - size, centre[1] - size), (centre[0] + size, centre[1] + size)
            cv2.rectangle(page, corner1, corner2, 0 if symbol == "k" else 255, -1)
            cv2.rectangle(page, corner1, corner2, 0, line)
    return np.array([[x - frame, y - frame], [x + side + frame, y - frame], [x + side + frame, y + side + frame],
                     [x - frame, y + side + frame]], np.float32)


def tilt(page, corners: list, amount: float = 0.02, seed: int = 0):
    """The page as a slightly skewed photo, and where the given corners end up."""
    h, w = page.shape
    rng = np.random.default_rng(seed)
    source = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    target = (source + rng.uniform(-amount, amount, (4, 2)) * [w, h]).astype(np.float32)
    matrix = cv2.getPerspectiveTransform(source, target)
    photo = cv2.warpPerspective(page, matrix, (w, h), borderValue=PAPER)
    moved = [cv2.perspectiveTransform(c.reshape(-1, 1, 2), matrix).reshape(-1, 2) for c in corners]
    return photo, moved


def bend(page, sag: float = 0.25, squeeze: float = 0.4):
    """The page as if photographed curving away towards its right edge, the binding: what is near it looks
    narrower, and lines across the page curve down towards it."""
    h, w = page.shape
    x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    s = x / w
    source_x = (s - squeeze * s * (1 - s)) * w
    source_y = y - sag * h * s * s
    return cv2.remap(page, source_x, source_y, cv2.INTER_LINEAR, borderValue=PAPER)


def random_pieces(rng) -> str:
    return "".join(str(rng.choice(list("KkPp"))) if rng.random() < 0.35 else "." for _ in range(64))


def labelled(pieces: str) -> list[int]:
    return [diagrams.PIECES.index(s) for s in pieces]


@pytest.fixture(scope="module")
def model():
    """A network trained on 40 drawn diagrams of the four shapes, through the reader's own steps."""
    rng = np.random.default_rng(3)
    features, labels = [], []
    for _ in range(40):
        pieces = random_pieces(rng)
        cell = int(rng.integers(18, 40))
        page = np.full((8 * cell + 120, 8 * cell + 120), PAPER, np.uint8)
        draw_board(page, 60, 60, cell, pieces)
        page = cv2.GaussianBlur(page, (0, 0), rng.uniform(0.3, 1.0))
        (outline,) = diagrams.find_boards(page)
        features.append(diagrams.square_features(diagrams.board_image(page, outline)))
        labels.append(labelled(pieces))
    return diagrams.SquareModel.train(np.concatenate(features), np.concatenate(labels), hidden=64, epochs=15)


# ------------------------------------------------------------------ finding boards

def test_finds_every_diagram_on_a_tilted_page_in_reading_order():
    page = np.full((1400, 1000), PAPER, np.uint8)
    truth = [draw_board(page, 80 + col * 300, 80 + row * 300, 28) for row in range(4) for col in range(3)]
    photo, truth = tilt(page, truth)
    found = diagrams.find_boards(photo)
    assert len(found) == 12
    for outline, expected in zip(found, truth, strict=True):   # row by row, left to right
        assert outline.shape == (4, diagrams.OUTLINE_POINTS, 2)
        assert np.abs(diagrams.corners(outline) - expected).max() < 6


def test_a_framed_box_without_a_checkerboard_is_not_a_diagram():
    page = np.full((900, 900), PAPER, np.uint8)
    cv2.rectangle(page, (40, 40), (860, 860), 0, 4)          # a box around the whole page
    cv2.rectangle(page, (500, 520), (780, 800), 0, 3)        # and a small empty one, like a photo frame
    draw_board(page, 100, 100, 30)
    found = diagrams.find_boards(page)
    assert len(found) == 1
    assert np.abs(diagrams.corners(found[0])[0] - [97, 97]).max() < 4


def test_letters_touching_the_frame_dont_move_its_corners():
    page = np.full((600, 600), PAPER, np.uint8)
    expected = draw_board(page, 100, 100, 40)
    for k in range(8):   # coordinates printed against the frame's bottom and left edges
        cv2.rectangle(page, (110 + 40 * k, 423), (122 + 40 * k, 440), 0, -1)
        cv2.rectangle(page, (80, 110 + 40 * k), (97, 125 + 40 * k), 0, -1)
    (outline,) = diagrams.find_boards(page)
    assert np.abs(diagrams.corners(outline) - expected).max() < 4
    assert np.abs(outline[3][:, 0] - expected[0][0]).max() < 4   # the whole left side, not only its ends


def test_board_image_has_a8_top_left_and_leaves_the_frame_out():
    page = np.full((600, 600), PAPER, np.uint8)
    pieces = ["."] * 64
    pieces[4 * 8 + 4] = "p"   # e4: row 4 from the top (rank 4), column e
    draw_board(page, 100, 100, 40, "".join(pieces), frame=8)
    (outline,) = diagrams.find_boards(page)
    board = diagrams.board_image(page, outline).astype(np.float32)
    means = board.reshape(8, 40, 8, 40).mean(axis=(1, 3))
    light = (np.add.outer(np.arange(8), np.arange(8)) % 2) == 0
    darkest = np.unravel_index(np.argmin(np.where(light, means, 255)), means.shape)
    assert darkest == (4, 4)
    assert means[0, 0] > 200 and means[7, 7] > 200   # corner squares are paper: no frame left in them
    assert diagrams.square_at(4 * 8 + 4) == chess.E4


# ------------------------------------------------------------------ reading a page

def test_reads_a_page_square_by_square(model):
    rng = np.random.default_rng(9)
    page = np.full((900, 1300), PAPER, np.uint8)
    positions = [random_pieces(rng) for _ in range(6)]
    for n, pieces in enumerate(positions):
        draw_board(page, 60 + (n % 3) * 420, 60 + (n // 3) * 420, 40, pieces)
    photo, _ = tilt(page, [], amount=0.01)
    readings = diagrams.read_page(photo, model)
    assert ["".join(d.pieces) for d in readings] == positions


def test_reads_a_board_bent_towards_the_binding(model):
    pieces = random_pieces(np.random.default_rng(11))
    page = np.full((560, 760), PAPER, np.uint8)
    draw_board(page, 300, 100, 40, pieces)   # on the right half, where the page curves away the most
    photo = bend(page)
    (outline,) = diagrams.find_boards(photo)
    (ax, ay), (bx, by), (mx, my) = outline[0][0], outline[0][-1], outline[0][len(outline[0]) // 2]
    off_straight = abs((bx - ax) * (my - ay) - (by - ay) * (mx - ax)) / np.hypot(bx - ax, by - ay)
    assert off_straight > 3   # its top is traced as the curve it is, not as a straight line
    (reading,) = diagrams.read_page(photo, model)
    assert "".join(reading.pieces) == pieces


def test_unsure_squares_and_impossible_positions_are_shown_to_check(model):
    page = np.full((500, 500), PAPER, np.uint8)
    pieces = ["."] * 64
    pieces[0] = "p"           # a black pawn on a8 can't be
    pieces[60] = pieces[62] = "K"
    draw_board(page, 80, 80, 40, "".join(pieces))
    (reading,) = diagrams.read_page(page, model)
    assert reading.pieces == pieces
    assert 0 in reading.unsure
    assert {60, 62} & set(reading.unsure)
    assert "A pawn can't stand on a8." in reading.problems
    assert "White has 2 kings." in reading.problems
    assert "Black has no king." in reading.problems
    everything_unsure = diagrams.read_page(page, model, sure=1.01)[0]
    assert everything_unsure.unsure == list(range(64))


def test_a_dot_beside_the_top_right_corner_means_black_to_move():
    page = np.full((600, 700), PAPER, np.uint8)
    draw_board(page, 60, 100, 30)
    draw_board(page, 380, 100, 30)
    cv2.circle(page, (318, 112), 8, 0, -1)     # printed beside the first board's top-right corner
    cv2.circle(page, (638, 112), 8, 215, -1)   # beside the second only one from the back of the page, showing through
    first, second = diagrams.find_boards(page)
    assert diagrams.black_to_move(page, first)
    assert not diagrams.black_to_move(page, second)


def test_position_problems_flag_the_least_sure_of_too_many():
    pieces = ["."] * 64
    pieces[8:17] = ["P"] * 9           # nine white pawns, on a7 ... h7 and a6
    pieces[4], pieces[60] = "k", "K"
    confidence = [1.0] * 64
    confidence[12] = 0.4
    flagged, problems = diagrams.position_problems(pieces, confidence)
    assert flagged == {12}
    assert problems == ["White has 9 pawns."]


def test_board_fen_puts_white_at_the_bottom():
    pieces = ["."] * 64
    pieces[6], pieces[62] = "k", "K"   # g8 and g1
    pieces[59] = "R"                   # d1
    reading = diagrams.Diagram(np.zeros((4, 2), np.float32), pieces, [1.0] * 64)
    assert reading.board_fen() == "6k1/8/8/8/8/8/8/3R2K1"


def test_a_trained_network_survives_saving(model, tmp_path):
    path = tmp_path / "squares.npz"
    model.save(path)
    again = diagrams.SquareModel.load(path)
    features = np.random.default_rng(0).normal(size=(5, model.mean.shape[0])).astype(np.float32)
    assert np.allclose(model.probabilities(features), again.probabilities(features))


def test_photos_load_from_paths_with_umlauts(tmp_path):
    path = tmp_path / "Übungen Seite 1.png"
    ok, data = cv2.imencode(".png", np.full((20, 30), 200, np.uint8))
    assert ok
    path.write_bytes(data.tobytes())
    assert diagrams.load_image(path).shape == (20, 30, 3)
    (tmp_path / "notes.png").write_text("not a picture")
    with pytest.raises(ValueError, match="JPEG or PNG"):
        diagrams.load_image(tmp_path / "notes.png")


# ------------------------------------------------------------------ the Phase 0 report tool

def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_truth_file_lines_and_their_squares(tmp_path):
    read_pages = load_tool("read_pages")
    (tmp_path / "truth.txt").write_text(
        "# photo diagram position\npage-1.jpg 2 6k1/5ppp/8/8/8/8/1q3PPP/3R2K1 b  # from the answers\n\n"
        "page-1.jpg 3 8/8/8/8/8/8/8/K6k\n", encoding="utf-8")
    truth = read_pages.read_truth(tmp_path)
    assert truth == {("page-1.jpg", 2): read_pages.Truth("6k1/5ppp/8/8/8/8/1q3PPP/3R2K1", black_to_move=True),
                     ("page-1.jpg", 3): read_pages.Truth("8/8/8/8/8/8/8/K6k")}
    symbols = read_pages.placement_symbols(truth[("page-1.jpg", 2)].placement)
    assert symbols[6] == "k" and symbols[59] == "R" and symbols[62] == "K" and symbols.count(".") == 54
    for wrong in ("page-1.jpg 2 notaposition", "page-1.jpg 2 8/8/8/8/8/8/8/K6k black"):
        (tmp_path / "truth.txt").write_text(wrong + "\n", encoding="utf-8")
        with pytest.raises(SystemExit, match="line 1"):
            read_pages.read_truth(tmp_path)


def test_report_counts_right_wrong_and_missed(model, tmp_path):
    read_pages = load_tool("read_pages")
    page = np.full((500, 500), PAPER, np.uint8)
    pieces = "." * 6 + "k" + "." * 55 + "K" + "."
    draw_board(page, 80, 80, 40, pieces)
    cv2.imwrite(str(tmp_path / "page.png"), page)
    fen = diagrams.Diagram(np.zeros((4, 2), np.float32), list(pieces), [1.0] * 64).board_fen()
    wrong_fen = fen.replace("K", "Q")   # one square the reader can't have got right
    (tmp_path / "truth.txt").write_text(f"page.png 1 {wrong_fen}\n", encoding="utf-8")
    results = read_pages.read_all(tmp_path, model)
    summary = read_pages.write_report(results, read_pages.read_truth(tmp_path), tmp_path / "report")
    assert summary.startswith("1 photo, 1 diagram, 64 squares;")
    assert "98.44 % of squares right, 1 wrong" in summary
    assert (tmp_path / "report" / "index.html").is_file()
    assert f"page.png  1  {fen}" in (tmp_path / "report" / "readings.txt").read_text(encoding="utf-8")
