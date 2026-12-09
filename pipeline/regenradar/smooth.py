"""Smooth rendering (IB-139 / ROADMAP D1): soft, rounded rain edges like the MeteoSwiss app.

The 1 km source field is lightly blurred (Gaussian, `SIGMA` cells) and then sampled with bilinear
interpolation onto a finer target grid before it is classified into the colour steps. The result
looks finer but is NOT more accurate than the 1 km data – the legend says so.

`Sampler` holds the fractional source coordinates of every target pixel for one source geometry;
build it once per run and reuse it for all frames of that source.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pyproj import Transformer
from scipy import ndimage

from .grid import TargetGrid

SIGMA = 0.6  # Gaussian blur in source cells (1 km) before interpolation
PIXEL_M = 360.0  # Web Mercator metres per target pixel when smoothing (~250 m on the ground)


@dataclass(frozen=True)
class Geometry:
    """Regular source grid: centre of cell (row 0, col 0) and signed steps per row/col."""

    crs: str  # e.g. "EPSG:2056" (radar) or "EPSG:21781" (INCA)
    x0: float  # easting of the centre of column 0
    y0: float  # northing of the centre of row 0
    dx: float  # metres per column (positive = east)
    dy: float  # metres per row (negative when row 0 is north)
    rows: int
    cols: int


class Sampler:
    def __init__(self, geo: Geometry, grid: TargetGrid):
        mx, my = grid.centres()
        e, n = Transformer.from_crs("EPSG:3857", geo.crs, always_xy=True).transform(mx, my)
        self.colf = ((e - geo.x0) / geo.dx).astype(np.float32)
        self.rowf = ((n - geo.y0) / geo.dy).astype(np.float32)
        self.coords = np.stack([self.rowf, self.colf])
        self.inside = (self.colf >= -0.5) & (self.colf <= geo.cols - 0.5) & (self.rowf >= -0.5) & (self.rowf <= geo.rows - 0.5)
        self.geo = geo

    def sample(self, rate: np.ndarray, sigma: float = SIGMA) -> np.ndarray:
        """mm/h on the source grid (NaN = no data) → mm/h on the target grid, smoothed."""
        if rate.shape != (self.geo.rows, self.geo.cols):
            raise ValueError(f"field shape {rate.shape} does not match the sampler")
        nodata = np.isnan(rate)
        data = np.where(nodata, 0.0, rate).astype(np.float32)
        if sigma > 0:
            data = ndimage.gaussian_filter(data, sigma=sigma, mode="nearest")
        out = ndimage.map_coordinates(data, self.coords, order=1, mode="nearest").astype(np.float64)
        if nodata.any():
            hole = ndimage.map_coordinates(nodata.astype(np.uint8), self.coords, order=0, mode="nearest")
            out[hole.astype(bool)] = np.nan
        out[~self.inside] = np.nan
        return out
