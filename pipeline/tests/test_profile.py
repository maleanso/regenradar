from datetime import datetime, timezone

import numpy as np

from regenradar import profile
from regenradar.store import LocalStore


def test_interp_heights_linear_ground_and_top():
    z = np.array([[3000.0], [2000.0], [1010.0]])   # top → bottom
    v = np.array([[-10.0], [0.0], [9.9]])
    out = profile.interp_heights(z, v, np.array([500.0, 1000.0, 1010.0, 1505.0, 2500.0, 3500.0]), ground=np.array([1000.0]))
    assert np.isnan(out[0, 0])                       # below ground
    assert out[1, 0] == np.float32(9.9)               # ground … lowest level → lowest value
    assert out[2, 0] == np.float32(9.9)
    assert abs(out[3, 0] - 4.95) < 1e-4               # halfway 1010 … 2000
    assert abs(out[4, 0] + 5.0) < 1e-4
    assert np.isnan(out[5, 0])                       # above top


def test_dewpoint_saturated_equals_temperature():
    t = 10.0
    es = 611.2 * np.exp(17.62 * t / (243.12 + t))
    p = 90000.0
    q = 0.622 * es / (p - 0.378 * es)
    assert abs(profile.dewpoint_c(np.array(q), np.array(p)) - t) < 0.01


def test_encode_scale_and_missing():
    e = profile.encode(np.array([1.24, np.nan, -400.0, 1e9]), 10)
    assert e.dtype == np.dtype("<i2")
    assert e.tolist() == [12, profile.MISSING, -4000, 32767]


def test_current_hour_rounds():
    assert profile.current_hour(datetime(2026, 12, 10, 9, 29, tzinfo=timezone.utc)).hour == 9
    assert profile.current_hour(datetime(2026, 12, 10, 9, 31, tzinfo=timezone.utc)).hour == 10


def test_grid_tiles_cover_switzerland():
    g = profile.Grid()
    assert g.rows % g.tile_rows == 0 and g.cols % g.tile_cols == 0
    info = g.info()
    assert info["tiles_y"] * info["tile_rows"] == g.rows
    # Alpnach lies inside
    ty = int((46.944 - g.south) / g.tile)
    tx = int((8.284 - g.west) / g.tile)
    assert (ty, tx) in g.tiles()


def test_nearest_cells_distance_limit():
    g = profile.Grid(south=46.0, west=8.0, rows=2, cols=2, dlat=0.01, dlon=0.0125, tile=0.02)
    lon = np.array([8.006, 8.019, 20.0])
    lat = np.array([46.005, 46.015, 10.0])
    idx, valid = profile.nearest_cells(lon, lat, g)
    assert valid.all() and set(idx.ravel()) <= {0, 1}


def test_tile_layout_and_size():
    g = profile.Grid(south=46.0, west=8.0, rows=4, cols=4, dlat=0.01, dlon=0.0125, tile=0.02)
    nh = len(profile.HEIGHTS_FT)
    nsurf = len(profile.SURF) + len(profile.EXTRA_SURF)
    prof = np.zeros((len(profile.PROF_VARS), nh, 4, 4), dtype=np.float32)
    prof[0, 3, 2, 1] = 1.5                            # t at height index 3, row 2, col 1 → tile (1, 0)
    surf = np.full((nsurf, 4, 4), np.nan, dtype=np.float32)
    b = profile.tile_bytes(prof, surf, g, 1, 0)
    a = np.frombuffer(b, dtype="<i2")
    per = g.tile_rows * g.tile_cols
    assert len(a) == (len(profile.PROF_VARS) * nh + nsurf) * per
    assert a[3 * per + 0 * g.tile_cols + 1] == 15
    assert (a[len(profile.PROF_VARS) * nh * per:] == profile.MISSING).all()


def test_run_skips_existing_hour(tmp_path):
    store = LocalStore(tmp_path)
    now = datetime(2026, 12, 10, 9, 5, tzinfo=timezone.utc)
    store.put("profile/20261210T0900Z/0_0.bin", b"x", "application/octet-stream", "")
    rep = profile.run_profile(store, tmp_path / "cache", now=now)
    assert rep.skipped and rep.tiles == 0
