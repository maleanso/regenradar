import io
import json
from datetime import datetime, timedelta, timezone

import h5py
import numpy as np
import pytest

from regenradar import inca, pipeline
from regenradar.grid import TargetGrid
from regenradar.pipeline import Settings, nowcast_key, radar_key, run_once
from regenradar.store import LocalStore

RUN = datetime(2026, 12, 9, 16, 25, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 9, 16, 31, tzinfo=timezone.utc)
# Small LV03 grid (10 km cells) around central Switzerland, same structure as the real file.
X = np.arange(560_000, 780_001, 10_000, dtype=np.float64)
Y = np.arange(110_000, 290_001, 10_000, dtype=np.float64)
STEPS = 73
LUCERNE = (666_000, 211_000)  # LV03


def make_file(run=RUN, rain_at=LUCERNE, value=3.0) -> bytes:
    rate = np.zeros((STEPS, len(Y), len(X)), dtype=np.float32)
    col = int(np.argmin(abs(X - rain_at[0])))
    row = int(np.argmin(abs(Y - rain_at[1])))
    rate[:, row, col] = value
    rate[:, 0, 0] = -999.0  # fill value
    buf = io.BytesIO()
    with h5py.File(buf, "w") as f:
        f.attrs["crs"] = "EPSG:21781"
        f["chx"] = X
        f["chy"] = Y
        t = f.create_dataset("time", data=np.arange(STEPS, dtype=np.float64) * 300)
        t.attrs["units"] = f"seconds since {run:%Y-%m-%d %H:%M:%S}"
        d = f.create_dataset("RP", data=rate)
        d.attrs["units"] = "mm/h"
        d.attrs["_FillValue"] = np.float32(-999.0)
    return buf.getvalue()


def test_parse_name_and_newest():
    assert inca.parse_name("RP_INCA_202612091625.nc") == RUN
    assert inca.parse_name("TT_INCA_202612091625.nc") is None
    names = ["RP_INCA_202612091620.nc", "RP_INCA_202612091625.nc", "NT_INCA_202612091630.nc", "realtime"]
    assert inca.newest(names) == (RUN, "RP_INCA_202612091625.nc")
    assert inca.newest(["BZC"]) is None


def test_fingerprint_matches_openssh_format():
    fp = inca.fingerprint(b"example")
    assert fp.startswith("SHA256:") and not fp.endswith("=") and len(fp) == 7 + 43


def test_read_field():
    f = inca.read_field(make_file())
    assert f.run == RUN and len(f.times) == STEPS
    assert f.times[-1] - f.times[0] == timedelta(hours=6)
    assert (f.x0, f.y0, f.dx, f.dy) == (560_000, 110_000, 10_000, 10_000)
    assert np.isnan(f.rate[0, 0, 0]) and np.nanmax(f.rate[0]) == pytest.approx(3.0)


def test_resample_puts_rain_over_lucerne(tmp_path):
    grid = TargetGrid(west=7.8, south=46.6, east=8.8, north=47.4, pixel_m=2000)
    f = inca.read_field(make_file())
    out = inca.Resampler(f, grid, tmp_path).step(0)
    from pyproj import Transformer

    to_lv03 = Transformer.from_crs("EPSG:3857", "EPSG:21781", always_xy=True)
    mx, my = grid.centres()
    rain = out > 1
    e, n = to_lv03.transform(mx[rain], my[rain])
    assert rain.any()
    assert abs(e.mean() - 670_000) < 6_000 and abs(n.mean() - 210_000) < 6_000
    # cached index gives the same result
    assert np.array_equal(inca.Resampler(f, grid, tmp_path).step(0) > 1, rain)


class FakeSftp:
    files: dict[str, bytes] = {}

    def __init__(self, *a, **k):
        self.host_key = inca.HOST_KEY_SHA256

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def names(self):
        return list(self.files)

    def get(self, name):
        return self.files[name]


def small_settings():
    return Settings(grid=TargetGrid(west=7.8, south=46.6, east=8.8, north=47.4, pixel_m=4000))


def test_nowcast_frames_follow_the_radar_and_replace_the_model(tmp_path, monkeypatch):
    monkeypatch.setattr(inca, "Sftp", FakeSftp)
    FakeSftp.files = {"RP_INCA_202612091625.nc": make_file()}
    monkeypatch.setattr(pipeline.radar, "list_files", lambda start, end: [])
    store = LocalStore(tmp_path / "out")
    last_radar = datetime(2026, 12, 9, 16, 30, tzinfo=timezone.utc)
    store.put(radar_key(last_radar), b"x", "image/png", "")
    rep = run_once(store, tmp_path / "cache", now=NOW, s=small_settings(), with_model=False, with_nowcast=True)
    assert rep.nowcast_run == RUN
    # steps after the last radar frame (16:35) up to now + 6 h (22:31 → 22:25 is the last step)
    assert rep.nowcast_new == 71
    idx = json.loads((tmp_path / "out" / "index.json").read_text())
    nc = [f for f in idx["frames"] if f["kind"] == "nowcast"]
    assert nc[0] == {"time": "2026-12-09T16:35:00Z", "from": "2026-12-09T16:30:00Z", "kind": "nowcast",
                     "url": "nowcast/20261209T1625Z/20261209T1635Z.png",
                     "vec": "vec/nowcast/20261209T1625Z/20261209T1635Z.json"}  # IB-397
    assert nc[-1]["time"] == "2026-12-09T22:25:00Z"
    assert idx["nowcast"]["run"] == "2026-12-09T16:25:00Z"
    assert [f["kind"] for f in idx["frames"]][:2] == ["radar", "nowcast"]
    # 5 min later: same run, nothing new (nowcast_every 10 min)
    FakeSftp.files["RP_INCA_202612091630.nc"] = make_file(RUN + timedelta(minutes=5))
    rep = run_once(store, tmp_path / "cache", now=NOW + timedelta(minutes=5), s=small_settings(),
                   with_model=False, with_nowcast=True)
    assert rep.nowcast_new == 0 and rep.nowcast_run is None


def test_model_frames_only_after_the_nowcast(tmp_path):
    store = LocalStore(tmp_path)
    s = Settings()
    run = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
    for h in range(4, 12):
        store.put(pipeline.model_key(run, run + timedelta(hours=h)), b"x", "image/png", "")
    for m in range(5, 125, 5):  # nowcast until now + 2 h
        store.put(nowcast_key(RUN, RUN + timedelta(minutes=m)), b"x", "image/png", "")
    idx = pipeline.build_index(store, NOW, s, run, RUN)
    model = [f["time"][11:16] for f in idx["frames"] if f["kind"] == "model"]
    assert model and model[0] == "19:00"  # first model hour that ends after the last nowcast frame (18:25)
    # a stale nowcast run is not shown: model from now on
    idx = pipeline.build_index(store, NOW + timedelta(hours=1), s, run, RUN)
    assert idx["nowcast"] is None


def test_nowcast_failure_keeps_stored_run_and_prune_keeps_two_runs(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise OSError("sftp down")

    monkeypatch.setattr(inca, "Sftp", boom)
    monkeypatch.setattr(pipeline.radar, "list_files", lambda start, end: [])
    store = LocalStore(tmp_path)
    old = RUN - timedelta(minutes=20)
    prev = RUN - timedelta(minutes=10)
    for r in (old, prev, RUN):
        store.put(nowcast_key(r, NOW + timedelta(minutes=30)), b"x", "image/png", "")
    rep = run_once(store, tmp_path / "cache", now=NOW, s=small_settings(), with_model=False, with_nowcast=True)
    assert not rep.notes  # stored run is fresh: no SFTP login at all
    later = NOW + timedelta(minutes=15)
    rep = run_once(store, tmp_path / "cache", now=later, s=small_settings(), with_model=False, with_nowcast=True)
    assert any("sftp down" in n for n in rep.notes)
    assert pipeline.stored_nowcast_runs(store) == [prev, RUN]
    idx = json.loads((tmp_path / "index.json").read_text())
    assert idx["nowcast"]["run"] == "2026-12-09T16:25:00Z"
