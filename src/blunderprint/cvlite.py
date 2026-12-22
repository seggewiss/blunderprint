"""The few OpenCV calls the book reader makes, written with numpy (and Pillow, only to decode pictures).

OpenCV isn't on Android (Chaquopy ships numpy and Pillow), so diagrams.py imports this module as `cv2`:
`from . import cvlite as cv2`. Only the argument forms diagrams.py uses are supported; anything else raises
NotImplementedError rather than guessing.

The results are meant to be OpenCV's own, not only close to them: the reader must find the same boards and read the
same pieces with either. So each function follows OpenCV's arithmetic for 8-bit pictures (checked against 5.1): its
fixed-point weights and rounding (grey conversion, resizing, Gaussian blur), its float32 steps (remapping, areas,
lengths, the point in polygon test) and its algorithms where the answer depends on them (the order of convex hull
points, polygon simplification, the numbering of components). Loops are in Python only where the algorithm needs
them (contour tracing, labelling, hulls); everything else is vectorised.
"""
from __future__ import annotations

import functools
import io
import math
from fractions import Fraction

import numpy as np
from PIL import Image, ImageOps

# the constants diagrams.py uses, with OpenCV's values
IMREAD_COLOR = 1
COLOR_BGR2GRAY = 6
INTER_LINEAR = 1
INTER_AREA = 3
ADAPTIVE_THRESH_MEAN_C = 0
THRESH_BINARY_INV = 1
MORPH_RECT = 0
MORPH_CLOSE = 3
RETR_LIST = 1
CHAIN_APPROX_NONE = 1
BORDER_CONSTANT = 0
BORDER_REPLICATE = 1
BORDER_REFLECT_101 = 4

_DBL_EPSILON = float(np.finfo(np.float64).eps)
_FLT_EPSILON = float(np.finfo(np.float32).eps)


def _round(value: float) -> int:
    """cvRound: to the nearest whole number, halves to even."""
    return int(np.rint(value))


def _to_uint8(values: np.ndarray) -> np.ndarray:
    return np.clip(values, 0, 255).astype(np.uint8)


def _need_uint8(src: np.ndarray, what: str) -> np.ndarray:
    picture = np.asarray(src)
    if picture.dtype != np.uint8:
        raise NotImplementedError(f"{what} is only available here for 8-bit pictures")
    return picture


# ------------------------------------------------------------------ pictures

def imdecode(buf: np.ndarray, flags: int = IMREAD_COLOR) -> np.ndarray | None:
    """The picture in `buf` (the file's bytes as a uint8 array) as a BGR array, turned upright by its EXIF
    orientation the way OpenCV does it. None if the bytes aren't a picture. Only colour is returned."""
    if flags != IMREAD_COLOR:
        raise NotImplementedError("only IMREAD_COLOR is available here")
    try:
        with Image.open(io.BytesIO(np.asarray(buf, np.uint8).tobytes())) as opened:
            upright = ImageOps.exif_transpose(opened)
            rgb = np.asarray((opened if upright is None else upright).convert("RGB"))
    except (OSError, ValueError):
        return None
    return np.ascontiguousarray(rgb[:, :, ::-1])


def cvtColor(src: np.ndarray, code: int) -> np.ndarray:
    """A BGR picture as grey: 0.299 R + 0.587 G + 0.114 B in OpenCV's 15-bit fixed point, rounded."""
    if code != COLOR_BGR2GRAY:
        raise NotImplementedError("only BGR to grey is available here")
    pixels = _need_uint8(src, "cvtColor")
    if pixels.ndim != 3 or pixels.shape[2] != 3:
        raise ValueError("BGR to grey needs a picture with three channels")
    height, width = pixels.shape[:2]
    grey = np.empty((height, width), np.uint8)
    step = max(1, (1 << 16) // max(width, 1))   # a few rows at a time: about three times faster, in the cache
    for top in range(0, height, step):
        rows = pixels[top:top + step]
        total = np.multiply(rows[..., 0], np.uint32(3735), dtype=np.uint32)
        total += np.multiply(rows[..., 1], np.uint32(19235), dtype=np.uint32)
        total += np.multiply(rows[..., 2], np.uint32(9798), dtype=np.uint32)
        total += np.uint32(1 << 14)
        total >>= np.uint32(15)
        grey[top:top + step] = total
    return grey


# ------------------------------------------------------------------ resizing

def resize(src: np.ndarray, dsize=None, dst=None, fx: float = 0.0, fy: float = 0.0,
           interpolation: int = INTER_LINEAR) -> np.ndarray:
    """The picture at `dsize` (width, height), or scaled by fx and fy when dsize is None, as OpenCV does it:

    - INTER_AREA, shrinking by whole numbers: the mean of each block;
    - INTER_AREA, shrinking otherwise: each output pixel the mean of the input it covers, edge pixels weighted by
      how much of them it covers (float32, as OpenCV adds them up);
    - INTER_AREA growing along either axis, and INTER_LINEAR: straight-line interpolation in 11-bit fixed point.

    With fx and fy, OpenCV maps pixels by the factors themselves, not by the rounded size; so does this."""
    if interpolation not in (INTER_LINEAR, INTER_AREA):
        raise NotImplementedError("only INTER_LINEAR and INTER_AREA are available here")
    picture = _need_uint8(src, "resize")
    height, width = picture.shape[:2]
    if dsize is None or int(dsize[0]) * int(dsize[1]) == 0:
        if fx <= 0 or fy <= 0:
            raise ValueError("give dsize or both fx and fy")
        out_w, out_h = _round(width * fx), _round(height * fy)
        inv_x, inv_y = float(fx), float(fy)
    else:
        out_w, out_h = int(dsize[0]), int(dsize[1])
        inv_x, inv_y = out_w / width, out_h / height
    if out_w <= 0 or out_h <= 0:
        raise ValueError("the size comes out empty")
    if (out_w, out_h) == (width, height):
        return picture.copy()
    scale_x, scale_y = 1.0 / inv_x, 1.0 / inv_y
    whole_x, whole_y = _round(scale_x), _round(scale_y)
    whole = abs(scale_x - whole_x) < _DBL_EPSILON and abs(scale_y - whole_y) < _DBL_EPSILON
    if interpolation == INTER_LINEAR and whole and whole_x == whole_y == 2:
        interpolation = INTER_AREA   # OpenCV's shortcut: halving is the same either way
    if interpolation == INTER_AREA and scale_x >= 1 and scale_y >= 1:
        if whole:
            return _area_whole(picture, out_w, out_h, whole_x, whole_y)
        return _area(picture, out_w, out_h, scale_x, scale_y)
    return _linear(picture, out_w, out_h, inv_x, inv_y, interpolation == INTER_AREA)


def _area_whole(picture: np.ndarray, out_w: int, out_h: int, step_x: int, step_y: int) -> np.ndarray:
    """INTER_AREA by whole factors (OpenCV's resizeAreaFast): block means. Halving rounds (sum + 2) >> 2; other
    factors multiply by the float 1 / area. Blocks cut off by the picture's edge average what's there."""
    height, width = picture.shape[:2]
    rest = picture.shape[2:]
    tall, wide = out_h * step_y, out_w * step_x
    work = np.zeros((tall, wide) + rest, np.int32)
    keep_h, keep_w = min(height, tall), min(width, wide)
    work[:keep_h, :keep_w] = picture[:keep_h, :keep_w]
    sums = work.reshape((out_h, step_y, out_w, step_x) + rest).sum(axis=(1, 3))
    rows = np.clip(height - np.arange(out_h) * step_y, 0, step_y)
    cols = np.clip(width - np.arange(out_w) * step_x, 0, step_x)
    count = np.outer(rows, cols)
    full = count == step_x * step_y
    if rest:
        count, full = count[..., None], full[..., None]
    if step_x == step_y == 2:
        whole = (sums + 2) >> 2
    else:
        whole = np.rint(sums.astype(np.float32) * np.float32(1.0 / (step_x * step_y)))
    with np.errstate(divide="ignore", invalid="ignore"):
        part = np.rint(sums.astype(np.float32) / np.maximum(count, 1).astype(np.float32))
    part = np.where(count > 0, part, 0)
    return _to_uint8(np.where(full, whole, part))


@functools.lru_cache(maxsize=64)
def _area_taps(n_in: int, n_out: int, scale: float) -> tuple[np.ndarray, np.ndarray]:
    """OpenCV's computeResizeAreaTab along one axis: for each output pixel, the input pixels it covers (as indices,
    one row per output pixel) and their float32 weights; unused slots weigh 0. Kept for reuse (the reader shrinks
    64 squares of nearly the same size per board), so read-only."""
    d = np.arange(n_out, dtype=np.float64)
    start = d * scale
    stop = start + scale
    cell = np.minimum(scale, n_in - start)
    first_whole = np.ceil(start).astype(np.intp)
    last = np.minimum(np.floor(stop).astype(np.intp), n_in - 1)
    first_whole = np.minimum(first_whole, last)
    head = (first_whole - start) > 1e-3
    tail = (stop - last) > 1e-3
    wholes = last - first_whole
    slots = int((head.astype(int) + wholes + tail.astype(int)).max())
    j = np.arange(slots)[None, :]
    h = head.astype(np.intp)[:, None]
    index = first_whole[:, None] - h + j
    with np.errstate(divide="ignore", invalid="ignore"):
        head_w = ((first_whole - start) / cell)[:, None]
        whole_w = (1.0 / cell)[:, None]
        tail_w = (np.minimum(np.minimum(stop - last, 1.0), cell) / cell)[:, None]
    weights = np.where(j < h, head_w,
                       np.where(j < h + wholes[:, None], whole_w,
                                np.where((j == h + wholes[:, None]) & tail[:, None], tail_w, 0.0)))
    index, weights = np.clip(index, 0, n_in - 1), weights.astype(np.float32)
    index.flags.writeable = weights.flags.writeable = False
    return index, weights


def _area(picture: np.ndarray, out_w: int, out_h: int, scale_x: float, scale_y: float) -> np.ndarray:
    """INTER_AREA by other factors (OpenCV's resizeArea): float32 sums, along rows first, in OpenCV's order."""
    height, width = picture.shape[:2]
    index_x, weight_x = _area_taps(width, out_w, scale_x)
    index_y, weight_y = _area_taps(height, out_h, scale_y)
    values = picture.astype(np.float32)
    extra = (1,) * (picture.ndim - 2)
    rows = None
    for k in range(index_x.shape[1]):
        term = np.take(values, index_x[:, k], axis=1) * weight_x[:, k].reshape((1, -1) + extra)
        rows = term if rows is None else rows + term
    assert rows is not None
    out = None
    for k in range(index_y.shape[1]):
        term = np.take(rows, index_y[:, k], axis=0) * weight_y[:, k].reshape((-1, 1) + extra)
        out = term if out is None else out + term
    assert out is not None
    return _to_uint8(np.rint(out))


def _linear_taps(n_in: int, n_out: int, inv_scale: float, area: bool, clamp: bool
                 ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For straight-line interpolation along one axis: each output pixel's two input pixels and their 11-bit
    weights, as OpenCV's resize works them out (its INTER_AREA growing formula when `area`). Along rows (`clamp`)
    a position beyond the edge takes the edge pixel whole; down columns OpenCV keeps the weights and repeats the
    edge row, so both shares are rounded down separately."""
    scale = 1.0 / inv_scale
    d = np.arange(n_out, dtype=np.float64)
    if area:
        low = np.floor(d * scale).astype(np.intp)
        frac = ((d + 1) - (low + 1) * inv_scale).astype(np.float32)
        frac = np.where(frac <= 0, np.float32(0), frac - np.floor(frac)).astype(np.float32)
    else:
        position = ((d + 0.5) * scale - 0.5).astype(np.float32)
        low = np.floor(position).astype(np.intp)
        frac = (position - low.astype(np.float32)).astype(np.float32)
    if clamp:
        before = low < 0
        frac = np.where(before, np.float32(0), frac)
        low = np.where(before, 0, low)
        beyond = low >= n_in - 1
        frac = np.where(beyond, np.float32(0), frac)
        low = np.where(beyond, n_in - 1, low)
    one = np.float32(2048)
    w0 = np.rint((np.float32(1) - frac) * one).astype(np.int32)
    w1 = np.rint(frac * one).astype(np.int32)
    return np.clip(low, 0, n_in - 1), np.clip(low + 1, 0, n_in - 1), np.stack([w0, w1])


def _linear(picture: np.ndarray, out_w: int, out_h: int, inv_x: float, inv_y: float, area: bool) -> np.ndarray:
    """OpenCV's fixed-point straight-line resize: rows weighted in whole numbers, then columns with its 8-bit
    shortcut ((w * (s >> 4)) >> 16 per row, rounded by 2 bits)."""
    height, width = picture.shape[:2]
    x0, x1, wx = _linear_taps(width, out_w, inv_x, area, True)
    y0, y1, wy = _linear_taps(height, out_h, inv_y, area, False)
    extra = (1,) * (picture.ndim - 2)
    values = picture.astype(np.int32)
    rows = (np.take(values, x0, axis=1) * wx[0].reshape((1, -1) + extra)
            + np.take(values, x1, axis=1) * wx[1].reshape((1, -1) + extra))
    b0 = wy[0].reshape((-1, 1) + extra)
    b1 = wy[1].reshape((-1, 1) + extra)
    out = (((b0 * (np.take(rows, y0, axis=0) >> 4)) >> 16) + ((b1 * (np.take(rows, y1, axis=0) >> 4)) >> 16) + 2) >> 2
    return _to_uint8(out)


# ------------------------------------------------------------------ sums, thresholds, filters

def integral(src: np.ndarray) -> np.ndarray:
    """Running sums: entry (y, x) is the sum of everything above and left of it, so the first row and column are 0.
    Whole numbers for whole-number pictures, floats otherwise."""
    values = np.asarray(src)
    dtype = np.float64 if np.issubdtype(values.dtype, np.floating) else np.int64
    height, width = values.shape[:2]
    table = np.zeros((height + 1, width + 1), dtype)
    table[1:, 1:] = np.cumsum(np.cumsum(values, axis=0, dtype=dtype), axis=1, dtype=dtype)
    return table


def _box_mean(values: np.ndarray, size: int) -> np.ndarray:
    """The mean over a size x size square centred on each pixel. Pixels beyond the picture's edge count as the
    nearest edge pixel (OpenCV's BORDER_REPLICATE)."""
    before = (size - 1) // 2
    after = size - 1 - before
    padded = np.pad(np.asarray(values, np.float64), ((before, after), (before, after)), mode="edge")
    table = np.zeros((padded.shape[0] + 1, padded.shape[1] + 1), np.float64)
    table[1:, 1:] = np.cumsum(np.cumsum(padded, axis=0), axis=1)
    height, width = values.shape
    sums = (table[size:size + height, size:size + width] - table[0:height, size:size + width]
            - table[size:size + height, 0:width] + table[0:height, 0:width])
    return sums / (size * size)


def adaptiveThreshold(src: np.ndarray, maxValue: float, adaptiveMethod: int, thresholdType: int, blockSize: int,
                      C: float) -> np.ndarray:
    """Each pixel against the mean of its block: a pixel at or below (block mean - C) becomes maxValue, others 0.
    The block mean is rounded to a whole grey level first, as OpenCV does for 8-bit pictures."""
    if adaptiveMethod != ADAPTIVE_THRESH_MEAN_C or thresholdType != THRESH_BINARY_INV:
        raise NotImplementedError("only the mean with THRESH_BINARY_INV is available here")
    mean = np.floor(_box_mean(src, blockSize) + 0.5)
    ink = np.asarray(src, np.float64) <= mean - C
    return np.where(ink, maxValue, 0).astype(np.uint8)


def _sliding_max(values: np.ndarray, size: int, axis: int, fill: int) -> np.ndarray:
    """The largest value in a window of `size` along an axis, for every position, in time that doesn't grow with
    the size (van Herk / Gil-Werman): block-wise running maxima from each side. The window is centred as OpenCV's
    anchor is (the kernel's middle). Outside the picture, `fill` (the smallest value) is used."""
    before = size // 2
    after = size - 1 - before
    n = values.shape[axis]
    extra = (-(n + size - 1)) % size
    pad = [(0, 0)] * values.ndim
    pad[axis] = (before, after + extra)
    padded = np.moveaxis(np.pad(values, pad, mode="constant", constant_values=fill), axis, -1)
    blocks = padded.reshape(padded.shape[:-1] + (-1, size))
    before_max = np.maximum.accumulate(blocks, axis=-1).reshape(padded.shape)
    after_max = np.maximum.accumulate(blocks[..., ::-1], axis=-1)[..., ::-1].reshape(padded.shape)
    best = np.maximum(after_max[..., :n], before_max[..., size - 1:size - 1 + n])
    return np.moveaxis(best, -1, axis)


def _solid_kernel(kernel: np.ndarray) -> tuple[int, int]:
    kernel = np.asarray(kernel)
    if kernel.ndim != 2 or kernel.size == 0 or not np.all(kernel):
        raise NotImplementedError("only solid rectangular kernels are available here")
    return kernel.shape[0], kernel.shape[1]


def dilate(src: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """Each pixel becomes the largest value under a solid rectangular kernel (centred on the kernel's middle)."""
    tall, wide = _solid_kernel(kernel)
    out = _sliding_max(np.asarray(src), tall, 0, 0)
    return _sliding_max(out, wide, 1, 0).astype(src.dtype)


def _erode(src: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    """The smallest value under the kernel: dilate the inverted picture. Outside the picture counts as no limit."""
    top = np.iinfo(src.dtype).max
    return (top - dilate(top - np.asarray(src), kernel)).astype(src.dtype)


def morphologyEx(src: np.ndarray, op: int, kernel: np.ndarray) -> np.ndarray:
    """Closing (dilate, then erode), the only operation the reader uses."""
    if op != MORPH_CLOSE:
        raise NotImplementedError("only MORPH_CLOSE is available here")
    return _erode(dilate(src, kernel), kernel)


def getStructuringElement(shape: int, ksize: tuple[int, int]) -> np.ndarray:
    """A solid rectangle of ksize (width, height), as MORPH_RECT gives it: all ones."""
    if shape != MORPH_RECT:
        raise NotImplementedError("only MORPH_RECT is available here")
    width, height = ksize
    return np.ones((height, width), np.uint8)


# OpenCV's fixed kernels for sigma 0 and the smallest sizes
_SMALL_GAUSSIAN = {1: (1.0,), 3: (0.25, 0.5, 0.25), 5: (0.0625, 0.25, 0.375, 0.25, 0.0625),
                   7: (0.03125, 0.109375, 0.21875, 0.28125, 0.21875, 0.109375, 0.03125)}


def _gaussian_kernel(size: int, sigma: float) -> list[int]:
    """OpenCV's Gaussian weights for 8-bit pictures, in 256ths that add up to 256: its exact kernel
    (getGaussianKernelBitExact), rounded from the ends inwards with each rounding error carried to the next weight,
    the middle weight taking what is left."""
    if sigma <= 0 and size in _SMALL_GAUSSIAN:
        exact = list(_SMALL_GAUSSIAN[size])
    else:
        if sigma <= 0:   # one rounding, as OpenCV's fused multiply-add
            sigma = float(Fraction(size) * Fraction(0.15) + Fraction(0.35))
        scale = -0.125 / (sigma * sigma)
        half = (size - 1) // 2
        values = [math.exp(float(x * x) * scale) for x in range(1 - size, 1 - size + 2 * half, 2)]
        total = 0.0
        for v in values:
            total += v
        total = total * 2 + 1
        mul = 1 / total
        side = [v * mul for v in values]
        exact = side + [mul] + side[::-1]
    half = size // 2
    weights = [0] * size
    carried, used = 0.0, 0
    for i in range(half):
        adjusted = exact[i] * 256 + carried
        whole = round(adjusted)
        carried = adjusted - whole
        weights[i] = weights[size - 1 - i] = whole
        used += whole
    weights[half] = 256 - 2 * used
    return weights


def _filter_axis(x: np.ndarray, weights: list[int], axis: int) -> np.ndarray:
    """Correlates a symmetric whole-number kernel along one axis, in whole numbers. Beyond the edge the picture is
    mirrored without repeating the edge pixel (BORDER_REFLECT_101), which numpy calls 'reflect'."""
    radius = len(weights) // 2
    n = x.shape[axis]
    pad = [(0, 0)] * x.ndim
    pad[axis] = (radius, radius)
    padded = np.pad(x, pad, mode="reflect")

    def shifted(j: int) -> np.ndarray:
        window = [slice(None)] * x.ndim
        window[axis] = slice(j, j + n)
        return padded[tuple(window)]

    out = shifted(radius) * np.int32(weights[radius])
    pair = np.empty_like(out)
    for j in range(radius):
        if weights[j]:
            np.add(shifted(j), shifted(2 * radius - j), out=pair)
            pair *= np.int32(weights[j])
            out += pair
    return out


def GaussianBlur(src: np.ndarray, ksize: tuple[int, int], sigmaX: float, sigmaY: float = 0.0,
                 borderType: int = BORDER_REFLECT_101) -> np.ndarray:
    """A Gaussian blur as OpenCV does it for 8-bit pictures: separable, in fixed point (rows with 8-bit weights,
    then columns, then rounded from 16 fraction bits). A size of 0 is worked out from the sigma (3 sigma each side)."""
    if borderType != BORDER_REFLECT_101:
        raise NotImplementedError("only BORDER_REFLECT_101 is available here")
    picture = _need_uint8(src, "GaussianBlur")
    sigma_x = float(sigmaX)
    sigma_y = float(sigmaY) if sigmaY > 0 else sigma_x
    width, height = int(ksize[0]), int(ksize[1])
    if width <= 0 and sigma_x > 0:
        width = _round(sigma_x * 3 * 2 + 1) | 1
    if height <= 0 and sigma_y > 0:
        height = _round(sigma_y * 3 * 2 + 1) | 1
    if width <= 0 or height <= 0 or width % 2 == 0 or height % 2 == 0:
        raise ValueError("the kernel's sides must be odd and positive")
    if width == 1 and height == 1:
        return picture.copy()
    sigma_x, sigma_y = max(sigma_x, 0.0), max(sigma_y, 0.0)
    rows = _filter_axis(picture.astype(np.int32), _gaussian_kernel(width, sigma_x), 1)
    both = _filter_axis(rows, _gaussian_kernel(height, sigma_y), 0)
    return _to_uint8((both + (1 << 15)) >> 16)


# ------------------------------------------------------------------ remapping and perspective

def remap(src: np.ndarray, map1: np.ndarray, map2: np.ndarray, interpolation: int = INTER_LINEAR, dst=None,
          borderMode: int = BORDER_CONSTANT, borderValue: float = 0) -> np.ndarray:
    """The picture sampled at the positions (map1, map2): x and y for each output pixel, interpolated between the
    four nearest pixels as OpenCV 5 does it, in float32: along the row, then between the rows, rounded at the end.
    OpenCV does 16 pixels of a row at a time with fused multiply-adds and the rest of the row without, so the same
    split is made here. Neighbours beyond the edge are the nearest edge pixel (BORDER_REPLICATE) or borderValue
    (BORDER_CONSTANT)."""
    if interpolation != INTER_LINEAR:
        raise NotImplementedError("only INTER_LINEAR is available here")
    if borderMode not in (BORDER_CONSTANT, BORDER_REPLICATE):
        raise NotImplementedError("only BORDER_CONSTANT and BORDER_REPLICATE are available here")
    picture = _need_uint8(src, "remap")
    height, width = picture.shape[:2]
    map_x = np.asarray(map1, np.float32)
    map_y = np.asarray(map2, np.float32)
    if map_x.ndim != 2 or map_x.shape != map_y.shape:
        raise NotImplementedError("only two float maps of the same 2-D shape are available here")
    flat = picture.reshape((height * width,) + picture.shape[2:])
    extra = picture.ndim == 3

    def nearest(start: np.ndarray, size: int) -> np.ndarray:   # the index, moved onto the picture
        return np.minimum(np.maximum(start, 0), size - 1).astype(np.intp)

    def sample(map_x: np.ndarray, map_y: np.ndarray, fused: bool) -> np.ndarray:
        left, top = np.floor(map_x), np.floor(map_y)
        alpha, beta = map_x - left, map_y - top
        if extra:
            alpha, beta = alpha[..., None], beta[..., None]
        columns = (nearest(left, width), nearest(left + 1, width))
        rows = (nearest(top, height) * width, nearest(top + 1, height) * width)
        p = [[np.take(flat, rows[dy] + columns[dx], axis=0).astype(np.float32) for dx in (0, 1)] for dy in (0, 1)]
        if borderMode == BORDER_CONSTANT:
            fill = np.float32(borderValue)
            for dy in (0, 1):
                for dx in (0, 1):
                    x, y = left + dx, top + dy
                    outside = (x < 0) | (x >= width) | (y < 0) | (y >= height)
                    p[dy][dx] = np.where(outside[..., None] if extra else outside, fill, p[dy][dx])
        (p00, p01), (p10, p11) = p
        if fused:   # a * b + c rounded once: exact in double for these, then rounded to float32
            a = alpha.astype(np.float64)
            upper = (a * (p01 - p00) + p00).astype(np.float32)
            lower = (a * (p11 - p10) + p10).astype(np.float32)
            return (beta.astype(np.float64) * (lower - upper) + upper).astype(np.float32)
        upper = p00 + alpha * (p01 - p00)
        lower = p10 + alpha * (p11 - p10)
        return upper + beta * (lower - upper)

    if map_x.size == 0:
        return np.zeros(map_x.shape + picture.shape[2:], np.uint8)
    split = map_x.shape[1] // 16 * 16
    parts = []
    # The column slices are copied into contiguous arrays: numpy's strided float loops on the phone's arm64 build
    # crashed (SIGSEGV in np.floor) on a page whose boards aren't a multiple of 16 wide. The values are the same.
    if split:
        parts.append(sample(np.ascontiguousarray(map_x[:, :split]), np.ascontiguousarray(map_y[:, :split]), True))
    if split < map_x.shape[1]:
        parts.append(sample(np.ascontiguousarray(map_x[:, split:]), np.ascontiguousarray(map_y[:, split:]), False))
    values = parts[0] if len(parts) == 1 else np.concatenate(parts, axis=1)
    return _to_uint8(np.rint(values))


def getPerspectiveTransform(src: np.ndarray, dst: np.ndarray, solveMethod: int = 0) -> np.ndarray:
    """The 3 x 3 perspective transform that takes the four points `src` to the four points `dst`: OpenCV's 8 x 8
    system (products of the float32 points in float32), solved by its LU decomposition step for step."""
    if solveMethod != 0:
        raise NotImplementedError("only DECOMP_LU is available here")
    source = np.asarray(src, np.float32).reshape(4, 2)
    target = np.asarray(dst, np.float32).reshape(4, 2)
    a = [[0.0] * 8 for _ in range(8)]
    b = [0.0] * 8
    for i in range(4):
        sx, sy = source[i]
        tx, ty = target[i]
        a[i][0] = a[i + 4][3] = float(sx)
        a[i][1] = a[i + 4][4] = float(sy)
        a[i][2] = a[i + 4][5] = 1.0
        a[i][6] = float(-sx * tx)
        a[i][7] = float(-sy * tx)
        a[i + 4][6] = float(-sx * ty)
        a[i + 4][7] = float(-sy * ty)
        b[i] = float(tx)
        b[i + 4] = float(ty)
    solved = _lu_solve(a, b)
    if solved is None:
        return np.zeros((3, 3), np.float64)
    return np.array(solved + [1.0], np.float64).reshape(3, 3)


def _lu_solve(a: list[list[float]], b: list[float]) -> list[float] | None:
    """OpenCV's LUImpl: Gaussian elimination with partial pivoting, then back substitution. None if singular."""
    m = len(a)
    eps = _DBL_EPSILON * 100
    for i in range(m):
        k = i
        for j in range(i + 1, m):
            if abs(a[j][i]) > abs(a[k][i]):
                k = j
        if abs(a[k][i]) < eps:
            return None
        if k != i:
            a[i], a[k] = a[k], a[i]
            b[i], b[k] = b[k], b[i]
        d = -1 / a[i][i]
        for j in range(i + 1, m):
            alpha = a[j][i] * d
            row, pivot = a[j], a[i]
            for c in range(i + 1, m):
                row[c] += alpha * pivot[c]
            b[j] += alpha * b[i]
    for i in range(m - 1, -1, -1):
        s = b[i]
        for c in range(i + 1, m):
            s -= a[i][c] * b[c]
        b[i] = s / a[i][i]
    return b


def perspectiveTransform(src: np.ndarray, m: np.ndarray) -> np.ndarray:
    """Points (any shape with x, y as the last axis) moved by the 3 x 3 matrix m, divided by the homogeneous part,
    in double as OpenCV does it, then given back in the points' own float type."""
    given = np.asarray(src)
    points = given.reshape(-1, 2)
    m0, m1, m2, m3, m4, m5, m6, m7, m8 = (float(v) for v in np.asarray(m, np.float64).ravel())
    x = points[:, 0].astype(np.float64)
    y = points[:, 1].astype(np.float64)
    w = x * m6
    w += y * m7
    w += m8
    safe = np.abs(w) > _FLT_EPSILON
    everywhere = bool(safe.all())
    inverse = 1.0 / w if everywhere else np.where(safe, 1.0 / np.where(safe, w, 1.0), 0.0)
    out_dtype = given.dtype if np.issubdtype(given.dtype, np.floating) else np.float32
    out = np.empty(points.shape, out_dtype)
    for column, (a, b, c) in enumerate(((m0, m1, m2), (m3, m4, m5))):
        moved = x * a
        moved += y * b
        moved += c
        moved *= inverse
        out[:, column] = moved if everywhere else np.where(safe, moved, 0.0)
    return out.reshape(given.shape)


# ------------------------------------------------------------------ components

def _root(parent: list[int], i: int) -> int:
    while parent[i] != i:
        parent[i] = parent[parent[i]]   # halve the path as we go
        i = parent[i]
    return i


def connectedComponentsWithStats(image: np.ndarray, connectivity: int = 8,
                                 ltype: type = np.int32) -> tuple[int, np.ndarray, np.ndarray, np.ndarray]:
    """Groups of touching ink pixels (any non-zero pixel is ink; 8 neighbours touch). Returns the number of labels
    (background included), the label of each pixel, per label [x, y, width, height, area] and the centroids.

    Label 0 is the background. The others are numbered as OpenCV's block-based labelling numbers them: in the order
    in which the picture's 2 x 2 blocks, scanned row of blocks by row of blocks, first touch each group.

    Works on runs: each row's stretches of ink are joined with those in the row above that they touch."""
    if connectivity != 8:
        raise NotImplementedError("only 8-connectivity is available here")
    ink = np.asarray(image) != 0
    height, width = ink.shape
    padded = np.zeros((height, width + 2), np.int8)
    padded[:, 1:-1] = ink
    change = np.diff(padded, axis=1)
    rows, starts = np.nonzero(change == 1)      # a stretch starts at this column ...
    _, ends = np.nonzero(change == -1)          # ... and ends just before this one
    count = len(starts)
    starts_l, ends_l = starts.tolist(), ends.tolist()
    bounds = np.searchsorted(rows, np.arange(height + 1)).tolist()   # the first stretch of each row
    parent = list(range(count))
    for r in range(1, height):
        i, i_end = bounds[r - 1], bounds[r]
        j, j_end = bounds[r], bounds[r + 1]
        while i < i_end and j < j_end:
            if starts_l[j] <= ends_l[i] and starts_l[i] <= ends_l[j]:   # touching, diagonals included
                a, b = _root(parent, i), _root(parent, j)
                if a != b:
                    parent[max(a, b)] = min(a, b)
            if ends_l[i] < ends_l[j]:
                i += 1
            else:
                j += 1
    roots = np.fromiter((_root(parent, k) for k in range(count)), np.intp, count)
    # number the groups by the first 2 x 2 block each touches
    block = (rows // 2).astype(np.int64) * (width // 2 + 1) + starts // 2
    first_block = np.full(count, np.iinfo(np.int64).max, np.int64)
    np.minimum.at(first_block, roots, block)
    groups = np.flatnonzero(roots == np.arange(count))
    n = len(groups)
    number = np.zeros(count, np.intp)
    number[groups[np.argsort(first_block[groups], kind="stable")]] = np.arange(1, n + 1)
    group = number[roots]

    lengths = ends - starts
    labels = np.zeros(height * width, np.int32)
    if count:
        run_start = np.repeat(rows * width + starts - (np.cumsum(lengths) - lengths), lengths)
        labels[run_start + np.arange(int(lengths.sum()))] = np.repeat(group, lengths)
    labels = labels.reshape(height, width)

    weights = lengths.astype(np.float64)
    area = np.bincount(group, weights=weights, minlength=n + 1)
    sum_x = np.bincount(group, weights=(starts + ends - 1) * weights / 2, minlength=n + 1)
    sum_y = np.bincount(group, weights=rows * weights, minlength=n + 1)
    low_x = np.full(n + 1, width, np.int64)
    np.minimum.at(low_x, group, starts)
    high_x = np.full(n + 1, -1, np.int64)
    np.maximum.at(high_x, group, ends - 1)
    low_y = np.full(n + 1, height, np.int64)
    np.minimum.at(low_y, group, rows)
    high_y = np.full(n + 1, -1, np.int64)
    np.maximum.at(high_y, group, rows)

    stats = np.zeros((n + 1, 5), np.int32)
    stats[1:, 0] = low_x[1:]
    stats[1:, 1] = low_y[1:]
    stats[1:, 2] = (high_x - low_x + 1)[1:]
    stats[1:, 3] = (high_y - low_y + 1)[1:]
    stats[1:, 4] = area[1:]
    background = height * width - int(area[1:].sum())
    centroids = np.zeros((n + 1, 2), np.float64)
    safe_area = np.maximum(area, 1)
    centroids[1:, 0] = (sum_x / safe_area)[1:]
    centroids[1:, 1] = (sum_y / safe_area)[1:]
    if background > 0:
        empty_cols = np.flatnonzero(~ink.all(axis=0))
        empty_rows = np.flatnonzero(~ink.all(axis=1))
        stats[0] = [empty_cols[0], empty_rows[0], empty_cols[-1] - empty_cols[0] + 1,
                    empty_rows[-1] - empty_rows[0] + 1, background]
        total_x = height * width * (width - 1) / 2
        total_y = width * height * (height - 1) / 2
        centroids[0] = [(total_x - sum_x[1:].sum()) / background, (total_y - sum_y[1:].sum()) / background]
    else:   # what OpenCV's sums give for a label without pixels
        stats[0] = [np.iinfo(np.int32).max, np.iinfo(np.int32).max, 2, 2, 0]
        centroids[0] = [np.nan, np.nan]
    return n + 1, labels.astype(ltype), stats, centroids


# Neighbours in clockwise order on screen, starting from the one to the east (rows grow downwards).
_CLOCKWISE = ((0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1))


def _border(cells: list[int], start: int, came_from: int, label: int, offsets: list[int]) -> list[int]:
    """Follows one border (Suzuki and Abe, 1985) from `start`, which is ink next to the empty pixel at index
    `came_from` (an index into _CLOCKWISE). Marks its pixels in `cells` and returns the border's pixels, flat."""
    first = None
    for step in range(1, 8):
        k = (came_from + step) % 8
        if cells[start + offsets[k]] != 0:
            first = k
            break
    if first is None:   # a lone pixel
        cells[start] = -label
        return [start]
    first_pixel = start + offsets[first]
    points = [start]
    current, previous = start, first_pixel
    while True:
        # turn counterclockwise from the pixel we came from; the first ink pixel found is the next one
        k = offsets.index(previous - current)
        east_empty = False
        while True:
            k = (k - 1) % 8
            if cells[current + offsets[k]] != 0:
                break
            if k == 0:
                east_empty = True
        if east_empty:
            cells[current] = -label    # a hole border runs past this pixel's east side
        elif cells[current] == 1:
            cells[current] = label
        nxt = current + offsets[k]
        if nxt == start and current == first_pixel:
            break
        previous, current = current, nxt
        points.append(current)
    return points


def findContours(image: np.ndarray, mode: int = RETR_LIST, method: int = CHAIN_APPROX_NONE
                 ) -> tuple[list[np.ndarray], np.ndarray]:
    """Every outline of the ink in `image` (any non-zero pixel is ink): outer edges of shapes and the edges of their
    holes, traced pixel by pixel with 8-connectivity. Each contour is an (n, 1, 2) int32 array of (x, y) points.
    Returns (contours, hierarchy); the hierarchy is a placeholder, since RETR_LIST doesn't use it."""
    if mode != RETR_LIST or method != CHAIN_APPROX_NONE:
        raise NotImplementedError("only RETR_LIST with CHAIN_APPROX_NONE is available here")
    ink = np.asarray(image) != 0
    height, width = ink.shape
    stride = width + 2
    padded = np.zeros((height + 2, stride), np.int32)
    padded[1:-1, 1:-1] = ink
    offsets = [dy * stride + dx for dy, dx in _CLOCKWISE]
    # a border starts at ink with an empty pixel to its left or right; only those pixels need looking at
    empty_left = np.zeros(padded.shape, bool)
    empty_left[:, 1:] = padded[:, :-1] == 0
    empty_right = np.zeros(padded.shape, bool)
    empty_right[:, :-1] = padded[:, 1:] == 0
    candidates = np.flatnonzero((padded != 0) & (empty_left | empty_right)).tolist()
    cells = padded.ravel().tolist()
    traced: list[list[int]] = []
    label = 1
    for p in candidates:
        value = cells[p]
        if value == 1 and cells[p - 1] == 0:
            came_from = 4          # an outer border, entered from the empty pixel to the west
        elif value >= 1 and cells[p + 1] == 0:
            came_from = 0          # a hole border, entered from the empty pixel to the east
        else:
            continue
        label += 1
        traced.append(_border(cells, p, came_from, label, offsets))
    contours = []
    for flat in traced:
        index = np.asarray(flat, np.int64)
        xy = np.stack([index % stride - 1, index // stride - 1], axis=1)
        contours.append(xy.astype(np.int32).reshape(-1, 1, 2))
    return contours, np.full((1, len(contours), 4), -1, np.int32)


# ------------------------------------------------------------------ shapes

def _points(curve: np.ndarray) -> tuple[np.ndarray, bool]:
    """A curve's points as an (n, 2) array, and whether they are float32 (OpenCV takes int32 or float32 points)."""
    given = np.asarray(curve)
    if np.issubdtype(given.dtype, np.integer):
        return given.reshape(-1, 2).astype(np.int64), False
    return given.reshape(-1, 2).astype(np.float32), True


def _sklansky(xs: list, ys: list, start: int, end: int, nsign: int, sign2: int) -> list[int]:
    """One quarter of OpenCV's convex hull: Sklansky's scan over the x-sorted points from `start` to `end`,
    keeping the turns of sign `sign2`, passing over the points whose y steps the `nsign` way. Returns the indices
    (into the sorted points) it keeps."""
    incr = 1 if end > start else -1
    if start == end or (xs[start] == xs[end] and ys[start] == ys[end]):
        return [start]
    pprev, pcur, pnext = start, start + incr, start + 2 * incr
    stack = [pprev, pcur, pnext]
    end += incr
    while pnext != end:
        cury, nexty = ys[pcur], ys[pnext]
        by = nexty - cury
        if (by >= 0) if nsign < 0 else (by <= 0):   # the sign of by isn't nsign
            ax = xs[pcur] - xs[pprev]
            bx = xs[pnext] - xs[pcur]
            ay = cury - ys[pprev]
            convexity = ay * bx - ax * by
            if ((convexity > 0) if sign2 > 0 else (convexity < 0)) and (ax != 0 or ay != 0):
                pprev, pcur = pcur, pnext
                pnext += incr
                stack.append(pnext)
            elif pprev == start:
                pcur = pnext
                stack[1] = pcur
                pnext += incr
                stack[2] = pnext
            else:
                stack[-2] = pnext
                pcur = pprev
                pprev = stack[-4]
                stack.pop()
        else:
            pnext += incr
            stack[-1] = pnext
    return stack[:-1]


def convexHull(points: np.ndarray, clockwise: bool = False, returnPoints: bool = True) -> np.ndarray:
    """The convex hull as OpenCV finds it (Sklansky's algorithm on the x-sorted points, four quarters), with its
    points in OpenCV's order and starting point, as an (n, 1, 2) array of the points' own type."""
    if not returnPoints:
        raise NotImplementedError("only returnPoints=True is available here")
    given = np.asarray(points)
    flat = given.reshape(-1, 2)
    total = len(flat)
    if total == 0:
        return flat.reshape(0, 1, 2).copy()
    pts, is_float = _points(given)
    order = np.lexsort((np.arange(total), pts[:, 1], pts[:, 0]))   # by x, then y, then position
    xs = (pts[order, 0].astype(np.float64) if is_float else pts[order, 0]).tolist()
    ys = (pts[order, 1].astype(np.float64) if is_float else pts[order, 1]).tolist()
    sorted_y = np.asarray(ys)
    miny, maxy = int(np.argmin(sorted_y)), int(np.argmax(sorted_y))
    original = order.tolist()
    if xs[0] == xs[-1] and ys[0] == ys[-1]:
        hull = [original[0]]
    else:
        tl = _sklansky(xs, ys, 0, maxy, -1, 1)
        tr = _sklansky(xs, ys, total - 1, maxy, -1, -1)
        if not clockwise:
            tl, tr = tr, tl
        hull = [original[i] for i in tl[:-1]] + [original[tr[i]] for i in range(len(tr) - 1, 0, -1)]
        stop = tr[1] if len(tr) > 2 else tl[-2] if len(tl) > 2 else -1
        bl = _sklansky(xs, ys, 0, miny, 1, -1)
        br = _sklansky(xs, ys, total - 1, miny, 1, 1)
        if clockwise:
            bl, br = br, bl
        if stop >= 0:
            check = bl[1] if len(bl) > 2 else br[2 - len(bl)] if len(bl) + len(br) > 2 else -1
            if check == stop or (check >= 0 and xs[check] == xs[stop] and ys[check] == ys[stop]):
                bl, br = bl[:2], br[:2]   # all on one line: the bottom is the top mirrored
        hull += [original[i] for i in bl[:-1]] + [original[br[i]] for i in range(len(br) - 1, 0, -1)]
        hull = _ascending_shift(hull)
    return flat[hull].reshape(-1, 1, 2).copy()


def _ascending_shift(hull: list[int]) -> list[int]:
    """OpenCV's last step: turns the hull so its indices into the input run up (or down) from the start, where a
    cyclic shift can do that."""
    nout = len(hull)
    if nout < 3:
        return hull
    min_idx = max_idx = lt = 0
    for i in range(1, nout):
        idx = hull[i]
        lt += hull[i - 1] < idx
        if 1 < lt < i - 1:   # gone both up and down more than once: no shift can sort it
            break
        if idx < hull[min_idx]:
            min_idx = i
        if idx > hull[max_idx]:
            max_idx = i
    mmdist = abs(max_idx - min_idx)
    if (mmdist == 1 or mmdist == nout - 1) and (lt <= 1 or lt >= nout - 2):
        ascending = (max_idx + 1) % nout == min_idx
        i0 = min_idx if ascending else max_idx
        if i0 > 0:
            shifted = []
            j = i0
            for k in range(nout):
                curr = hull[j]
                shifted.append(curr)
                nxt_j = j + 1 if j + 1 < nout else 0
                if k < nout - 1 and ascending != (curr < hull[nxt_j]):
                    break
                j = nxt_j
            if len(shifted) == nout:
                return shifted
    return hull


def contourArea(contour: np.ndarray, oriented: bool = False) -> float:
    """The area inside a closed outline (shoelace formula), added up in OpenCV's order; positive unless `oriented`
    is asked for."""
    pts, is_float = _points(contour)
    if len(pts) == 0:
        return 0.0
    if not is_float and np.abs(pts).max() < 1 << 16:   # whole numbers: every partial sum is exact, in any order
        prev = np.roll(pts, 1, axis=0)
        signed = float(np.sum(prev[:, 0] * pts[:, 1] - prev[:, 1] * pts[:, 0])) * 0.5
        return signed if oriented else abs(signed)
    p = pts.astype(np.float32).astype(np.float64)
    prev = np.roll(p, 1, axis=0)
    terms = prev[:, 0] * p[:, 1] - prev[:, 1] * p[:, 0]
    signed = float(np.add.accumulate(terms)[-1]) * 0.5
    return signed if oriented else abs(signed)


def arcLength(curve: np.ndarray, closed: bool) -> float:
    """The length of a polyline, with the last point joined back to the first when closed: each step's length in
    float32, added up in double, as OpenCV does it."""
    pts, _ = _points(curve)
    if len(pts) <= 1:
        return 0.0
    p = pts.astype(np.float32)
    prev = np.concatenate([p[-1:] if closed else p[:1], p[:-1]])
    d = p - prev
    steps = np.sqrt(d[:, 0] * d[:, 0] + d[:, 1] * d[:, 1]).astype(np.float64)
    return float(np.add.accumulate(steps)[-1])


def approxPolyDP(curve: np.ndarray, epsilon: float, closed: bool) -> np.ndarray:
    """OpenCV's Douglas-Peucker for a closed curve: split at a far pair of points, keep every point farther than
    epsilon from the chord of its piece, then drop points left nearly on a straight line. (n, 1, 2), same type.

    The same points as OpenCV for convex curves (the reader simplifies convex hulls); on a ragged outline that
    doubles back on itself OpenCV now and then splits at another of two equally far points."""
    if not closed:
        raise NotImplementedError("only closed curves are available here")
    given = np.asarray(curve)
    flat = given.reshape(-1, 2)
    count = len(flat)
    if count == 0:
        return flat.reshape(0, 1, 2).copy()
    pts, is_float = _points(given)
    xs, ys = pts[:, 0].tolist(), pts[:, 1].tolist()

    def sub(a: float, b: float) -> float:   # a coordinate difference in the points' own type, as OpenCV takes it
        return float(np.float32(a) - np.float32(b)) if is_float else a - b

    eps = float(epsilon) ** 2
    # 1. a far pair of points: from the first, the farthest; from that one, the farthest; three times
    pos, far = 0, 0
    le_eps = False
    start = 0
    for _ in range(3):
        pos = (pos + far) % count
        start = pos
        max_dist = 0.0
        for j in range(1, count):
            p = (start + j) % count
            dx, dy = float(sub(xs[p], xs[start])), float(sub(ys[p], ys[start]))
            dist = dx * dx + dy * dy
            if dist > max_dist:
                max_dist = dist
                far = j
        le_eps = max_dist <= eps
    kept: list[int] = []
    if le_eps:
        kept.append(start)
    else:
        far_index = (far + start) % count
        stack = [(far_index, start), (start, far_index)]
        # 2. split each piece at its point farthest from the chord, while that is farther than epsilon
        while stack:
            first, last = stack.pop()
            p = (first + 1) % count
            split = first
            if p != last:
                dx, dy = float(sub(xs[last], xs[first])), float(sub(ys[last], ys[first]))
                max_dist = 0.0
                while p != last:
                    dist = abs(sub(ys[p], ys[first]) * dx - sub(xs[p], xs[first]) * dy)
                    if dist > max_dist:
                        max_dist, split = dist, p
                    p = (p + 1) % count
                le_eps = max_dist * max_dist <= eps * (dx * dx + dy * dy)
            else:
                le_eps = True
            if le_eps:
                kept.append(first)
            else:
                stack.append((split, last))
                stack.append((first, split))
    # 3. drop points that lie nearly on the line between their neighbours
    out = list(kept)
    n = len(out)
    new_count = n
    pos = n - 1
    start_pt = out[pos]
    pos = 0
    wpos = pos
    pt = out[pos]
    pos = 1 % n
    i = 0
    while i < n and new_count > 2:
        end_pt = out[pos]
        pos = (pos + 1) % n
        dx, dy = float(sub(xs[end_pt], xs[start_pt])), float(sub(ys[end_pt], ys[start_pt]))
        ax, ay = sub(xs[pt], xs[start_pt]), sub(ys[pt], ys[start_pt])
        dist = abs(ax * dy - ay * dx)
        inner = ax * sub(xs[end_pt], xs[pt]) + ay * sub(ys[end_pt], ys[pt])
        if dist * dist <= 0.5 * eps * (dx * dx + dy * dy) and dx != 0 and dy != 0 and inner >= 0:
            new_count -= 1
            out[wpos] = start_pt = end_pt
            wpos = (wpos + 1) % n
            pt = out[pos]
            pos = (pos + 1) % n
            i += 2
            continue
        out[wpos] = start_pt = pt
        wpos = (wpos + 1) % n
        pt = end_pt
        i += 1
    return flat[out[:new_count]].reshape(-1, 1, 2).copy()


def pointPolygonTest(contour: np.ndarray, pt, measureDist: bool) -> float:
    """+1 if the point is inside the closed polygon, 0 if it is on an edge, -1 if outside, worked out in float32
    as OpenCV does (measureDist must be False: distances aren't computed here)."""
    if measureDist:
        raise NotImplementedError("distances aren't available here; only the inside, edge and outside answer")
    pts, _ = _points(contour)
    if len(pts) == 0:
        return -1.0
    v = pts.astype(np.float32)
    v0 = np.roll(v, 1, axis=0)
    px, py = np.float32(pt[0]), np.float32(pt[1])
    x0, y0, x1, y1 = v0[:, 0], v0[:, 1], v[:, 0], v[:, 1]
    skip = ((y0 <= py) & (y1 <= py)) | ((y0 > py) & (y1 > py)) | ((x0 < px) & (x1 < px))
    on_vertex_or_flat = (py == y1) & ((px == x1) | ((py == y0) & (((x0 <= px) & (px <= x1)) | ((x1 <= px) & (px <= x0)))))
    if np.any(skip & on_vertex_or_flat):
        return 0.0
    dist = ((py - y0).astype(np.float64) * (x1 - x0).astype(np.float64)
            - (px - x0).astype(np.float64) * (y1 - y0).astype(np.float64))
    crossing = ~skip
    if np.any(crossing & (dist == 0)):
        return 0.0
    dist = np.where(y1 < y0, -dist, dist)
    counter = int(np.count_nonzero(crossing & (dist > 0)))
    return 1.0 if counter % 2 else -1.0
