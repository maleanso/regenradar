"""INCA nowcast (RP, radar based precipitation rate) from the MeteoSwiss SFTP server.

Access was ordered on 08.12.2026 (ticket INC000002382281): key-only login, files in the home
directory, new file every 5 min, kept for 48 h. Format verified on a real file (docs/daten.md):
NetCDF4 (read with h5py), RP float32 mm/h (time, chy, chx), 73 steps of 5 min (0 … +6 h),
1 km grid in LV03 (EPSG:21781), cell centres in `chx`/`chy`, y ascending (row 0 = south).
"""

from __future__ import annotations

import base64
import hashlib
import io
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import h5py
import numpy as np
from pyproj import Transformer

from .grid import TargetGrid

HOST = "sftpnew.meteoswiss.ch"
PORT = 22
USER = "sftp_ogd_ro"
# Read from Chris' Mac on 09.12.2026 (MeteoSwiss publishes no fingerprint). A different key aborts
# the run: compare it once from GitHub Actions (`regenradar inca-check`) before trusting it there.
HOST_KEY_SHA256 = "SHA256:5H3HZqBMLmHpysTR2FC+ZvAMfZvuLRHJDxNojjzbe0I"
KEY_ENV = "INCA_SSH_KEY"  # private key text (OpenSSH format), GitHub secret
KEY_FILE_ENV = "INCA_SSH_KEY_FILE"  # alternative for local runs: path to the key file

_NAME = re.compile(r"^RP_INCA_(\d{12})\.nc$")
_TYPE_NAME = re.compile(r"^NT_INCA_(\d{12})\.nc$")

# NT classes (attribute long_name of the NetCDF variable, verified on files – docs/daten.md)
NT_NONE, NT_RAIN, NT_MIX, NT_SNOW, NT_FREEZING, NT_HAIL = 0, 1, 2, 3, 4, 5
_UNITS = re.compile(r"^seconds since (\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?)")


def parse_name(name: str) -> datetime | None:
    """`RP_INCA_202612091625.nc` → 2026-12-09 16:25 UTC (analysis time of the run)."""
    m = _NAME.match(name)
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y%m%d%H%M").replace(tzinfo=timezone.utc)


def newest(names: list[str]) -> tuple[datetime, str] | None:
    runs = [(t, n) for n in names if (t := parse_name(n)) is not None]
    return max(runs) if runs else None


def parse_type_name(name: str) -> datetime | None:
    """`NT_INCA_202612091625.nc` → 2026-12-09 16:25 UTC."""
    m = _TYPE_NAME.match(name)
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y%m%d%H%M").replace(tzinfo=timezone.utc)


def type_name(run: datetime) -> str:
    return f"NT_INCA_{run:%Y%m%d%H%M}.nc"


def iso_span(runs: dict[datetime, str]) -> str:
    return f"{min(runs):%Y-%m-%d %H:%M} … {max(runs):%Y-%m-%d %H:%M} UTC"


def type_runs(names: list[str]) -> dict[datetime, str]:
    return {t: n for n in names if (t := parse_type_name(n)) is not None}


def fingerprint(key_bytes: bytes) -> str:
    """OpenSSH style SHA256 fingerprint of a public host key blob."""
    return "SHA256:" + base64.b64encode(hashlib.sha256(key_bytes).digest()).decode().rstrip("=")


def configured() -> bool:
    return bool(os.environ.get(KEY_ENV) or os.environ.get(KEY_FILE_ENV))


def _private_key():
    import paramiko

    text = os.environ.get(KEY_ENV)
    if not text and os.environ.get(KEY_FILE_ENV):
        text = Path(os.environ[KEY_FILE_ENV]).expanduser().read_text()
    if not text:
        raise RuntimeError(f"{KEY_ENV} not set")
    text = text.replace("\r\n", "\n").strip() + "\n"
    return paramiko.Ed25519Key.from_private_key(io.StringIO(text))


class Sftp:
    """Key-only SFTP session with a pinned host key."""

    def __init__(self, timeout: float = 30.0):
        self.timeout = timeout
        self.transport = None
        self.sftp = None
        self.host_key = ""

    def __enter__(self) -> "Sftp":
        import paramiko

        t = paramiko.Transport((HOST, PORT))
        t.banner_timeout = self.timeout
        t.start_client(timeout=self.timeout)
        self.transport = t
        self.host_key = fingerprint(t.get_remote_server_key().asbytes())
        if self.host_key != HOST_KEY_SHA256:
            raise RuntimeError(f"INCA host key mismatch: got {self.host_key}, expected {HOST_KEY_SHA256}")
        t.auth_publickey(USER, _private_key())
        self.sftp = paramiko.SFTPClient.from_transport(t)
        self.sftp.get_channel().settimeout(self.timeout)
        return self

    def __exit__(self, *exc) -> None:
        if self.sftp:
            self.sftp.close()
        if self.transport:
            self.transport.close()

    def names(self) -> list[str]:
        return self.sftp.listdir(".")

    def get(self, name: str) -> bytes:
        buf = io.BytesIO()
        self.sftp.getfo(name, buf)
        return buf.getvalue()


@dataclass(frozen=True)
class NowcastField:
    run: datetime  # analysis time (UTC)
    times: list[datetime]  # valid time of every step
    rate: np.ndarray  # mm/h, NaN = no data, shape (steps, rows, cols), row 0 = south
    x0: float  # LV03 easting of the first cell centre
    y0: float  # LV03 northing of the first cell centre
    dx: float
    dy: float


def _attr(v) -> str:
    return v.decode() if isinstance(v, bytes) else str(v)


def read_field(data: bytes) -> NowcastField:
    with h5py.File(io.BytesIO(data), "r") as f:
        x = f["chx"][()].astype(np.float64)
        y = f["chy"][()].astype(np.float64)
        secs = f["time"][()].astype(np.float64)
        m = _UNITS.match(_attr(f["time"].attrs["units"]))
        if not m:
            raise ValueError(f"unexpected time units {_attr(f['time'].attrs['units'])!r}")
        base = datetime.fromisoformat(m.group(1).replace("T", " ")).replace(tzinfo=timezone.utc)
        rp = f["RP"]
        unit = _attr(rp.attrs.get("units", ""))
        if unit != "mm/h":
            raise ValueError(f"unexpected RP unit {unit!r}")
        rate = rp[()].astype(np.float32)
        fill = rp.attrs.get("_FillValue")
        if fill is not None:
            rate[rate == np.float32(np.asarray(fill).ravel()[0])] = np.nan
        rate[rate < 0] = np.nan
        crs = _attr(f.attrs.get("crs", "EPSG:21781"))
    if crs != "EPSG:21781":
        raise ValueError(f"unexpected INCA crs {crs!r}")
    if rate.shape != (len(secs), len(y), len(x)):
        raise ValueError(f"unexpected RP shape {rate.shape}")
    dx, dy = float(x[1] - x[0]), float(y[1] - y[0])
    times = [base + timedelta(seconds=float(s)) for s in secs]
    return NowcastField(base, times, rate, float(x[0]), float(y[0]), dx, dy)


@dataclass(frozen=True)
class TypeField:
    run: datetime
    times: list[datetime]
    cls: np.ndarray  # uint8 NT class 0…5, 255 = no data, shape (steps, rows, cols), row 0 = south
    x0: float
    y0: float
    dx: float
    dy: float
    long_name: str


def read_type(data: bytes, first_only: bool = False) -> TypeField:
    """Read an NT_INCA file (precipitation type for RP, same grid and time axis as RP).
    `first_only` reads only step 0 (analysis) – enough for radar frames."""
    with h5py.File(io.BytesIO(data), "r") as f:
        x = f["chx"][()].astype(np.float64)
        y = f["chy"][()].astype(np.float64)
        secs = f["time"][()].astype(np.float64)
        m = _UNITS.match(_attr(f["time"].attrs["units"]))
        if not m:
            raise ValueError(f"unexpected time units {_attr(f['time'].attrs['units'])!r}")
        base = datetime.fromisoformat(m.group(1).replace("T", " ")).replace(tzinfo=timezone.utc)
        nt = f["NT"]
        long_name = _attr(nt.attrs.get("long_name", ""))
        raw = (nt[0:1] if first_only else nt[()]).astype(np.float32)
        fill = nt.attrs.get("_FillValue")
    bad = ~np.isfinite(raw) | (raw < 0) | (raw > NT_HAIL)
    if fill is not None:
        bad |= raw == np.float32(np.asarray(fill).ravel()[0])
    cls = np.where(bad, 255, np.rint(np.nan_to_num(raw))).astype(np.uint8)
    if first_only:
        secs = secs[:1]
    if cls.shape != (len(secs), len(y), len(x)):
        raise ValueError(f"unexpected NT shape {cls.shape}")
    dx, dy = float(x[1] - x[0]), float(y[1] - y[0])
    times = [base + timedelta(seconds=float(s)) for s in secs]
    return TypeField(base, times, cls, float(x[0]), float(y[0]), dx, dy, long_name)


def geometry(field: NowcastField):
    """Source geometry for smooth sampling (cell centres, row 0 = south)."""
    from .smooth import Geometry

    _, rows, cols = field.rate.shape
    return Geometry("EPSG:21781", field.x0, field.y0, field.dx, field.dy, rows, cols)


def _index(field: NowcastField, grid: TargetGrid) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    mx, my = grid.centres()
    to_lv03 = Transformer.from_crs("EPSG:3857", "EPSG:21781", always_xy=True)
    e, n = to_lv03.transform(mx, my)
    col = np.rint((e - field.x0) / field.dx).astype(np.int64)  # nearest cell centre
    row = np.rint((n - field.y0) / field.dy).astype(np.int64)
    _, rows, cols = field.rate.shape
    inside = (col >= 0) & (col < cols) & (row >= 0) & (row < rows)
    return row.clip(0, rows - 1), col.clip(0, cols - 1), inside


class Resampler:
    """Nearest-neighbour lookup onto the target grid, cached like the radar index."""

    def __init__(self, field: NowcastField, grid: TargetGrid, cache: Path | None = None):
        _, rows, cols = field.rate.shape
        key = f"inca_{grid.key()}_{int(field.x0)}_{int(field.y0)}_{rows}x{cols}.npz"
        path = cache / key if cache else None
        if path and path.exists():
            z = np.load(path)
            self.row, self.col, self.inside = z["row"], z["col"], z["inside"]
        else:
            self.row, self.col, self.inside = _index(field, grid)
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(path, row=self.row.astype(np.int32), col=self.col.astype(np.int32), inside=self.inside)
        self.field = field

    def step(self, i: int) -> np.ndarray:
        out = self.field.rate[i][self.row, self.col].astype(np.float64)
        out[~self.inside] = np.nan
        return out
