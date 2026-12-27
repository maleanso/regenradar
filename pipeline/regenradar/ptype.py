"""Precipitation type layer (meteocam IB-257) from INCA `NT` (SFTP, same server as the RP nowcast).

Per frame up to three small PNGs on the shared target grid:
- `type/…png`  – fill colours (snow in 3 steps, snow-rain, freezing rain); rain and hail stay transparent so the
  rain layer below keeps its intensity colours,
- `flake/…png` – mask (white, opaque) where snow or snow-rain falls; meteocam draws snowflakes there,
- `hail/…png`  – mask where NT reports rain with hail; meteocam draws hail grains there.

Only pixels where the rain frame shows precipitation (≥ 0.2 mm/h, same smoothed field) get a type. NT cells
without a type next to wet pixels (edges after smoothing) take the class of the nearest typed cell.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image
from pyproj import Transformer
from scipy import ndimage

from . import inca
from .colors import SCALE, THRESHOLDS
from .grid import TargetGrid

# classes of the rendered type image (index of the palette PNG)
T_NONE, T_SNOW1, T_SNOW2, T_SNOW3, T_MIX, T_FREEZING, T_HAIL = range(7)

# snow steps by precipitation rate (mm/h): < 1 light, 1 … < 4 medium, ≥ 4 strong
SNOW_STEPS = (1.0, 4.0)

# Colours: hue as on the MeteoSwiss app map, measured 27.12.2026 – darker than its legend (meteocam IB-490,
# docs/daten.md). The snow steps are spread so they stay apart at 40 % opacity; freezing rain is deliberately a
# warning colour (Chris).
TYPE_COLOURS: dict[int, str] = {
    T_SNOW1: "#C6CCD4",
    T_SNOW2: "#A9B2BE",
    T_SNOW3: "#8791A1",
    T_MIX: "#75B0CD",
    T_FREEZING: "#FF2E9A",
}

LEGEND = [
    {"key": "mix", "label": "Schneeregen", "color": TYPE_COLOURS[T_MIX], "symbol": "flake"},
    {"key": "snow", "label": "Schnee", "colors": [TYPE_COLOURS[T_SNOW1], TYPE_COLOURS[T_SNOW2], TYPE_COLOURS[T_SNOW3]],
     "steps_mmh": [0.2, SNOW_STEPS[0], SNOW_STEPS[1]], "symbol": "flake"},
    {"key": "freezing", "label": "Gefrierender Regen", "color": TYPE_COLOURS[T_FREEZING], "symbol": None},
    {"key": "hail", "label": "Hagel", "color": None, "symbol": "hail"},
]


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def fill_nearest(cls: np.ndarray) -> np.ndarray:
    """NT field (uint8, 0 none, 1…5 types, 255 no data) → every cell gets the class of the nearest typed cell."""
    typed = (cls >= inca.NT_RAIN) & (cls <= inca.NT_HAIL)
    if not typed.any():
        return np.zeros_like(cls)
    if typed.all():
        return cls
    _, (ri, ci) = ndimage.distance_transform_edt(~typed, return_indices=True)
    return cls[ri, ci]


class TypeIndex:
    """Nearest INCA cell for every target pixel (categorical data: no interpolation). Cached on disk."""

    def __init__(self, field: inca.TypeField, grid: TargetGrid, cache: Path | None = None):
        _, rows, cols = field.cls.shape
        key = f"nt_{grid.key()}_{int(field.x0)}_{int(field.y0)}_{rows}x{cols}.npz"
        path = cache / key if cache else None
        if path and path.exists():
            z = np.load(path)
            self.row, self.col = z["row"], z["col"]
        else:
            mx, my = grid.centres()
            e, n = Transformer.from_crs("EPSG:3857", "EPSG:21781", always_xy=True).transform(mx, my)
            self.col = np.rint((e - field.x0) / field.dx).astype(np.int32).clip(0, cols - 1)
            self.row = np.rint((n - field.y0) / field.dy).astype(np.int32).clip(0, rows - 1)
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(path, row=self.row, col=self.col)
        self.shape = (rows, cols)

    def sample(self, cls2d: np.ndarray) -> np.ndarray:
        if cls2d.shape != self.shape:
            raise ValueError(f"NT shape {cls2d.shape} does not match the index")
        return fill_nearest(cls2d)[self.row, self.col]


def wet(rate: np.ndarray) -> np.ndarray:
    """Pixels shown as precipitation (first colour step or more)."""
    return np.nan_to_num(rate, nan=0.0) >= THRESHOLDS[0]


def classify(rate: np.ndarray, nt: np.ndarray) -> np.ndarray:
    """Rate (mm/h, target grid, NaN = no data) + NT class (target grid) → type image classes T_*."""
    wet_ = wet(rate)
    out = np.zeros(rate.shape, dtype=np.uint8)
    snow = wet_ & (nt == inca.NT_SNOW)
    r = np.nan_to_num(rate, nan=0.0)
    out[snow] = T_SNOW1
    out[snow & (r >= SNOW_STEPS[0])] = T_SNOW2
    out[snow & (r >= SNOW_STEPS[1])] = T_SNOW3
    out[wet_ & (nt == inca.NT_MIX)] = T_MIX
    out[wet_ & (nt == inca.NT_FREEZING)] = T_FREEZING
    out[wet_ & (nt == inca.NT_HAIL)] = T_HAIL
    return out


def _rain_step(rate: float) -> int:
    """Colour step (1-based, as in vector.layers) that starts at this rate."""
    return [lo for lo, _ in SCALE].index(rate) + 1


def zones(nt: np.ndarray) -> list[tuple[str, list[list], str | None, np.ndarray]]:
    """IB-412: where each type applies, from the gap-free NT field (`TypeIndex.sample`), rain or not.

    Snow-rain, snow and freezing rain are nested (each mask includes the following ones), so no seam of rain
    colour can show between neighbours; hail stands alone and keeps the rain colours. The snow steps start at
    the same rates as rain steps, so the app reuses the outlines of those steps."""
    mix, snow, freezing = (nt == c for c in (inca.NT_MIX, inca.NT_SNOW, inca.NT_FREEZING))
    snow_steps = [[1, TYPE_COLOURS[T_SNOW1]], [_rain_step(SNOW_STEPS[0]), TYPE_COLOURS[T_SNOW2]],
                  [_rain_step(SNOW_STEPS[1]), TYPE_COLOURS[T_SNOW3]]]
    out = []
    if mix.any():
        out.append(("mix", [[1, TYPE_COLOURS[T_MIX]]], "flake", mix | snow | freezing))
    if snow.any():
        out.append(("snow", snow_steps, "flake", snow | freezing))
    if freezing.any():
        out.append(("freezing", [[1, TYPE_COLOURS[T_FREEZING]]], None, freezing))
    hail = nt == inca.NT_HAIL
    if hail.any():
        out.append(("hail", [], "hail", hail))
    return out


def _png(img: Image.Image, transparency: int | None = 0) -> bytes:
    buf = io.BytesIO()
    if transparency is None:
        img.save(buf, format="PNG", optimize=True)
    else:
        img.save(buf, format="PNG", transparency=transparency, optimize=True)
    return buf.getvalue()


def type_png(t: np.ndarray) -> bytes:
    """Palette PNG of the fill colours; index 0 (none/rain) and hail transparent."""
    pal = [0, 0, 0] * 7
    for k, colour in TYPE_COLOURS.items():
        pal[k * 3:k * 3 + 3] = _rgb(colour)
    img = Image.fromarray(np.where(t == T_HAIL, T_NONE, t).astype(np.uint8), mode="P")
    img.putpalette(pal)
    return _png(img)


def mask_png(on: np.ndarray) -> bytes:
    """Two-colour palette PNG: 0 transparent, 1 opaque white (used as CSS alpha mask)."""
    img = Image.fromarray(on.astype(np.uint8), mode="P")
    img.putpalette([0, 0, 0, 255, 255, 255])
    return _png(img)


@dataclass
class Rendered:
    type: bytes | None
    flake: bytes | None
    hail: bytes | None


def render(t: np.ndarray, always_type: bool = False) -> Rendered:
    """Encode one frame; a part without content is None (not written) – except the type image when
    `always_type` (radar frames: marks the frame as done) or with hail only (its outlines hang on it, IB-412)."""
    fill = (t != T_NONE) & (t != T_HAIL)
    flakes = (t >= T_SNOW1) & (t <= T_MIX)
    hail = t == T_HAIL
    return Rendered(
        type_png(t) if (fill.any() or hail.any() or always_type) else None,
        mask_png(flakes) if flakes.any() else None,
        mask_png(hail) if hail.any() else None,
    )


class Source:
    """Lazy SFTP access to NT files, shared by the radar and the nowcast part of one run."""

    def __init__(self, conn_factory=None):
        self._factory = conn_factory
        self._conn = None
        self._names: list[str] | None = None
        self._last: tuple[datetime, bool, inca.TypeField] | None = None  # one field only (≈ 33 MB with all steps)
        self._index: TypeIndex | None = None

    def conn(self):
        if self._conn is None:
            self._conn = (self._factory or inca.Sftp)().__enter__()
        return self._conn

    def names(self) -> list[str]:
        if self._names is None:
            self._names = self.conn().names()
        return self._names

    def runs(self) -> dict[datetime, str]:
        return inca.type_runs(self.names())

    def field(self, run: datetime, first_only: bool = False) -> inca.TypeField | None:
        if self._last and self._last[0] == run and (first_only or not self._last[1]):
            return self._last[2]
        name = self.runs().get(run)
        if name is None:
            return None
        fld = inca.read_type(self.conn().get(name), first_only=first_only)
        self._last = (run, first_only, fld)
        return fld

    def index(self, fld: inca.TypeField, grid: TargetGrid, cache: Path | None) -> TypeIndex:
        if self._index is None or self._index.shape != fld.cls.shape[1:]:
            self._index = TypeIndex(fld, grid, cache)
        return self._index

    def close(self) -> None:
        if self._conn is not None:
            self._conn.__exit__(None, None, None)
            self._conn = None
