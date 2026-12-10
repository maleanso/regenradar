"""Point weather (meteocam IB-149): ICON-CH1 vertical profile for "now" as small binary tiles.

Per hour: newest run offering the current hour, multi-level fields (T, QV, P, U, V, CLC) fetched only from
layer 36 down (HTTP range), cut to Switzerland, interpolated to fixed heights every 500 ft and written as
tiles of 0.25° × 0.25°. Layout of a tile and of `profile/index.json`: docs/architektur.md («Profil»).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import eccodes
import numpy as np
from scipy.spatial import cKDTree

from . import __version__, http, icon
from .store import INDEX_CACHE, PNG_CACHE, Store

FT = 0.3048
LEVELS = 80                 # ICON-CH1 full levels, 1 = top
FIRST_LEVEL = 36            # levels 36 … 80 cover the ground up to > FL160 everywhere (docs/daten.md)
HEIGHTS_FT = np.arange(0, 16001, 500)
MISSING = -32768
CEILING_NONE_M = 20000.0    # CEILING ≈ 20'900 m means "no ceiling"

# Switzerland with margin; regular lat/lon grid (≈ 1.1 km × 0.95 km)
SOUTH, NORTH, WEST, EAST = 45.75, 48.0, 5.75, 10.75
DLAT, DLON = 0.01, 0.0125
TILE_DEG = 0.25
MAX_DIST_KM = 1.5

# multi-level: (STAC variable, name in the tile, scale, unit)
MULTI = ["T", "QV", "P", "U", "V", "CLC"]
PROF_VARS = [("t", 10, "°C"), ("td", 10, "°C"), ("u", 10, "m/s"), ("v", 10, "m/s"), ("clc", 1, "%")]
# single level: STAC variable → (name, scale, unit, converter)
SURF = {
    "T_2M": ("t2m", 10, "°C", lambda v: v - 273.15),
    "TD_2M": ("td2m", 10, "°C", lambda v: v - 273.15),
    "U_10M": ("u10m", 10, "m/s", None),
    "V_10M": ("v10m", 10, "m/s", None),
    "VMAX_10M": ("gust", 10, "m/s", None),
    "CEILING": ("ceiling", 0.1, "ft", lambda v: np.where(v >= CEILING_NONE_M, np.nan, v) / FT),  # ft MSL, stored in 10 ft
    "VIS": ("vis", 0.1, "m", None),                                                                    # stored in 10 m
    "CLCT": ("clct", 1, "%", None),
    "CLCL": ("clcl", 1, "%", None),
    "CLCM": ("clcm", 1, "%", None),
    "CLCH": ("clch", 1, "%", None),
    "HZEROCL": ("hzerocl", 0.1, "ft", lambda v: v / FT),
    "SNOWLMT": ("snowlmt", 0.1, "ft", lambda v: v / FT),
    "TOT_PREC": ("precip", 10, "mm/h", None),
}
EXTRA_SURF = [("hsurf", 0.1, "ft")]  # model ground, from the horizontal constants

_KEY = re.compile(r"^profile/(\d{8}T\d{4}Z)/")
_STAMP = "%Y%m%dT%H%MZ"


def stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime(_STAMP)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- grid


@dataclass(frozen=True)
class Grid:
    south: float = SOUTH
    west: float = WEST
    dlat: float = DLAT
    dlon: float = DLON
    rows: int = round((NORTH - SOUTH) / DLAT)
    cols: int = round((EAST - WEST) / DLON)
    tile: float = TILE_DEG

    @property
    def tile_rows(self) -> int:
        return round(self.tile / self.dlat)

    @property
    def tile_cols(self) -> int:
        return round(self.tile / self.dlon)

    def centres(self) -> tuple[np.ndarray, np.ndarray]:
        lat = self.south + (np.arange(self.rows) + 0.5) * self.dlat
        lon = self.west + (np.arange(self.cols) + 0.5) * self.dlon
        return np.meshgrid(lat, lon, indexing="ij")

    def tiles(self) -> list[tuple[int, int]]:
        return [(ty, tx) for ty in range(self.rows // self.tile_rows) for tx in range(self.cols // self.tile_cols)]

    def info(self) -> dict:
        return {"south": self.south, "west": self.west, "dlat": self.dlat, "dlon": self.dlon,
                "tile_deg": self.tile, "tile_rows": self.tile_rows, "tile_cols": self.tile_cols,
                "tiles_y": self.rows // self.tile_rows, "tiles_x": self.cols // self.tile_cols}


def nearest_cells(lon: np.ndarray, lat: np.ndarray, g: Grid) -> tuple[np.ndarray, np.ndarray]:
    """Index of the nearest ICON cell for every grid point (local km plane) and validity (≤ MAX_DIST_KM)."""
    lat0 = (g.south + g.rows * g.dlat / 2)
    kx = 111.32 * np.cos(np.radians(lat0))
    box = (lat > g.south - 0.1) & (lat < g.south + g.rows * g.dlat + 0.1) & \
          (lon > g.west - 0.1) & (lon < g.west + g.cols * g.dlon + 0.1)
    cand = np.flatnonzero(box)
    tree = cKDTree(np.column_stack([lon[cand] * kx, lat[cand] * 111.32]))
    glat, glon = g.centres()
    dist, i = tree.query(np.column_stack([glon.ravel() * kx, glat.ravel() * 111.32]), k=1, workers=-1)
    return cand[i].reshape(glat.shape).astype(np.int32), (dist <= MAX_DIST_KM).reshape(glat.shape)


# ---------------------------------------------------------------- physics


def dewpoint_c(q: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Dew point (°C) from specific humidity (kg/kg) and pressure (Pa), Magnus over water."""
    e = np.maximum(q * p / (0.622 + 0.378 * q), 1e-3)
    a = np.log(e / 611.2)
    return 243.12 * a / (17.62 - a)


def interp_heights(z: np.ndarray, vals: np.ndarray, targets_m: np.ndarray, ground: np.ndarray | None = None) -> np.ndarray:
    """Linear interpolation of level values to fixed heights.

    z, vals: (levels, points), levels ordered top → bottom (z decreasing). Between the model ground and the
    lowest level (≈ 10 m) the lowest value is used; below the ground or above the top level → NaN.
    Returns (targets, points)."""
    n, pts = z.shape
    out = np.full((len(targets_m), pts), np.nan, dtype=np.float32)
    cols = np.arange(pts)
    for j, h in enumerate(targets_m):
        above = (z >= h).sum(axis=0)          # levels at or above h (z decreasing)
        k = above - 1                         # last level at/above h
        ok = (above >= 1) & (above < n)
        floor = z[-1] if ground is None else np.minimum(ground, z[-1])
        exact_bottom = (above == n) & (h >= floor - 1e-6)
        kk = np.clip(k, 0, n - 2)
        z1, z2 = z[kk, cols], z[kk + 1, cols]
        v1, v2 = vals[kk, cols], vals[kk + 1, cols]
        w = np.where(z1 != z2, (z1 - h) / np.where(z1 != z2, z1 - z2, 1), 0)
        res = v1 + (v2 - v1) * w
        out[j] = np.where(ok, res, np.where(exact_bottom, vals[-1], np.nan))
    return out


def encode(values: np.ndarray, scale: float) -> np.ndarray:
    v = np.round(np.asarray(values, dtype=np.float64) * scale)
    v = np.where(np.isfinite(v), np.clip(v, -32767, 32767), MISSING)
    return v.astype("<i2")


# ---------------------------------------------------------------- data access


def _search(variable: str, **kw) -> list[dict]:
    body = {"collections": [icon.COLLECTION], "forecast:variable": variable, "forecast:perturbed": False, "limit": 100}
    body.update(kw)
    return http.post_json(f"{http.STAC_URL}/search", body).get("features", [])


def _href(feat: dict) -> str:
    return next(iter(feat["assets"].values()))["href"]


def find_run(valid: datetime, max_age_h: int = 12) -> tuple[datetime, int] | None:
    """Newest run that offers `valid` for T and CEILING (both published last)."""
    for back in range(0, max_age_h + 1):
        run = valid - timedelta(hours=back)
        if run.hour % 3:
            continue
        h = back
        hz = f"P{h // 24}DT{h % 24:02d}H00M00S"
        ref = run.strftime("%Y-%m-%dT%H:%M:%SZ")
        if all(_search(v, **{"forecast:reference_datetime": ref, "forecast:horizon": hz}) for v in ("T", "CLC", "CEILING")):
            return run, h
    return None


def file_url(variable: str, run: datetime, horizon: int) -> str:
    feats = _search(variable, **{"forecast:reference_datetime": run.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                 "forecast:horizon": f"P{horizon // 24}DT{horizon % 24:02d}H00M00S"})
    if not feats:
        raise LookupError(f"{variable} +{horizon} h of run {iso(run)} not published")
    return _href(feats[0])


def _range(url: str, start: int, end: int | None = None) -> tuple[bytes, int]:
    rng = f"bytes={start}-" if end is None else f"bytes={start}-{end}"
    r = http.session().get(url, headers={"Range": rng}, timeout=600)
    r.raise_for_status()
    total = int(r.headers.get("Content-Range", "/0").rsplit("/", 1)[-1] or 0)
    if r.status_code == 200:  # server ignored the range
        return r.content[start:] if end is None else r.content[start:end + 1], len(r.content)
    return r.content, total


def lower_levels(url: str, cells: np.ndarray, first: int = FIRST_LEVEL) -> np.ndarray:
    """Levels first … 80 of a multi-level file, only at `cells`. Returns (levels, cells) float32."""
    head, total = _range(url, 0, 15)
    length = int.from_bytes(head[8:16], "big")
    if head[:4] != b"GRIB" or total != LEVELS * length:
        data = http.get_bytes(url)            # messages not of equal length → whole file
        msgs = icon.split_messages(data)
    else:
        data, _ = _range(url, (first - 1) * length)
        msgs = [data[i:i + length] for i in range(0, len(data), length)]
    out = {}
    for m in msgs:
        h = eccodes.codes_new_from_message(m)
        try:
            lev = eccodes.codes_get(h, "level")
            if lev >= first:
                v = eccodes.codes_get_values(h)
                if eccodes.codes_get(h, "bitmapPresent"):
                    v = np.where(v == eccodes.codes_get(h, "missingValue"), np.nan, v)
                out[lev] = v[cells].astype(np.float32)
        finally:
            eccodes.codes_release(h)
    missing = [k for k in range(first, LEVELS + 1) if k not in out]
    if missing:
        raise ValueError(f"levels {missing[:3]}… missing in {url.split('?')[0]}")
    return np.array([out[k] for k in range(first, LEVELS + 1)])


def single(url: str, cells: np.ndarray) -> np.ndarray:
    data = http.get_bytes(url)
    h = eccodes.codes_new_from_message(icon.split_messages(data)[0])
    try:
        v = eccodes.codes_get_values(h).astype(np.float64)
        if eccodes.codes_get(h, "bitmapPresent"):
            v[v == eccodes.codes_get(h, "missingValue")] = np.nan
        return v[cells]
    finally:
        eccodes.codes_release(h)


class Constants:
    """Cell coordinates, model ground and layer heights (vertical constants, 172 MB → cached cut-outs)."""

    def __init__(self, cache: Path, g: Grid):
        self.cache, self.g = cache, g

    def load(self) -> dict:
        path = self.cache / f"profile_consts_{FIRST_LEVEL}_{self.g.rows}x{self.g.cols}.npz"
        if path.exists():
            z = np.load(path)
            return {k: z[k] for k in z.files}
        coll = http.get_json(f"{http.STAC_URL}/collections/{icon.COLLECTION}")
        hdata = http.get_bytes(coll["assets"][icon.CONSTANTS_ASSET]["href"])
        lon = lat = hs = None
        uuid = ""
        for m in icon.split_messages(hdata):
            h = eccodes.codes_new_from_message(m)
            try:
                name = eccodes.codes_get(h, "shortName").lower()
                if name in ("tlon", "clon"):
                    lon, uuid = eccodes.codes_get_values(h), eccodes.codes_get(h, "uuidOfHGrid")
                elif name in ("tlat", "clat"):
                    lat = eccodes.codes_get_values(h)
                elif name in ("h", "hsurf"):
                    hs = eccodes.codes_get_values(h)
            finally:
                eccodes.codes_release(h)
        if lon is None or lat is None or hs is None:
            raise ValueError("lon/lat/h missing in ICON horizontal constants")
        index, valid = nearest_cells(lon, lat, self.g)
        cells = np.unique(index[valid])
        pos = np.searchsorted(cells, index)          # grid point → column in the cut-out
        pos[~valid] = 0
        vdata = http.get_bytes(coll["assets"]["vertical_constants_icon-ch1-eps.grib2"]["href"])
        half = {}
        for m in icon.split_messages(vdata):
            h = eccodes.codes_new_from_message(m)
            try:
                half[eccodes.codes_get(h, "level")] = eccodes.codes_get_values(h)[cells]
            finally:
                eccodes.codes_release(h)
        hhl = np.array([half[k] for k in range(FIRST_LEVEL, LEVELS + 2)])   # half levels 36 … 81
        zfull = ((hhl[:-1] + hhl[1:]) / 2).astype(np.float32)                 # full levels 36 … 80
        out = {"cells": cells, "pos": pos.astype(np.int32), "valid": valid, "zfull": zfull,
               "hsurf": hs[cells].astype(np.float32), "uuid": np.array(uuid)}
        self.cache.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, **out)
        return out


# ---------------------------------------------------------------- build


@dataclass
class Fields:
    """Everything on the cut-out cells (columns = unique ICON cells)."""
    zfull: np.ndarray                  # (L, C) m
    prof: dict[str, np.ndarray]        # name → (L, C)
    surf: dict[str, np.ndarray] = field(default_factory=dict)   # name → (C,) already in output units
    ground: np.ndarray | None = None   # (C,) model ground in m


def build(fields: Fields, pos: np.ndarray, valid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Profile (vars, heights, rows, cols) and surface (vars, rows, cols), float32 with NaN."""
    targets = HEIGHTS_FT * FT
    prof_cells = np.stack([interp_heights(fields.zfull, fields.prof[n], targets, fields.ground) for n, _, _ in PROF_VARS])
    prof = prof_cells[:, :, pos]
    prof[:, :, ~valid] = np.nan
    names = [s[0] for s in SURF.values()] + [e[0] for e in EXTRA_SURF]
    surf = np.stack([fields.surf[n] for n in names])[:, pos].astype(np.float32)
    surf[:, ~valid] = np.nan
    return prof, surf


def scales() -> tuple[list[float], list[float]]:
    return [s for _, s, _ in PROF_VARS], [s[1] for s in SURF.values()] + [e[1] for e in EXTRA_SURF]


def tile_bytes(prof: np.ndarray, surf: np.ndarray, g: Grid, ty: int, tx: int) -> bytes:
    """int16 LE: profile [var][height][row][col], then surface [var][row][col]; rows south → north."""
    r0, c0 = ty * g.tile_rows, tx * g.tile_cols
    sl = (slice(r0, r0 + g.tile_rows), slice(c0, c0 + g.tile_cols))
    ps, ss = scales()
    parts = [encode(prof[i][:, sl[0], sl[1]], s) for i, s in enumerate(ps)]
    parts += [encode(surf[i][sl], s) for i, s in enumerate(ss)]
    return b"".join(p.tobytes() for p in parts)


def index_doc(g: Grid, run: datetime, valid: datetime, horizon: int, generated: datetime) -> dict:
    return {
        "version": 1,
        "generator": f"regenradar {__version__}",
        "generated": iso(generated),
        "source": "Source: MeteoSwiss",
        "model": "ICON-CH1-EPS (Kontrolllauf)",
        "run": iso(run),
        "valid": iso(valid),
        "horizon_h": horizon,
        "url": f"{stamp(valid)}/",
        "note": "Modellwerte, keine Messung. Kein offizielles Flugwetterprodukt – nur für Versuchszwecke.",
        "grid": g.info(),
        "heights_ft": HEIGHTS_FT.tolist(),
        "missing": MISSING,
        "profile": [{"name": n, "scale": s, "unit": u} for n, s, u in PROF_VARS],
        "surface": [{"name": v[0], "scale": v[1], "unit": v[2]} for v in SURF.values()]
                   + [{"name": n, "scale": s, "unit": u} for n, s, u in EXTRA_SURF],
        "layout": "int16 little-endian; profile[var][height][row][col], then surface[var][row][col]; "
                  "row 0 = south edge of the tile; value / scale = unit; missing = no data",
    }


# ---------------------------------------------------------------- run


@dataclass
class ProfileReport:
    valid: datetime | None = None
    run: datetime | None = None
    tiles: int = 0
    deleted: int = 0
    skipped: str = ""


def current_hour(now: datetime) -> datetime:
    return (now + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)


def run_profile(store: Store, cache: Path, now: datetime | None = None, keep: int = 2,
                force: bool = False, log=print) -> ProfileReport:
    now = now or datetime.now(timezone.utc)
    g = Grid()
    rep = ProfileReport(valid=current_hour(now))
    existing = store.keys("profile/")
    stamps = sorted({m.group(1) for k in existing if (m := _KEY.match(k))})
    if stamp(rep.valid) in stamps and not force:
        rep.skipped = "aktuelle Stunde schon vorhanden"
        return rep
    found = find_run(rep.valid)
    if not found:
        rep.skipped = "kein Lauf für die aktuelle Stunde publiziert"
        return rep
    rep.run, horizon = found
    c = Constants(cache, g).load()
    cells = c["cells"]
    log(f"profile: run {iso(rep.run)} +{horizon} h, {len(cells)} cells")
    raw = {v: lower_levels(file_url(v, rep.run, horizon), cells) for v in MULTI}
    prof = {
        "t": raw["T"] - 273.15,
        "td": dewpoint_c(raw["QV"], raw["P"]),
        "u": raw["U"], "v": raw["V"], "clc": raw["CLC"],
    }
    surf = {}
    for var, (name, _, _, conv) in SURF.items():
        if var == "TOT_PREC":
            cur = single(file_url(var, rep.run, horizon), cells)
            prev = single(file_url(var, rep.run, horizon - 1), cells) if horizon > 0 else None
            surf[name] = icon.hourly(prev, cur)
            continue
        v = single(file_url(var, rep.run, horizon), cells)
        surf[name] = conv(v) if conv else v
    surf["hsurf"] = c["hsurf"].astype(np.float64) / FT
    p, s = build(Fields(c["zfull"], prof, surf, ground=c["hsurf"]), c["pos"], c["valid"])
    base = f"profile/{stamp(rep.valid)}/"
    for ty, tx in g.tiles():
        store.put(f"{base}{ty}_{tx}.bin", tile_bytes(p, s, g, ty, tx), "application/octet-stream", PNG_CACHE)
        rep.tiles += 1
    doc = index_doc(g, rep.run, rep.valid, horizon, datetime.now(timezone.utc))
    store.put("profile/index.json", json.dumps(doc, separators=(",", ":")).encode(), "application/json", INDEX_CACHE)
    old = sorted(set(stamps) | {stamp(rep.valid)})[:-keep]
    gone = [k for k in existing if (m := _KEY.match(k)) and m.group(1) in old]
    if gone:
        store.delete(gone)
    rep.deleted = len(gone)
    return rep
