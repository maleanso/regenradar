"""IB-397 (meteocam): precipitation as areas (outlines per colour step) instead of pixel images.

A pixel image stays jagged when the map zooms in; outlines drawn as paths stay round at every zoom.
Per colour step k the region «rate ≥ threshold k» is traced with marching squares on the (already
smoothed, see smooth.py) field, slightly simplified and stored with quarter-pixel precision. The app
draws step 1 first and each higher step on top (painter's order); every step is one path with the
even-odd rule, so holes need no special handling.

File format (JSON, gzip-compressed, `Content-Encoding: gzip`):
    {"v": 1, "w": W, "h": H, "q": 4, "l": [[k, colour, [ring, …]], …]}
    ring = flat int list [x0, y0, dx1, dy1, …] in 1/q pixel, delta-coded; x right, y down; pixel
    (0, 0) = north-west corner of the target grid (same raster and bounds as the PNG frames).

Zone files (`vec/zone/…`, precipitation type, meteocam IB-412) have an empty "l" and instead:
    "z": [[key, [[step, colour], …], symbol, [ring, …]], …]
A zone says where a precipitation type applies. Zones reach beyond the rain on purpose: the app paints them
only INSIDE the rain areas of the frame (step = colour step k of the rain file), so type and rain share one
outline by construction. Painter's order: a later zone replaces the earlier ones, symbol included.
"""

from __future__ import annotations

import gzip
import json

import numpy as np
from scipy import ndimage
from skimage import measure

from .colors import SCALE

VERSION = 1
Q = 4  # quarter pixels
TOLERANCE = 0.3  # simplification in pixels (360 m grid → ~100 m)
MIN_AREA = 0.6  # rings smaller than this (pixels²) are dropped – noise, not a shower
KEY_SUFFIX = ".json"


CHAIKIN = 3  # corner-cutting passes


def _chaikin(ring: np.ndarray, n: int) -> np.ndarray:
    """Closed ring (first == last) → corners cut n times (each pass: points at 1/4 and 3/4 of every edge)."""
    p = ring[:-1] if len(ring) > 1 and (ring[0] == ring[-1]).all() else ring
    for _ in range(n):
        q = np.roll(p, -1, axis=0)
        out = np.empty((len(p) * 2, 2))
        out[0::2] = 0.75 * p + 0.25 * q
        out[1::2] = 0.25 * p + 0.75 * q
        p = out
    return np.vstack([p, p[:1]])


def _encode(ring: np.ndarray, off: tuple[int, int] = (0, 0), tolerance: float = TOLERANCE,
            passes: int = CHAIKIN) -> list[int] | None:
    """(row, col) contour points → delta-coded [x, y, dx, dy, …] in 1/Q pixel; None when too small."""
    if len(ring) < 4:
        return None
    # the 1 km source cells leave a staircase (~3 px period) even after bilinear resampling:
    # rounding the corners (Chaikin) makes the outline as soft as the MeteoSwiss app – shape and
    # size stay, small showers stay (unlike a stronger blur of the field)
    ring = _chaikin(ring, passes)
    ring = measure.approximate_polygon(ring, tolerance=tolerance)
    if len(ring) < 4:
        return None
    y, x = ring[:, 0] + off[0], ring[:, 1] + off[1]
    area = 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))
    if area < MIN_AREA:
        return None
    # padded field: pixel centre of cell (r, c) is at r+1, c+1 → pixel edge coordinates = value - 0.5
    pts = np.rint((np.stack([x, y], axis=1) - 0.5) * Q).astype(np.int64)
    pts = pts[:-1] if len(pts) > 1 and (pts[0] == pts[-1]).all() else pts  # closed by the renderer
    keep = np.ones(len(pts), dtype=bool)
    keep[1:] = (np.diff(pts, axis=0) != 0).any(axis=1)  # drop repeated points after rounding
    pts = pts[keep]
    if len(pts) < 3:
        return None
    d = np.diff(pts, axis=0, prepend=np.zeros((1, 2), dtype=np.int64))
    return d.ravel().tolist()


def _rings(field: np.ndarray, level: float, off: tuple[int, int] = (0, 0)) -> list[list[int]]:
    padded = np.pad(field, 1, mode="constant", constant_values=-1.0)  # every contour closes
    out = []
    for c in measure.find_contours(padded, level):
        enc = _encode(c, off)
        if enc is not None:
            out.append(enc)
    return out


def _crop(a: np.ndarray, window: tuple[int, int, int, int] | None) -> tuple[np.ndarray, tuple[int, int]]:
    """Only the window (row0, row1, col0, col1) is traced – coordinates stay those of the whole grid."""
    if window is None:
        return a, (0, 0)
    r0, r1, c0, c1 = window
    return a[r0:r1, c0:c1], (r0, c0)


def layers(rate: np.ndarray, window: tuple[int, int, int, int] | None = None) -> list[list]:
    """[[step, colour, rings], …] for the MeteoSwiss steps that have rain (step 1 = lowest)."""
    r, off = _crop(np.nan_to_num(np.asarray(rate, dtype=np.float64), nan=0.0), window)
    out = []
    for k, (lo, colour) in enumerate(SCALE, start=1):
        if not (r >= lo).any():
            break  # higher steps cannot have content either
        rings = _rings(r, lo, off)
        if rings:
            out.append([k, colour, rings])
    return out


ZONE_STEP = 2  # zones are traced on every 2nd pixel (720 m, the type cells are 1 km) – 4x fewer pixels
ZONE_SIGMA = 0.75  # in zone pixels: rounds the type cells; a single 1 km cell stays above 0.5 and survives
ZONE_PAD = 8  # pixels: zones end outside the traced rain window, so rain at its border is covered too
# Zones exist only this far (pixels, ~10 km) around the rain: borders in dry areas are never seen. The margin
# lets a rain frame borrow the zones of a neighbour frame (the type lags one step behind the radar).
ZONE_REACH = 40
ZONE_TOLERANCE = 0.6  # pixels (~150 m), a border between types is not known any better


def zone_layers(zones: list[tuple[str, list[list], str | None, np.ndarray]], wet: np.ndarray,
                window: tuple[int, int, int, int] | None = None) -> list[list]:
    """[(key, [[step, colour], …], symbol, mask), …] → the `z` part (masks traced at 0.5 after softening)."""
    h, w = wet.shape
    r0, r1, c0, c1 = window or (0, h, 0, w)
    pad = (max(0, r0 - ZONE_PAD), min(h, r1 + ZONE_PAD), max(0, c0 - ZONE_PAD), min(w, c1 + ZONE_PAD))
    small, off = _crop(wet, pad)
    small = ndimage.maximum_filter(small, size=ZONE_STEP + 1)[::ZONE_STEP, ::ZONE_STEP]  # keeps the tiniest shower
    near = ndimage.maximum_filter(small, size=2 * (ZONE_REACH // ZONE_STEP) + 1)
    out = []
    for key, steps, symbol, mask in zones:
        m = _crop(mask, pad)[0][::ZONE_STEP, ::ZONE_STEP] & near
        if not m.any():
            continue
        soft = np.pad(ndimage.gaussian_filter(m.astype(np.float32), ZONE_SIGMA), 1, constant_values=-1.0)
        rings = []
        for c in measure.find_contours(soft, 0.5):
            enc = _encode((c - 1) * ZONE_STEP + 1, off, ZONE_TOLERANCE, passes=2)  # back to padded full-grid coordinates
            if enc is not None:
                rings.append(enc)
        if rings:
            out.append([key, steps, symbol, rings])
    return out


def encode(w: int, h: int, lay: list[list], zones: list[list] | None = None) -> bytes:
    doc = {"v": VERSION, "w": w, "h": h, "q": Q, "l": lay}
    if zones is not None:
        doc["z"] = zones
    return gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), compresslevel=9, mtime=0)


def to_vector(rate: np.ndarray, window: tuple[int, int, int, int] | None = None) -> bytes:
    h, w = rate.shape
    return encode(w, h, layers(rate, window))


def window_for(grid, west: float = 5.3, south: float = 45.3, east: float = 11.2, north: float = 48.3) -> tuple[int, int, int, int]:
    """Pixel window of Switzerland + ~30 NM on the target grid (the app's zone) – the rest of the
    grid is not traced (saves most of the time; MetSky shows only this area)."""
    from pyproj import Transformer

    tf = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True)
    xmin, _, _, ymax = grid.extent
    p = grid.pixel_m
    x0, y0 = tf.transform(west, north)
    x1, y1 = tf.transform(east, south)
    c0 = max(0, int((x0 - xmin) // p)); c1 = min(grid.width, int((x1 - xmin) // p) + 1)
    r0 = max(0, int((ymax - y0) // p)); r1 = min(grid.height, int((ymax - y1) // p) + 1)
    return r0, r1, c0, c1


def decode(data: bytes) -> dict:
    """Inverse of `encode` (tests and checks): rings back to absolute pixel coordinates."""
    doc = json.loads(gzip.decompress(data))
    q = doc["q"]
    def absolute(rings):
        return [np.cumsum(np.array(r, dtype=np.int64).reshape(-1, 2), axis=0) / q for r in rings]

    for lay in doc["l"]:
        lay[2] = absolute(lay[2])
    for z in doc.get("z", []):
        z[3] = absolute(z[3])
    return doc


def vec_key(png_key: str) -> str:
    """`radar/…png` → `vec/radar/…json` (same name, own prefix – pruned together with the PNG)."""
    assert png_key.endswith(".png")
    return f"vec/{png_key[:-4]}{KEY_SUFFIX}"


def zone_key(type_key: str) -> str:
    """`type/radar/…png` → `vec/zone/radar/…json` (own prefix: `vec/type/…` were outlines until v0.6.0)."""
    assert type_key.startswith("type/") and type_key.endswith(".png")
    return f"vec/zone/{type_key[5:-4]}{KEY_SUFFIX}"


def png_key(vkey: str) -> str:
    """PNG a vector file belongs to (inverse of `vec_key` and `zone_key`)."""
    assert vkey.startswith("vec/") and vkey.endswith(KEY_SUFFIX)
    if vkey.startswith("vec/zone/"):
        return f"type/{vkey[9:-len(KEY_SUFFIX)]}.png"
    return f"{vkey[4:-len(KEY_SUFFIX)]}.png"
