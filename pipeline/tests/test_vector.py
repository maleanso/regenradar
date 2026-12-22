"""IB-397: outlines per colour step instead of pixel images."""

import numpy as np

from regenradar import vector
from regenradar.colors import SCALE


def _inside(x, y, ring):
    """Even-odd point test for one ring of (x, y) points."""
    n, c = len(ring), False
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def _blob(h=120, w=160, cy=60, cx=80, peak=30.0, r=25.0):
    yy, xx = np.mgrid[0:h, 0:w]
    return peak * np.exp(-((yy - cy) ** 2 + (xx - cx) ** 2) / (2 * r * r))


def test_steps_are_nested_rings_round_the_shower():
    rate = _blob()
    doc = vector.decode(vector.to_vector(rate))
    assert doc["v"] == 1 and (doc["w"], doc["h"]) == (160, 120)
    steps = [k for k, _, _ in doc["l"]]
    assert steps == [k for k, (lo, _) in enumerate(SCALE, start=1) if lo <= 30.0]
    assert [c for _, c, _ in doc["l"]] == [SCALE[k - 1][1] for k in steps]
    for k, _, rings in doc["l"]:
        assert any(_inside(80.5, 60.5, r) for r in rings)  # centre lies in every step up to the peak
        assert not any(_inside(2.0, 2.0, r) for r in rings)  # far corner is dry


def test_radius_of_a_step_matches_the_field():
    rate = _blob(h=240, w=320, cy=120, cx=160, peak=30.0, r=25.0)
    doc = vector.decode(vector.to_vector(rate))
    lo = SCALE[0][0]
    want = 25.0 * np.sqrt(2 * np.log(30.0 / lo))  # rate == lo on this radius
    ring = max(doc["l"][0][2], key=len)
    got = np.hypot(ring[:, 0] - 160.5, ring[:, 1] - 120.5)
    assert abs(got.mean() - want) < 1.0 and got.std() < 0.5  # round, right size


def test_dry_field_and_noise():
    assert vector.decode(vector.to_vector(np.zeros((50, 60))))["l"] == []
    one = np.zeros((50, 60))
    one[10, 10] = 0.25  # a single barely wet pixel is noise, not a shower
    assert vector.decode(vector.to_vector(one))["l"] == []
    edge = np.full((50, 60), 5.0)  # rain up to the border closes at the edge of the grid
    doc = vector.decode(vector.to_vector(edge))
    assert doc["l"]
    assert _inside(30, 25, max(doc["l"][0][2], key=len))


def test_keys():
    assert vector.vec_key("radar/20261127T0955Z.png") == "vec/radar/20261127T0955Z.json"
    assert vector.png_key("vec/nowcast/a/b.json") == "nowcast/a/b.png"
    assert vector.zone_key("type/nowcast/a/b.png") == "vec/zone/nowcast/a/b.json"
    assert vector.png_key("vec/zone/nowcast/a/b.json") == "type/nowcast/a/b.png"


def test_outlines_are_pruned_with_their_png(tmp_path):
    from datetime import datetime, timezone

    from regenradar.pipeline import Settings, prune
    from regenradar.store import LocalStore

    st = LocalStore(tmp_path)
    for k in ("radar/20261127T0500Z.png", "radar/20261127T0955Z.png"):
        st.put(k, b"png", "image/png", "x")
        st.put(vector.vec_key(k), b"v", "application/json", "x", encoding="gzip")
        st.put(f"type/{k}", b"png", "image/png", "x")
        st.put(vector.zone_key(f"type/{k}"), b"z", "application/json", "x", encoding="gzip")
    st.put("vec/radar/20261127T0900Z.json", b"v", "application/json", "x")  # orphan (PNG never came)
    prune(st, datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc), Settings(), None)
    assert st.keys("vec/") == {"vec/radar/20261127T0955Z.json", "vec/zone/radar/20261127T0955Z.json"}
    assert st.keys("radar/") == {"radar/20261127T0955Z.png"}


def _area(rings):
    """Even-odd area of simple, non-crossing rings: holes run the other way round."""
    return abs(sum(0.5 * (np.dot(r[:, 0], np.roll(r[:, 1], -1)) - np.dot(r[:, 1], np.roll(r[:, 0], -1))) for r in rings))


def test_type_zones_reach_beyond_the_rain_and_keep_single_cells():
    from regenradar import inca, ptype

    nt = np.full((80, 100), inca.NT_RAIN, dtype=np.uint8)
    nt[:, 40:60] = inca.NT_MIX
    nt[:, 60:] = inca.NT_SNOW
    nt[20:24, 10:14] = inca.NT_FREEZING  # one 1 km cell must not vanish
    nt[50:54, 20:24] = inca.NT_HAIL
    doc = vector.decode(vector.encode(100, 80, [], vector.zone_layers(ptype.zones(nt), np.ones(nt.shape, bool))))
    z = {k: (steps, sym, rings) for k, steps, sym, rings in doc["z"]}
    assert list(z) == ["mix", "snow", "freezing", "hail"]  # painter's order
    assert z["mix"][1] == z["snow"][1] == "flake" and z["freezing"][1] is None and z["hail"][:2] == ([], "hail")
    # snow steps point to the rain steps with the same rate (0.2, 1 and 4 mm/h)
    assert [SCALE[k - 1][0] for k, _ in z["snow"][0]] == [0.2, *ptype.SNOW_STEPS]
    inside = lambda key, x, y: sum(_inside(x, y, r) for r in z[key][2]) % 2 == 1  # noqa: E731
    assert inside("mix", 50, 40) and inside("mix", 80, 40)  # nested: includes the snow
    assert not inside("snow", 50, 40) and inside("snow", 80, 40) and not inside("mix", 30, 40)
    assert inside("freezing", 12, 22) and inside("hail", 22, 52)
    assert _area(z["snow"][2]) - 40 * 80 - 16 < 40


def test_zones_cover_the_border_of_the_traced_window():
    from regenradar import inca, ptype

    win = (20, 60, 30, 90)
    rain = vector.decode(vector.to_vector(np.full((100, 120), 5.0), win))["l"][0][2][0]
    nt = np.full((100, 120), inca.NT_SNOW, dtype=np.uint8)
    zone = vector.decode(vector.encode(120, 100, [], vector.zone_layers(ptype.zones(nt), np.ones(nt.shape, bool), win)))["z"][0][3][0]
    assert (zone.min(axis=0) < rain.min(axis=0) - 2).all() and (zone.max(axis=0) > rain.max(axis=0) + 2).all()


def test_zones_stay_near_the_rain():
    from regenradar import inca, ptype

    nt = np.full((400, 400), inca.NT_SNOW, dtype=np.uint8)
    wet = np.zeros((400, 400), dtype=bool)
    wet[190:210, 190:210] = True
    zone = vector.decode(vector.encode(400, 400, [], vector.zone_layers(ptype.zones(nt), wet)))["z"][0][3]
    assert len(zone) == 1 and _inside(200, 200, zone[0]) and _inside(200 - vector.ZONE_REACH, 200, zone[0])
    assert not _inside(60, 200, zone[0])
    assert vector.zone_layers(ptype.zones(nt), np.zeros((400, 400), dtype=bool)) == []


def test_rain_files_have_no_zones():
    assert "z" not in vector.decode(vector.to_vector(_blob()))
