from pathlib import Path

import numpy as np

from regenradar import radar, smooth
from regenradar.grid import TargetGrid

SAMPLE = Path(__file__).parent / "data" / "rzc263310955vl.001.h5"


def test_single_cell_becomes_a_round_blob_and_holes_stay():
    geo = smooth.Geometry("EPSG:21781", 600_000, 150_000, 1000, 1000, 61, 61)
    rate = np.zeros((61, 61))
    rate[30, 30] = 50.0
    rate[0:5, 0:5] = np.nan
    grid = TargetGrid(west=7.40, south=46.30, east=8.30, north=46.95, pixel_m=400)
    out = smooth.Sampler(geo, grid).sample(rate)
    wet = out > 0.2
    assert 4 < wet.sum() < 2000  # blurred into a small patch, not a single pixel
    ys, xs = np.nonzero(wet)
    h, w = np.ptp(ys) + 1, np.ptp(xs) + 1
    assert 0.6 < h / w < 1.6  # roughly round
    assert np.isnan(out).any()  # the no-data corner stays no data


def test_smooth_radar_matches_nearest_overall():
    fld = radar.read_field(SAMPLE.read_bytes())
    near = radar.resample(fld, TargetGrid(), None)
    grid = TargetGrid(pixel_m=smooth.PIXEL_M)
    soft = smooth.Sampler(radar.geometry(fld), grid).sample(fld.rate, sigma=0)
    # same share of rainy area (≥ 0.2 mm/h) within a few percent
    a = np.nanmean(near > 0.2)
    b = np.nanmean(soft > 0.2)
    assert abs(a - b) < 0.02 * max(a, 0.01) + 0.002
