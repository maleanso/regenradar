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
    pr = sub.add_parser("profile", help="ICON-CH1 height profile tiles for the current hour (skips if present)")
    ptarget = pr.add_mutually_exclusive_group(required=True)
    ptarget.add_argument("--out", type=Path, help="local output directory")
    ptarget.add_argument("--r2", action="store_true", help="write to Cloudflare R2 (env R2_*)")
    pr.add_argument("--cache", type=Path, default=Path(os.environ.get("REGENRADAR_CACHE", Path.home() / ".cache" / "regenradar")))
    pr.add_argument("--force", action="store_true", help="rebuild even if the hour exists")
    sub.add_parser("inca-check", help="connect to the INCA SFTP server, check host key, read the newest RP file")
    args = p.parse_args(argv)
    if args.cmd == "inca-check":
        return inca_check()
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
                   with_nowcast=False if args.no_nowcast else None)
    print(f"radar new {rep.radar_new} (errors {rep.radar_errors}, pending {rep.radar_pending}), "
          f"nowcast new {rep.nowcast_new} (run {iso(rep.nowcast_run) if rep.nowcast_run else '-'}), "
          f"model new {rep.model_new} (run {iso(rep.model_run) if rep.model_run else '-'}), "
          f"deleted {rep.deleted}, {time.time() - t0:.1f} s")
    for n in rep.notes:
        print("note:", n)
    return 1 if rep.radar_errors and not rep.radar_new else 0


def inca_check() -> int:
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
