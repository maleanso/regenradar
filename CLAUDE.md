# CLAUDE.md – regenradar

Project rules and current status for Claude. Read this file and `ROADMAP.md` at the start of every session.

## What this is

Data pipeline for a Switzerland-wide precipitation layer based on MeteoSwiss Open Data:
radar (measured, −3 h … now) and INCA nowcast (forecast, now … +6 h, SFTP, ADR 0003). The pipeline turns the
source files into transparent PNG images (Web Mercator) plus an `index.json` with time stamps.

**No own frontend.** The images are shown as a layer «Regen» in the map of
[maleanso/meteocam](https://github.com/maleanso/meteocam) (Leaflet). meteocam only reads the
public images via URL; the two repos stay independent.

Owner: Chris (maleanso). Repo is **public**, **no licence** (all rights reserved) – do not add a LICENSE file.

## Working rules (from the owner – always follow)

- Answer Chris in **German** (Swiss spelling, no «ß»).
- Explain steps in **small portions, one at a time** (he may need to upload a screenshot between steps).
- **No app code without the word «entwickle»** from Chris. Docs, plans and questions are fine.
- **Nothing lands on `main` without the word «deploy»** from Chris. Work on feature branches.
- Read `CLAUDE.md` and `ROADMAP.md` at the start of every session.
- Changes in meteocam (the «Regen» layer) follow meteocam's own rules and CLAUDE.md.

## Conventions

- Code, code comments, commit messages: **English**. Docs and UI texts: **German**.
- Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `test:`, `refactor:`, `ci:`), scopes `pipeline`, `docs`, `ci`.
- Semantic Versioning, `CHANGELOG.md` (Keep a Changelog), tag `vX.Y.Z` on every release – set automatically by `.github/workflows/auto-tag.yml` (release commit must be named `chore: release vX.Y.Z`, CHANGELOG heading `## [X.Y.Z] - date`).
- Architecture decisions as short ADRs in `docs/entscheide/`.
- Tests with pytest, small sample files in `pipeline/tests/data/`.
- Python only; no libraries with licence fees or watermarks (e.g. no WeatherLayers GL).

## Data and attribution

- Source must always be shown: **«Source: MeteoSwiss»** (CC BY).
- Colour scale: **same steps as MeteoSwiss** (mandatory, values documented in `docs/daten.md`).
- Note in every view: **not an official aviation weather product**.
- Formats, grids, projection and units are verified on real files and documented in `docs/daten.md`
  **before** processing is built.

## Security

- No secrets in the repo. R2 credentials only as GitHub Actions secrets; locally `.env` (gitignored), template `.env.example`.
- Public repo: workflows from forks get no secrets – keep it that way.
- The radar bucket is public-read and contains only derived MeteoSwiss images. meteocam's camera bucket stays private and is never touched by this repo.

## Architecture (short – details in docs/architektur.md)

- `/pipeline` – Python job: fetch newest files via STAC, convert to mm/h, reproject to EPSG:3857, render PNG with MeteoSwiss colour scale, write `index.json`, delete images outside −3 h.
- Runs every 5–10 min via GitHub Actions cron (ADR 0001).
- Output: own Cloudflare R2 bucket, public read (planned custom domain e.g. `radar.meteocam.ch`).
- Display: meteocam map layer (see ROADMAP «Integration meteocam»).

## Current status

- 2026-11-27: Repo was empty. Scope agreed with Chris: pipeline only, display in meteocam, public repo without licence. Branch `docs/grundstruktur`: docs scaffold, ADR 0001. No app code yet. Next: step 2 (analyse one radar and one nowcast file → `docs/daten.md`).
- 2026-11-27: Radar PRECIP verified on a real file (float64 mm/h, NaN = no data, 0 = no rain, 710×640 @ 1 km LV95, x 2255000–2965000, y 840000–1480000, row 0 north, asset prefix `rzc` lowercase, file time = interval end). INCA not open → ADR 0002 (pysteps extrapolation 0–2 h + ICON-CH1 TOT_PREC 2–6 h). pysteps has NO MeteoSwiss colour scale; Colour scale read from Chris' MeteoSwiss app legend screenshot (9 steps 0.2/1/2/4/6/10/20/40/60 mm/h, < 0.2 transparent, RGB in docs/daten.md), approved by Chris 2026-11-27. Domain data.geo.admin.ch allowed for the session shell. ICON-CH1: one STAC item per run×variable×horizon×ctrl/perturbed, search via POST /search with forecast:* fields; files on rgw.cscs.ch (signed URLs, domain allowed). Verified: GRIB2 via eccodes, tp kg m-2 accumulated since run start (hourly = diff of consecutive steps), unstructured grid 1147980 pts, coords tlon/tlat in horizontal constants (37 MB, uuidOfHGrid 17643da2…), run ready ~4 h after start. Step 2 complete. Chris wants a data-age warning + «nur für Versuchszwecke» in meteocam (ROADMAP R6). Next: step 3 pipeline after «entwickle».
- 2026-11-27: Chris «entwickle» → pipeline v0.1.0 on branch `feat/pipeline` (based on `docs/grundstruktur`): `pipeline/regenradar/{colors,grid,render,http,radar,icon,store,pipeline,cli}.py`, `python -m regenradar run --out DIR | --r2`, 18 tests (real radar sample in tests/data). Target grid Web Mercator 1486×1260, 720 m px, bounds 2.79–12.41° E / 43.70–49.30° N. Keys `radar/<end>.png`, `model/<run>/<end>.png`, `index.json` (see docs/architektur.md). Model frames start at now (`model_start` 0) until extrapolation (3b) exists. Real local run: 36 radar + 7 model frames in 27 s (2 s incremental); georeferencing checked against Natural Earth borders/lakes (22.11.2026 12:00 UTC). eccodes: `codes_grib_new_from_file` needs a real file → `split_messages` + `codes_new_from_message`. Shell cannot reach map tiles (swisstopo/OpenTopoMap); raw.githubusercontent.com works. Next: 3b extrapolation or step 4 meteocam layer (needs «entwickle» in meteocam), step 5 cron + R2 (needs «deploy»).
- 2026-11-27: Workflows `.github/workflows/pipeline.yml` (cron */5, R2 secrets, cache ~/.cache/regenradar) and `test.yml` on `feat/pipeline`; `docs/betrieb.md` = R2/CORS/token/secrets checklist. meteocam layer done on meteocam branch `dev/rr-regen-layer` (var RADAR_INDEX, ADR 0018 there), R1–R6 done; R2 = METAR moved left too. Deploy plan: merge to main here, set default branch main, Cloudflare bucket `regenradar` + custom domain radar.meteocam.ch + CORS + token, GitHub secrets, run workflow, then meteocam RADAR_INDEX + release 0.81.0.
- 2026-11-27: Chris «deploy» → v0.1.0 = `feat/pipeline` pushed as `main` (tag v0.1.0 to be created by Chris on GitHub – proxy blocks tag pushes). Setup done 12:15: repo public, default branch main, bucket `regenradar` + radar.meteocam.ch (CORS `*`), token + secrets R2_*; manual run OK (36 radar + 7 model frames, 66 s), cron */5 active. meteocam v0.81.0 on main with RADAR_INDEX. Next: 3b extrapolation (ADR 0002), INCA request (Chris).
- 2026-12-09: inca-check on GitHub Actions confirmed the pinned host key from a second network (16 323 entries, 9.6 MB in 21 s). INCA access live (SFTP `sftpnew.meteoswiss.ch`, user `sftp_ogd_ro`, key = secret `INCA_SSH_KEY`, host key pinned in `inca.py`). Real `RP_INCA` file verified (NetCDF4 read with h5py, 73 × 5 min, 1 km LV03/EPSG:21781, y ascending; t0 matches the radar of the same time, IoU 0.96 at 0 offset). Chris «entwickle» → branch `feat/inca` (based on `docs/roadmap-glaettung`): `pipeline/regenradar/inca.py` (paramiko, `Sftp`, `read_field`, `Resampler`), pipeline `update_nowcast` (every 10 min, frames after the last radar frame, keys `nowcast/<run>/<t>.png`, keep 2 runs, stale > 45 min hidden), ICON only after the last nowcast frame, CLI `inca-check` + workflow `inca-check.yml` (push on feature branches), 25 tests; real local run 36 radar + 71 nowcast frames in 26 s (1.9 MB). meteocam still shows only `radar` frames → needs a change there. Not on `main`.
- 2026-12-09 17:56: Chris «deploy» → v0.2.0 = `feat/inca` on `main` (fast-forward, includes `docs/roadmap-glaettung`). Tag v0.2.0 to be created by Chris on GitHub (proxy blocks tag pushes). meteocam `dev/rr-nowcast` deployed right after (v0.147.0).
- 2026-12-09 18:23: Chris «entwickle» IB-139 (meteocam roadmap) = D1 → branch `feat/smooth` (based on main v0.2.0): `smooth.py` (`Geometry`, `Sampler`: Gaussian σ 0.6 cells + bilinear `map_coordinates`, NaN holes nearest, `PIXEL_M` 360), `radar.geometry`/`inca.geometry`, `Settings.smooth` (default True) + grid 360 m (2970×2519), `pipeline.sampler` (one in-memory sampler per geometry), index `smooth`/`smooth_note`; comparison image sent to Chris; 27 tests; real local run 36 radar + 71 nowcast in 69 s, 6.5 MB (≈ 60 kB/frame). Not on `main`.
- 2026-12-09 19:04: Chris «deploy» → v0.3.0 = `feat/smooth` on `main` (fast-forward). Tag v0.3.0 to be created by Chris on GitHub. meteocam `dev/ib-139-141` deployed right after (v0.148.0).
- 2026-12-09 19:14: tags could not be pushed or created via API from the session → workflow `auto-tag.yml` (branch `ci/auto-tag`): tags every CHANGELOG version without a tag on its `chore: release` commit (backfills v0.1.0–v0.3.0). Needs «deploy».
- 2026-12-10: Chris «IB-149 entwickeln» (meteocam) → branch `feat/profile` (based on main): ICON-CH1 vertical data verified (docs/daten.md «Punkt-Wetter»: 81 HHL half levels, multi-level files = 80 equal-length messages top→bottom, HTTP range works → levels 36–80 only, CEILING in m MSL with ~20'900 = none, HZEROCL/SNOWLMT with bitmap), `pipeline/regenradar/profile.py` + CLI `profile` + workflow step «Profile», 8 tests (35 total), real local run 58 s / 31 MB. Not on `main`; at «deploy» release as v0.4.0 before meteocam `dev/ib-149`.
- 2026-12-10 09:55: Chris «deploy» → v0.4.0 = `feat/profile` on `main` (fast-forward); tag via auto-tag. meteocam `dev/ib-149` deployed right after (v0.151.0).
- 2026-12-11 22:15: Chris «deploy» → v0.4.1 = `fix/radar-pending` on `main` (meteocam IB-211: newest radar file listed but still HTTP 403/404 and ≤ 20 min old counts as pending, not as error – `not_published_yet`, `Report.radar_pending`); tag via auto-tag. meteocam v0.170.0 deployed right after.
- 2026-12-13: Chris «entwickle IB257» (meteocam) → branch `feat/ib257-type`: INCA `NT` precipitation type verified on a real file via `inca-check` on GitHub Actions (classes 0 none/1 rain/2 snow-rain/3 snow/4 freezing rain/5 rain+hail in `long_name`, same grid/time axis as `RP`, docs/daten.md), `inca.read_type`/`type_runs`, `ptype.py` (nearest NT cell per target pixel, untyped edge cells take the nearest type, only where rate ≥ 0.2 mm/h; snow 3 steps by rate, MeteoSwiss colours, freezing rain warning pink `#FF2E9A`), keys `type|flake|hail/radar/<t>.png` (type always for radar = done marker) and `…/nowcast/<run>/<t>.png` (only with content), index `type`/`flake`/`hail` per frame + `ptype`; one shared SFTP session per run (`ptype.Source`); `inca-check --preview`; 45 tests. Artifacts of Actions runs cannot be downloaded from the session (blob host blocked). Not on `main`; at «deploy» release as v0.5.0 before meteocam `dev/ib257-type`. R2 writes grow in winter (type + flake per nowcast frame) – watch the free 1 M class-A ops.
- 2026-12-13 12:10: Chris «deploy» → v0.5.0 = `feat/ib257-type` on `main` (fast-forward); tag via auto-tag. meteocam `dev/ib257-type` deployed right after.
- 2026-12-20 14:40: Chris «deploy» → v0.6.0 = `feat/ib397-vector` on `main` (meteocam IB-397): `vector.py` outlines per colour step (find_contours on the smoothed field, Chaikin, approximate_polygon, quarter-pixel delta, gzip JSON `vec/<key>.json`, `vec/type/…`), window CH + 30 NM, index `vector` + per frame `vec`/`typevec`, PNG kept in parallel, prune deletes vec with PNG (one listing per prefix). New dependency scikit-image. 51 tests. meteocam v0.235.0 deployed right after.
- 2026-12-22 09:25: Chris «deploy» → v0.7.0 = `feat/ib412-type-zones` on `main` (meteocam IB-412): `vector.zone_layers` + `ptype.zones` write where each precipitation type applies (`vec/zone/…`, index `typezone`, half-resolution trace, only ~10 km around the rain, nested snow-rain ⊃ snow ⊃ freezing rain, hail alone); meteocam paints them inside the rain areas. Type outlines (`vec/type/…`, `typevec`) are no longer written – older apps use the PNGs. Zones 1.1 s instead of 4.4 s per widespread frame. 54 tests. meteocam v0.248.1 deployed just before.
- 2026-12-27 17:06: Chris «entwickle und deploy IB-490 mit B» → v0.7.1 = `fix/ib490-snow-colours` on `main` (meteocam IB-490): darker colours in `ptype.TYPE_COLOURS` (snow `#C6CCD4`/`#A9B2BE`/`#8791A1`, snow-rain `#75B0CD`). Colours are written into the zone files, the type PNGs and the legend, so frames made before keep the old ones until they drop out (3 h). Chosen over the first proposal because light and medium snow stay apart at 40 % opacity. 54 tests.
