import io
import json
from datetime import datetime, timedelta, timezone

import h5py
import numpy as np
from PIL import Image

from regenradar import inca, pipeline, ptype, vector
from regenradar.pipeline import radar_key, run_once, type_key
from regenradar.store import LocalStore

from test_inca import NOW, RUN, STEPS, X, Y, FakeSftp, make_file, small_settings

def make_type_file(run=RUN, cls=inca.NT_SNOW, at=(666_000, 211_000)) -> bytes:
    nt = np.zeros((STEPS, len(Y), len(X)), dtype=np.float32)
    col = int(np.argmin(abs(X - at[0])))
    row = int(np.argmin(abs(Y - at[1])))
    nt[:, row, col] = cls
    nt[:, 0, 0] = -999.0
    buf = io.BytesIO()
    with h5py.File(buf, "w") as f:
        f["chx"] = X
        f["chy"] = Y
        t = f.create_dataset("time", data=np.arange(STEPS, dtype=np.float64) * 300)
        t.attrs["units"] = f"seconds since {run:%Y-%m-%d %H:%M:%S}"
        d = f.create_dataset("NT", data=nt)
        d.attrs["units"] = "#"
        d.attrs["_FillValue"] = np.float32(-999.0)
        d.attrs["long_name"] = "Precipitation type (radar based nowcasting, 0: no precip.,1: rain, 2: snow and rain, " \
                               "3: snow, 4:freezing rain, 5:rain and hail)"
    return buf.getvalue()


def test_type_names():
    assert inca.parse_type_name("NT_INCA_202612091625.nc") == RUN
    assert inca.parse_type_name("RP_INCA_202612091625.nc") is None
    assert inca.type_name(RUN) == "NT_INCA_202612091625.nc"
    assert inca.type_runs(["NT_INCA_202612091625.nc", "PN_INCA_202612091625.nc"]) == {RUN: "NT_INCA_202612091625.nc"}


def test_read_type_and_first_only():
    f = inca.read_type(make_type_file())
    assert f.run == RUN and len(f.times) == STEPS and f.cls.dtype == np.uint8
    assert f.cls[0, 0, 0] == 255 and f.cls.max() == 255 and (f.cls == inca.NT_SNOW).sum() == STEPS
    assert "3: snow" in f.long_name
    g = inca.read_type(make_type_file(), first_only=True)
    assert g.cls.shape == (1, len(Y), len(X)) and len(g.times) == 1


def test_fill_nearest_gives_edges_the_neighbouring_type():
    c = np.zeros((5, 5), dtype=np.uint8)
    c[2, 2] = inca.NT_SNOW
    c[0, 4] = 255
    out = ptype.fill_nearest(c)
    assert (out == inca.NT_SNOW).all()
    assert (ptype.fill_nearest(np.zeros((3, 3), np.uint8)) == 0).all()


def test_classify_snow_steps_and_types():
    rate = np.array([[0.1, 0.5, 2.0, 5.0, 1.0, 1.0, 1.0, np.nan]])
    nt = np.array([[3, 3, 3, 3, 2, 4, 5, 3]], dtype=np.uint8)
    t = ptype.classify(rate, nt)
    assert t.tolist() == [[0, ptype.T_SNOW1, ptype.T_SNOW2, ptype.T_SNOW3, ptype.T_MIX, ptype.T_FREEZING,
                           ptype.T_HAIL, 0]]
    rain = ptype.classify(np.array([[3.0]]), np.array([[inca.NT_RAIN]], np.uint8))
    assert rain.tolist() == [[0]]


def test_render_parts():
    t = np.array([[0, ptype.T_SNOW2, ptype.T_HAIL, ptype.T_FREEZING]], dtype=np.uint8)
    r = ptype.render(t)
    img = Image.open(io.BytesIO(r.type)).convert("RGBA")
    px = [img.getpixel((i, 0)) for i in range(4)]
    assert px[0][3] == 0 and px[2][3] == 0  # none and hail transparent in the fill
    assert px[1][:3] == (0xCB, 0xDB, 0xDA) and px[3][:3] == (0xFF, 0x2E, 0x9A)
    flake = Image.open(io.BytesIO(r.flake)).convert("RGBA")
    assert [flake.getpixel((i, 0))[3] for i in range(4)] == [0, 255, 0, 0]
    hail = Image.open(io.BytesIO(r.hail)).convert("RGBA")
    assert [hail.getpixel((i, 0))[3] for i in range(4)] == [0, 0, 255, 0]
    empty = ptype.render(np.zeros((2, 2), np.uint8))
    assert empty.type is None and empty.flake is None and empty.hail is None
    assert ptype.render(np.zeros((2, 2), np.uint8), always_type=True).type is not None
    only_hail = ptype.render(np.full((2, 2), ptype.T_HAIL, np.uint8))
    assert only_hail.type is not None and only_hail.hail is not None  # the hail zone hangs on the type file


def test_nowcast_writes_type_frames_and_index(tmp_path, monkeypatch):
    monkeypatch.setattr(inca, "Sftp", FakeSftp)
    FakeSftp.files = {"RP_INCA_202612091625.nc": make_file(), "NT_INCA_202612091625.nc": make_type_file()}
    monkeypatch.setattr(pipeline.radar, "list_files", lambda start, end: [])
    store = LocalStore(tmp_path / "out")
    store.put(radar_key(datetime(2026, 12, 9, 16, 30, tzinfo=timezone.utc)), b"x", "image/png", "")
    rep = run_once(store, tmp_path / "cache", now=NOW, s=small_settings(), with_model=False, with_nowcast=True)
    assert rep.nowcast_new == 71 and rep.type_new == 71 * 2  # type + flake per frame, no hail
    idx = json.loads((tmp_path / "out" / "index.json").read_text())
    nc = [f for f in idx["frames"] if f["kind"] == "nowcast"]
    t = datetime(2026, 12, 9, 16, 35, tzinfo=timezone.utc)
    assert nc[0]["type"] == type_key("type", t, RUN) == "type/nowcast/20261209T1625Z/20261209T1635Z.png"
    assert nc[0]["flake"] == "flake/nowcast/20261209T1625Z/20261209T1635Z.png" and "hail" not in nc[0]
    assert idx["ptype"]["legend"][0]["key"] == "mix"
    # IB-412: the zones of the type
    assert nc[0]["typezone"] == "vec/zone/nowcast/20261209T1625Z/20261209T1635Z.json" and "typevec" not in nc[0]
    doc = vector.decode((tmp_path / "out" / nc[0]["typezone"]).read_bytes())
    assert [z[0] for z in doc["z"]] == ["snow"]
    # a later run replaces the old one; type files of runs no longer kept are pruned
    for m in (10, 20, 30):
        r = RUN + timedelta(minutes=m)
        FakeSftp.files[f"RP_INCA_{r:%Y%m%d%H%M}.nc"] = make_file(r)
        FakeSftp.files[f"NT_INCA_{r:%Y%m%d%H%M}.nc"] = make_type_file(r)
        run_once(store, tmp_path / "cache", now=NOW + timedelta(minutes=m), s=small_settings(), with_model=False,
                 with_nowcast=True)
    assert not store.keys("type/nowcast/20261209T1625Z/")
    assert store.keys("type/nowcast/20261209T1655Z/")


def test_nowcast_without_nt_file_still_renders_rain(tmp_path, monkeypatch):
    monkeypatch.setattr(inca, "Sftp", FakeSftp)
    FakeSftp.files = {"RP_INCA_202612091625.nc": make_file()}
    monkeypatch.setattr(pipeline.radar, "list_files", lambda start, end: [])
    store = LocalStore(tmp_path / "out")
    rep = run_once(store, tmp_path / "cache", now=NOW, s=small_settings(), with_model=False, with_nowcast=True)
    assert rep.nowcast_new > 0 and rep.type_new == 0
    assert any("no NT file" in n for n in rep.notes)
    idx = json.loads((tmp_path / "out" / "index.json").read_text())
    assert idx["ptype"] is None and all("type" not in f for f in idx["frames"])


def test_radar_frames_get_type_from_nt_analysis(tmp_path, monkeypatch):
    from test_pipeline import SAMPLE, _fake_radar  # real radar sample file

    _fake_radar(monkeypatch)
    files = pipeline.radar.list_files(datetime(2000, 1, 1, tzinfo=timezone.utc), datetime(2100, 1, 1, tzinfo=timezone.utc))
    t0 = files[-1].time
    # snow everywhere in the NT analysis of the newest radar time only
    nt_all = make_type_file(run=t0, cls=inca.NT_SNOW)
    with h5py.File(io.BytesIO(nt_all), "r") as f:
        assert f["NT"].shape[0] == STEPS
    monkeypatch.setattr(inca, "Sftp", FakeSftp)
    FakeSftp.files = {inca.type_name(t0): nt_all}
    store = LocalStore(tmp_path / "out")
    now = t0 + timedelta(minutes=1)
    rep = run_once(store, tmp_path / "cache", now=now, s=small_settings(), with_model=False, with_nowcast=False,
                   with_type=True)
    assert store.keys("type/radar/") == {type_key("type", t0)}
    assert rep.radar_new >= 1 and rep.type_new >= 1
    idx = json.loads((tmp_path / "out" / "index.json").read_text())
    last = [f for f in idx["frames"] if f["kind"] == "radar"][-1]
    assert last["type"] == type_key("type", t0)
    # second run: radar and type present → no new downloads
    calls = []
    monkeypatch.setattr(pipeline.http, "get_bytes", lambda url: calls.append(url) or SAMPLE.read_bytes())
    rep = run_once(store, tmp_path / "cache", now=now, s=small_settings(), with_model=False, with_nowcast=False,
                   with_type=True)
    assert rep.type_new == 0 and not calls
