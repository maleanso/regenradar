# Changelog

Alle wichtigen Änderungen an diesem Projekt. Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionierung nach [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

## [0.7.1] - 2026-12-27

### Changed
- meteocam IB-490: Schnee und Schneeregen dunkler, näher an der Karte der MeteoSwiss-App: Schnee leicht `#C6CCD4`, mittel `#A9B2BE`, stark `#8791A1`, Schneeregen `#75B0CD`. Gefrierender Regen und Regen unverändert. Schon gerechnete Bilder behalten die alten Farben, bis sie nach 3 Stunden wegfallen.

## [0.7.0] - 2026-12-22

### Added
- meteocam IB-412: Niederschlagstyp als **Zonen** (`vec/zone/…`, im Index `typezone`): wo Schneeregen, Schnee, gefrierender Regen und Hagel gelten, bis ca. 10 km über den Regen hinaus. Die App malt sie nur in die Regenflächen desselben Bildes – Typ und Regen haben damit immer denselben Umriss, auch wenn das neuste Bild den Typ vom Bild davor übernimmt.

### Changed
- Umrisse des Typs (`vec/type/…`, `typevec`) werden nicht mehr geschrieben; ältere Apps nehmen die PNG `type`/`flake`/`hail`. Gemessen bei grossflächigem Schnee: 1,1 s statt 4,4 s und 9,5 kB statt 45 kB pro Bild.
- Das Typ-Bild wird auch geschrieben, wenn ein Bild nur Hagel enthält (die Zonen hängen daran).

## [0.6.0] - 2026-12-20

### Added
- IB-397 (meteocam): Niederschlag zusätzlich als Flächen – pro Farbstufe der MeteoSchweiz-Skala Umrisse (Marching Squares auf dem geglätteten Feld, Ecken gerundet, leicht vereinfacht, Viertelpixel), gzip-JSON unter `vec/<gleicher Schlüssel>.json` (Radar, Nowcast, Modell) und `vec/type/…` (Niederschlagstyp als Flächen; Flocken/Hagel bleiben Masken). Nur das Gebiet Schweiz + ca. 30 NM wird nachgezeichnet. `index.json`: `vector` und pro Bild `vec`/`typevec`. Die PNG bleiben während der Umstellung parallel; Aufräumen löscht Umrisse zusammen mit ihrem PNG. Neue Abhängigkeit scikit-image. Lokaler Lauf: 36 Radarbilder, Umrisse ⌀ 14 kB gegenüber PNG ⌀ 52 kB.

## [0.5.0] - 2026-12-13

### Added
- Niederschlagstyp für meteocam (IB-257) aus INCA `NT` (SFTP): pro Frame `type/…` (Füllfarben Schnee in 3 Stufen, Schneeregen,
  gefrierender Regen), `flake/…` und `hail/…` (Masken für Schneeflocken und Hagelkörner), für Messung (NT-Analyse je Radarzeit)
  und Prognose; `index.json` mit `type`/`flake`/`hail` pro Frame und `ptype` (Legende)
- `regenradar run --no-type`; `inca-check` liest zusätzlich die neueste `NT`-Datei (`--preview` rendert Beispielbilder)

### Changed
- Eine gemeinsame SFTP-Sitzung pro Lauf für Nowcast und Niederschlagstyp

## [0.4.1] - 2026-12-11

### Fixed
- Lauf schlägt nicht mehr fehl, wenn die neueste Radardatei schon in der Liste steht, aber noch nicht abrufbar ist (HTTP 403/404, jünger als 20 min): gilt als «pending» und kommt im nächsten Lauf (meteocam IB-211; 3 von ~300 Läufen am 10./11.12.)

## [0.4.0] - 2026-12-10

### Added
- Punkt-Wetter für meteocam (IB-149): `regenradar profile` lädt stündlich ICON-CH1 (T, QV, P, U, V, CLC ab Schicht 36 per Range,
  dazu Bodenwerte) und legt Höhenprofile 0 … 16'000 ft als Kacheln `profile/<zeit>/<ty>_<tx>.bin` mit `profile/index.json` ab
- Workflow `pipeline`: eigener Schritt «Profile» nach dem Regen

## [0.3.0] - 2026-12-09

### Changed
- Regen mit weichen Rändern wie in der MeteoSchweiz-App (IB-139): 1-km-Feld leicht geglättet und bilinear auf 360-m-Pixel gerechnet; `index.json` mit `smooth`/`smooth_note` (sieht feiner aus, ist nicht genauer)

## [0.2.0] - 2026-12-09

### Added
- INCA-Nowcast (`RP`, 5-min-Schritte bis +6 h, 1 km) über den SFTP-Server von MeteoSchweiz (`pipeline/regenradar/inca.py`,
  ADR 0003): Bilder `nowcast/<lauf>/<zeit>.png`, `index.json` mit `nowcast` und `kind` = `nowcast`
- Befehl `regenradar inca-check` und Workflow `inca-check` (prüft Zugang und Host-Key von GitHub aus)
- Option `--no-nowcast`; ohne Secret `INCA_SSH_KEY` läuft die Pipeline wie bisher

### Changed
- ICON-Modellbilder nur noch nach dem letzten Nowcast-Bild (Rückfallebene)

## [0.1.0] - 2026-11-27

### Added
- Pipeline v0.1.0 (`pipeline/`): Radar PRECIP der letzten 3 h und ICON-CH1 `TOT_PREC` (Stundenwerte bis +6 h)
  als transparente PNG in Web Mercator mit Farbskala MeteoSchweiz, `index.json`, Aufräumen, Ablage lokal oder in R2
- Tests (pytest) mit echter Radar-Beispieldatei
- GitHub Actions: `pipeline` (alle 5 min, nach R2) und `test` (pytest); Betriebsdoku `docs/betrieb.md`
- Doku: Datenprüfung (`docs/daten.md`), ADR 0002 (Prognose ohne INCA), Ablage und `index.json` in `docs/architektur.md`
- Repo-Struktur, CLAUDE.md, ROADMAP.md, README, Doku-Gerüst
- ADR 0001: Pipeline in diesem Repo, Anzeige als Ebene in meteocam
