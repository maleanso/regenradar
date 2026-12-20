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


def test_type_classes_as_areas():
    cls = np.zeros((60, 60), dtype=np.uint8)
    cls[10:30, 10:30] = 2
    doc = vector.decode(vector.encode(60, 60, vector.class_layers(cls, {2: "#CBDBDA", 3: "#A7BDBC"})))
    assert [(k, c) for k, c, _ in doc["l"]] == [(2, "#CBDBDA")]
    assert _inside(20, 20, doc["l"][0][2][0]) and not _inside(45, 45, doc["l"][0][2][0])


def test_keys():
    assert vector.vec_key("radar/20261127T0955Z.png") == "vec/radar/20261127T0955Z.json"
    assert vector.png_key("vec/nowcast/a/b.json") == "nowcast/a/b.png"


def test_outlines_are_pruned_with_their_png(tmp_path):
    from datetime import datetime, timezone

    from regenradar.pipeline import Settings, prune
    from regenradar.store import LocalStore

    st = LocalStore(tmp_path)
    for k in ("radar/20261127T0500Z.png", "radar/20261127T0955Z.png"):
        st.put(k, b"png", "image/png", "x")
        st.put(vector.vec_key(k), b"v", "application/json", "x", encoding="gzip")
    st.put("vec/radar/20261127T0900Z.json", b"v", "application/json", "x")  # orphan (PNG never came)
    prune(st, datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc), Settings(), None)
    assert st.keys("vec/") == {"vec/radar/20261127T0955Z.json"}
    assert st.keys("radar/") == {"radar/20261127T0955Z.png"}
