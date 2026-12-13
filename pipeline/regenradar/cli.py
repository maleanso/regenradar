"""Command line: `regenradar run --out ./out` (local) or `regenradar run --r2` (Cloudflare R2);
`regenradar inca-check` tests the INCA SFTP access without writing anything;
`regenradar profile --r2` writes the hourly ICON height profile tiles (meteocam IB-149)."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from . import inca, profile
from .pipeline import Settings, iso, run_once
from .store import LocalStore, R2Store


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="regenradar")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="fetch new data, render frames, write index.json, prune")
    target = r.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path, help="local output directory")
    target.add_argument("--r2", action="store_true", help="write to Cloudflare R2 (env R2_*)")
    r.add_argument("--cache", type=Path, default=Path(os.environ.get("REGENRADAR_CACHE", Path.home() / ".cache" / "regenradar")),
                   help="cache for grid indexes and ICON constants")
    r.add_argument("--no-model", action="store_true", help="no ICON frames")
    r.add_argument("--no-nowcast", action="store_true", help="no INCA frames (also off without INCA_SSH_KEY)")
    r.add_argument("--no-type", action="store_true", help="no precipitation type images (INCA NT)")
    pr = sub.add_parser("profile", help="ICON-CH1 height profile tiles for the current hour (skips if present)")
    ptarget = pr.add_mutually_exclusive_group(required=True)
    ptarget.add_argument("--out", type=Path, help="local output directory")
    ptarget.add_argument("--r2", action="store_true", help="write to Cloudflare R2 (env R2_*)")
    pr.add_argument("--cache", type=Path, default=Path(os.environ.get("REGENRADAR_CACHE", Path.home() / ".cache" / "regenradar")))
    pr.add_argument("--force", action="store_true", help="rebuild even if the hour exists")
    ic = sub.add_parser("inca-check", help="connect to the INCA SFTP server, check host key, read the newest RP file")
    ic.add_argument("--preview", type=Path, help="also render rain + type images of the newest run into this folder")
    args = p.parse_args(argv)
    if args.cmd == "inca-check":
        return inca_check(args.preview)
    if args.cmd == "profile":
        t0 = time.time()
        rep = profile.run_profile(LocalStore(args.out) if args.out else R2Store(), args.cache, force=args.force)
        if rep.skipped:
            print(f"profile {iso(rep.valid)}: {rep.skipped}")
        else:
            print(f"profile {iso(rep.valid)} from run {iso(rep.run)}: {rep.tiles} tiles, deleted {rep.deleted}, "
                  f"{time.time() - t0:.1f} s")
        return 0

    store = LocalStore(args.out) if args.out else R2Store()
    t0 = time.time()
    rep = run_once(store, args.cache, s=Settings(), with_model=not args.no_model,
                   with_nowcast=False if args.no_nowcast else None, with_type=False if args.no_type else None)
    print(f"radar new {rep.radar_new} (errors {rep.radar_errors}, pending {rep.radar_pending}), "
          f"nowcast new {rep.nowcast_new} (run {iso(rep.nowcast_run) if rep.nowcast_run else '-'}), "
          f"type new {rep.type_new}, model new {rep.model_new} (run {iso(rep.model_run) if rep.model_run else '-'}), "
          f"deleted {rep.deleted}, {time.time() - t0:.1f} s")
    for n in rep.notes:
        print("note:", n)
    return 1 if rep.radar_errors and not rep.radar_new else 0


def inca_check(preview: Path | None = None) -> int:
    if not inca.configured():
        print(f"{inca.KEY_ENV} not set")
        return 2
    t0 = time.time()
    with inca.Sftp() as conn:
        print(f"host key {conn.host_key} (pinned, matches)")
        names = conn.names()
        found = inca.newest(names)
        print(f"{len(names)} entries, newest RP: {found[1] if found else '-'}")
        if not found:
            return 1
        data = conn.get(found[1])
    fld = inca.read_field(data)
    print(f"read {len(data) / 1e6:.1f} MB: {len(fld.times)} steps {iso(fld.times[0])} … {iso(fld.times[-1])}, "
          f"grid {fld.rate.shape[2]}×{fld.rate.shape[1]} @ {fld.dx:.0f} m, max {float(fld.rate[0].max()):.1f} mm/h, "
          f"{time.time() - t0:.1f} s")
    return type_check(preview)


def type_check(preview: Path | None = None) -> int:
    """IB-257: read the NT file of the same run as the newest RP file and print what it holds."""
    import numpy as np

    with inca.Sftp() as conn:
        names = conn.names()
        runs = inca.type_runs(names)
        print(f"NT files: {len(runs)}" + (f", {inca.iso_span(runs)}" if runs else ""))
        if not runs:
            return 1
        rp = inca.newest(names)
        run = rp[0] if rp and rp[0] in runs else max(runs)
        nt = inca.read_type(conn.get(runs[run]))
        fld = inca.read_field(conn.get(inca.newest(names)[1])) if rp and rp[0] == run else None
    print(f"NT {runs[run]}: long_name {nt.long_name!r}")
    print(f"  {len(nt.times)} steps {iso(nt.times[0])} … {iso(nt.times[-1])}, grid {nt.cls.shape[2]}×{nt.cls.shape[1]} "
          f"x0 {nt.x0:.0f} y0 {nt.y0:.0f} dx {nt.dx:.0f} dy {nt.dy:.0f}")
    for i in (0, 6, 12, 36, 72):
        if i < len(nt.times):
            u, c = np.unique(nt.cls[i], return_counts=True)
            print(f"  step {i:2d} {iso(nt.times[i])}: " + ", ".join(f"{int(a)}:{int(b)}" for a, b in zip(u, c)))
    if fld is not None:
        for i in (0, 12):
            wet = np.nan_to_num(fld.rate[i]) >= 0.2
            typed = (nt.cls[i] >= 1) & (nt.cls[i] <= 5)
            print(f"  step {i}: RP>=0.2 {int(wet.sum())}, typed {int(typed.sum())}, both {int((wet & typed).sum())}, "
                  f"same grid {fld.x0 == nt.x0 and fld.y0 == nt.y0}")
        if preview:
            from . import ptype, smooth
            from .pipeline import Settings
            from .render import to_png

            s = Settings()
            smp = smooth.Sampler(inca.geometry(fld), s.grid)
            idx = ptype.TypeIndex(nt, s.grid)
            preview.mkdir(parents=True, exist_ok=True)
            for i in (0, 12, 36):
                rate = smp.sample(fld.rate[i].astype(np.float64))
                t = ptype.classify(rate, idx.sample(nt.cls[i]))
                (preview / f"rain_{i:02d}.png").write_bytes(to_png(rate))
                r = ptype.render(t, always_type=True)
                for part in ("type", "flake", "hail"):
                    if getattr(r, part):
                        (preview / f"{part}_{i:02d}.png").write_bytes(getattr(r, part))
                u, c = np.unique(t, return_counts=True)
                print(f"  preview step {i}: " + ", ".join(f"T{int(a)}:{int(b)}" for a, b in zip(u, c)))
            (preview / "bounds.txt").write_text(str(s.grid.bounds_latlon()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
