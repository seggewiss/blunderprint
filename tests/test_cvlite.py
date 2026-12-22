"""cvlite, the numpy stand-in for the OpenCV calls diagrams.py makes, checked against real OpenCV on synthetic pictures.

Integer results must match exactly; float results within the tolerances given in each test. Contours are compared
as sets of points per contour, since the order of the list (and where a contour starts) is not part of the result.
"""
from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from blunderprint import (  # noqa: E402  (after the importorskip: OpenCV is only in the dev tools)
    cvlite,
    diagrams,
)

ROOT = Path(__file__).resolve().parent.parent
STAPPEN_PHOTOS = Path.home() / "Documents" / "Stappen photos"
STAPPEN_MODEL = ROOT / "models" / "diagrams-stappen.npz"


def checkerboard_with_frame(cell: int = 14, frame: int = 4) -> np.ndarray:
    page = np.full((8 * cell + 60, 8 * cell + 60), 235, np.uint8)
    x, y = 30, 30
    cv2.rectangle(page, (x - frame, y - frame), (x + 8 * cell + frame - 1, y + 8 * cell + frame - 1), 0, -1)
    for r in range(8):
        for c in range(8):
            if (r + c) % 2:
                cv2.rectangle(page, (x + c * cell, y + r * cell), (x + (c + 1) * cell - 1, y + (r + 1) * cell - 1), 160, -1)
    return page


def text_like_blobs(seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    page = np.full((180, 260), 230, np.uint8)
    for _ in range(40):
        centre = (int(rng.integers(5, 255)), int(rng.integers(5, 175)))
        if rng.random() < 0.5:
            cv2.circle(page, centre, int(rng.integers(2, 6)), int(rng.integers(0, 60)), -1)
        else:
            cv2.rectangle(page, centre, (centre[0] + int(rng.integers(2, 9)), centre[1] + int(rng.integers(4, 12))),
                          int(rng.integers(0, 60)), -1)
    return page


def nested_with_holes() -> np.ndarray:
    page = np.full((150, 170), 255, np.uint8)
    cv2.rectangle(page, (10, 10), (160, 140), 0, -1)
    cv2.rectangle(page, (25, 25), (145, 125), 255, -1)
    cv2.rectangle(page, (40, 40), (130, 110), 0, -1)
    cv2.circle(page, (85, 75), 15, 255, -1)
    cv2.circle(page, (85, 75), 6, 0, -1)
    return page


def noisy(seed: int = 2, shape: tuple[int, int] = (97, 131)) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, shape, dtype=np.uint8)


def pictures() -> list[np.ndarray]:
    return [checkerboard_with_frame(), text_like_blobs(), nested_with_holes(), noisy()]


def max_difference(a: np.ndarray, b: np.ndarray) -> int:
    return int(np.abs(np.asarray(a, np.int64) - np.asarray(b, np.int64)).max())


def contour_sets(contours) -> list[tuple]:
    return sorted(tuple(sorted(set(map(tuple, np.asarray(c).reshape(-1, 2).tolist())))) for c in contours)


# ------------------------------------------------------------------ pictures in

def test_imdecode_reads_png_like_opencv_and_refuses_junk():
    picture = cv2.cvtColor(text_like_blobs(), cv2.COLOR_GRAY2BGR)
    ok, data = cv2.imencode(".png", picture)
    assert ok
    decoded = cvlite.imdecode(data.ravel(), cvlite.IMREAD_COLOR)
    assert decoded is not None and np.array_equal(decoded, cv2.imdecode(data, cv2.IMREAD_COLOR))
    assert cvlite.imdecode(np.frombuffer(b"not a picture", np.uint8), cvlite.IMREAD_COLOR) is None


def test_imdecode_applies_exif_orientation_like_opencv():
    from PIL import Image

    rows = np.arange(40 * 30, dtype=np.uint16).reshape(40, 30) % 256
    image = Image.fromarray(rows.astype(np.uint8)).convert("RGB")
    exif = image.getexif()
    exif[0x0112] = 6   # rotated 90 degrees clockwise when shown
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", exif=exif.tobytes())
    data = np.frombuffer(buffer.getvalue(), np.uint8)
    ours = cvlite.imdecode(data, cvlite.IMREAD_COLOR)
    assert ours is not None and np.array_equal(ours, cv2.imdecode(data, cv2.IMREAD_COLOR))
    assert ours.shape[:2] == (30, 40)


def test_cvtcolor_grey_is_opencv_fixed_point():
    picture = np.random.default_rng(4).integers(0, 256, (61, 47, 3), dtype=np.uint8)
    assert np.array_equal(cvlite.cvtColor(picture, cvlite.COLOR_BGR2GRAY), cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY))


# ------------------------------------------------------------------ resizing

@pytest.mark.parametrize("size", [(40, 53), (97, 131), (200, 17), (300, 320), (7, 9)])
def test_resize_area_to_a_size_is_within_one_grey_level(size):
    for picture in pictures():
        ours = cvlite.resize(picture, size, interpolation=cvlite.INTER_AREA)
        theirs = cv2.resize(picture, size, interpolation=cv2.INTER_AREA)
        assert ours.shape == theirs.shape
        assert max_difference(ours, theirs) <= 1


@pytest.mark.parametrize("scale", [0.37, 0.5, 0.81, 1.7, 2.0])
def test_resize_area_by_a_factor_is_within_one_grey_level(scale):
    picture = checkerboard_with_frame()
    ours = cvlite.resize(picture, None, fx=scale, fy=scale, interpolation=cvlite.INTER_AREA)
    theirs = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    assert ours.shape == theirs.shape
    assert max_difference(ours, theirs) <= 1


# ------------------------------------------------------------------ thresholds, morphology, sums

@pytest.mark.parametrize("block", [15, 21, 33])
def test_adaptive_threshold_is_exact(block):
    for picture in pictures():
        ours = cvlite.adaptiveThreshold(picture, 255, cvlite.ADAPTIVE_THRESH_MEAN_C, cvlite.THRESH_BINARY_INV, block, 10)
        theirs = cv2.adaptiveThreshold(picture, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, 10)
        assert np.array_equal(ours, theirs)


def test_close_and_dilate_are_exact():
    kernel = np.ones((3, 3), np.uint8)
    for picture in pictures():
        ink = (picture < 128).astype(np.uint8) * 255
        assert np.array_equal(cvlite.morphologyEx(ink, cvlite.MORPH_CLOSE, kernel),
                              cv2.morphologyEx(ink, cv2.MORPH_CLOSE, kernel))
        assert np.array_equal(cvlite.dilate(picture, np.ones((5, 3), np.uint8)),
                              cv2.dilate(picture, np.ones((5, 3), np.uint8)))
    assert np.array_equal(cvlite.getStructuringElement(cvlite.MORPH_RECT, (4, 6)),
                          cv2.getStructuringElement(cv2.MORPH_RECT, (4, 6)))


def test_integral_is_exact_for_whole_numbers_and_close_for_floats():
    for picture in pictures():
        assert np.array_equal(cvlite.integral(picture), cv2.integral(picture))
    floats = np.random.default_rng(5).uniform(0, 255, (50, 60)).astype(np.float32)
    assert np.allclose(cvlite.integral(floats), cv2.integral(floats), rtol=1e-9, atol=1e-6)


def test_gaussian_blur_is_within_one_grey_level():
    for picture in pictures():
        for sigma in (0.4, 1.3, 3.0):
            ours = cvlite.GaussianBlur(picture, (0, 0), sigma)
            theirs = cv2.GaussianBlur(picture, (0, 0), sigma)
            assert max_difference(ours, theirs) <= 1
    picture = noisy()
    assert max_difference(cvlite.GaussianBlur(picture, (5, 5), 0), cv2.GaussianBlur(picture, (5, 5), 0)) <= 1


def test_remap_linear_with_replicated_border_is_within_one_grey_level():
    picture = text_like_blobs()
    rng = np.random.default_rng(6)
    map_x = rng.uniform(-5, picture.shape[1] + 5, (120, 140)).astype(np.float32)
    map_y = rng.uniform(-5, picture.shape[0] + 5, (120, 140)).astype(np.float32)
    ours = cvlite.remap(picture, map_x, map_y, cvlite.INTER_LINEAR, borderMode=cvlite.BORDER_REPLICATE)
    theirs = cv2.remap(picture, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    assert max_difference(ours, theirs) <= 1


# ------------------------------------------------------------------ geometry

def test_perspective_matrix_and_points_agree_within_1e_4():
    rng = np.random.default_rng(7)
    source = np.array([[0, 0], [200, 5], [190, 150], [4, 140]], np.float32)
    target = (source + rng.uniform(-12, 12, (4, 2))).astype(np.float32)
    ours = cvlite.getPerspectiveTransform(source, target)
    theirs = cv2.getPerspectiveTransform(source, target)
    assert np.abs(ours - theirs).max() < 1e-4
    points = rng.uniform(0, 200, (30, 1, 2)).astype(np.float32)
    moved_ours = cvlite.perspectiveTransform(points, theirs)
    moved_theirs = cv2.perspectiveTransform(points, theirs)
    assert moved_ours.shape == moved_theirs.shape
    assert np.abs(moved_ours - moved_theirs).max() < 1e-4


def test_convex_hull_and_areas_agree():
    contours, _ = cv2.findContours(checkerboard_with_frame(), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    for contour in contours:
        hull_ours = cvlite.convexHull(contour)
        hull_theirs = cv2.convexHull(contour)
        assert set(map(tuple, hull_ours.reshape(-1, 2).tolist())) == set(map(tuple, hull_theirs.reshape(-1, 2).tolist()))
        assert cvlite.contourArea(hull_ours) == pytest.approx(cv2.contourArea(hull_theirs), abs=1e-6)
        assert cvlite.contourArea(contour) == pytest.approx(cv2.contourArea(contour), abs=1e-6)
        assert cvlite.arcLength(hull_ours, True) == pytest.approx(cv2.arcLength(hull_theirs, True), abs=1e-6)


def test_approx_poly_dp_keeps_the_same_corners_for_a_frame():
    contours, _ = cv2.findContours(checkerboard_with_frame(), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    outer = max(contours, key=cv2.contourArea)
    hull = cv2.convexHull(outer)
    epsilon = 0.04 * cv2.arcLength(hull, True)
    ours = cvlite.approxPolyDP(hull, epsilon, True)
    theirs = cv2.approxPolyDP(hull, epsilon, True)
    assert len(ours) == len(theirs) == 4
    assert contour_sets([ours]) == contour_sets([theirs])


def test_point_polygon_test_is_exact_on_a_grid():
    contour = cv2.findContours(nested_with_holes(), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0][0]
    for x in range(-3, 175, 2):
        for y in range(-3, 155, 3):
            assert cvlite.pointPolygonTest(contour, (float(x), float(y)), False) == \
                cv2.pointPolygonTest(contour, (float(x), float(y)), False)


# ------------------------------------------------------------------ outlines and components

@pytest.mark.parametrize("make", [checkerboard_with_frame, text_like_blobs, nested_with_holes])
def test_find_contours_gives_the_same_point_sets(make):
    ink = (make() < 128).astype(np.uint8) * 255
    ours, _ = cvlite.findContours(ink, cvlite.RETR_LIST, cvlite.CHAIN_APPROX_NONE)
    theirs, _ = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    assert len(ours) == len(theirs)
    assert all(c.dtype == np.int32 and c.shape[1:] == (1, 2) for c in ours)
    assert contour_sets(ours) == contour_sets(theirs)


def test_find_contours_on_noise_gives_the_same_point_sets():
    ink = (noisy(8, (60, 70)) > 200).astype(np.uint8)
    ours, _ = cvlite.findContours(ink, cvlite.RETR_LIST, cvlite.CHAIN_APPROX_NONE)
    theirs, _ = cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    assert contour_sets(ours) == contour_sets(theirs)


def test_connected_components_with_stats_are_exact():
    for picture in pictures():
        ink = (picture < 128).astype(np.uint8)
        count, labels, stats, centroids = cvlite.connectedComponentsWithStats(ink)
        count_cv, labels_cv, stats_cv, centroids_cv = cv2.connectedComponentsWithStats(ink)
        assert count == count_cv
        assert np.array_equal(labels, labels_cv)
        assert np.array_equal(stats, stats_cv)
        assert np.allclose(centroids, centroids_cv, atol=1e-9)


# ------------------------------------------------------------------ the reader, with and without OpenCV

@pytest.mark.skipif(not (STAPPEN_PHOTOS.is_dir() and STAPPEN_MODEL.is_file()),
                    reason="needs the Stappen page photos folder and models/diagrams-stappen.npz")
def test_stappen_pages_read_the_same_fens_through_cvlite(monkeypatch):
    model = diagrams.SquareModel.load(STAPPEN_MODEL)
    photos = sorted(p for p in STAPPEN_PHOTOS.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    assert photos

    def fens(path: Path) -> list[str]:
        return [d.board_fen() for d in diagrams.read_page(diagrams.load_image(path), model)]

    through_cvlite = {p.name: fens(p) for p in photos}
    monkeypatch.setattr(diagrams, "cv2", cv2)   # the same reader, with real OpenCV for every call
    through_opencv = {p.name: fens(p) for p in photos}
    assert through_cvlite == through_opencv
