# Daten

Stand: 27.11.2026 – Radar und ICON-CH1 an echten Dateien geprüft; INCA nicht frei verfügbar.

Quelle: MeteoSchweiz Open Data. Angabe in jeder Ansicht: **«Source: MeteoSwiss»**.

- STAC-API: https://data.geo.admin.ch/api/stac/v1
- Doku: https://opendatadocs.meteoswiss.ch (D1 Radar, E1 Nowcasting, E2/E3 ICON)

## Radar – PRECIP (frei verfügbar)

| Punkt | Wert | Quelle |
|---|---|---|
| STAC-Collection | `ch.meteoschweiz.ogd-radar-precip` (enthält PRECIP, PRECIP-SV, CombiPrecip) | STAC |
| STAC-Struktur | **ein Item pro Kalendertag** (z. B. `20261111-ch`), Dateien sind Assets; das Item des Folgetags füllt sich ab Mitternacht | Doku D1, STAC |
| Rollierendes Fenster | 14 Tage | Doku D1 |
| Dateiname | `RZCyyjjjHHMMKK.x01.h5` (yy Jahr, jjj Tag im Jahr, HHMM UTC, KK reserviert/variabel) | Doku D1 |
| Beispiel-URL (CombiPrecip) | `https://data.geo.admin.ch/ch.meteoschweiz.ogd-radar-precip/20261111-ch/cpc2631500002_00060.001.h5` | STAC |
| Format | ODIM HDF5 (ODIM_H5 v2.4), ca. 1 MB pro Datei | Doku D1 |
| Projektion | LV95 / EPSG:2056 | Doku D1 |
| Einheit | mm/h, momentane Regenrate; Sättigung 118 mm/h | Doku D1 |
| Zeitstempel | `HHMM` = Erstellungszeit UTC (nicht ausdrücklich Messzeit) | Doku D1 |
| Aktualisierung | alle 5 min | Doku D1 |
| Gitter, Fehlwerte, Kodierung | siehe «Geprüft an echter Datei» | Datei |

### Geprüft an echter Datei (27.11.2026)

Datei: `20261127-ch/rzc263310955vl.001.h5` (28 KB, wenig Regen; Datei erscheint ca. 35 s nach Intervallende).

| Punkt | Befund |
|---|---|
| Asset-Präfixe im Tages-Item | `rzc` (PRECIP), `cpc` (CombiPrecip), `tzc` – **klein geschrieben** |
| Dateiname real | `rzcYYJJJHHMM` + `vl.001.h5` (abweichend von der Doku `KK.x01`) → nur Präfix + Zeit auswerten |
| Konvention | `ODIM_H5/V2_4`, `/what/object` = `COMP`, Radare `ADLPW` (5 Stationen) |
| Datensatz | `/dataset1/data1/data`, **float64**, Form **640 Zeilen × 710 Spalten** |
| Werte | direkt **mm/h** (`quantity` RATE, `gain` 1, `offset` 0) – keine Umrechnung nötig |
| Kein Niederschlag | `undetect` = **0** |
| Keine Daten | `nodata` = **NaN** (ausserhalb Radarabdeckung, im Beispiel 22 % der Fläche) |
| Kleinster Wert | 0,01 mm/h, Schritte 0,01 |
| Zeit | `/dataset1/what` start 09:50, end 09:55 UTC → **5-min-Intervall, Dateizeit = Intervallende** |
| Projektion | `projdef` Swiss Oblique Mercator, x_0 2'600'000 / y_0 1'200'000 = **LV95 (EPSG:2056)** |
| Auflösung | 1000 m × 1000 m |
| Ausdehnung LV95 | x **2'255'000 – 2'965'000**, y **840'000 – 1'480'000** (Pixelkanten) |
| Ausrichtung | Zeile 0 = **Norden** (visuell geprüft) |

**Folge für die Pipeline:** Neueste Dateien = Assets des Tages-Items mit Präfix `rzc`, sortiert nach Zeit im Namen;
kurz nach Mitternacht UTC auch das Vortages-Item lesen (für −3 h). Werte < 0,1 mm/h vermutlich ausblenden (Entscheid mit Farbskala).
Das Gebiet reicht weit über die Schweiz hinaus (ca. 2,7–12,5° O, 43,6–49,4° N); ausserhalb der Abdeckung transparent.

## Nowcast – INCA (**nicht frei verfügbar**)

| Punkt | Wert | Quelle |
|---|---|---|
| Zugang | **«Data on request»** über Kontaktformular MeteoSchweiz, keine STAC-Collection | Doku E1 |
| Format | NetCDF, z. B. `RP_INCA_202106280700.nc` | Doku E1 |
| Projektion | LV03 / EPSG:21781 (nicht LV95) | Doku E1 |
| Gitter | 1 km | Doku E1 |
| Zeitschritte Niederschlag | 5 min, alle 5 min neu, bis +6 h | Doku E1 |
| Zukunft | neues Nowcasting-System 2027–2028 (neues Gitter, Parameter, Namen), mit Parallelphase | Doku E1 |

→ Der Nowcast aus dem Auftrag ist **ohne Anfrage bei MeteoSchweiz nicht nutzbar**. Varianten siehe ROADMAP / ADR 0002 (offen).

## Modell – ICON-CH1-EPS / ICON-CH2-EPS (frei per STAC)

| Punkt | ICON-CH1-EPS | ICON-CH2-EPS |
|---|---|---|
| STAC-Collection | `ch.meteoschweiz.ogd-forecasting-icon-ch1` | `ch.meteoschweiz.ogd-forecasting-icon-ch2` |
| Auflösung | ca. 1 km, 11 Members | ca. 2,1 km, 21 Members |
| Neuer Lauf | alle 3 h | alle 6 h |
| Bereit nach | ca. 120 min | ca. 210 min |
| Horizont / Schritt | 33 h / 1 h | 120 h / 1 h |
| Niederschlag | `TOT_PREC` (Gesamtniederschlag) | `TOT_PREC` |
| Format / Gitter | GRIB2, unstrukturiertes ICON-Gitter (CLAT/CLON) | gleich |
| Verfügbarkeit | nur 24 h | nur 24 h |

Hilfen: Python-Paket `meteodatalab`, Beispiele im Repo `MeteoSwiss/opendata-nwp-demos`.

### Geprüft per STAC (27.11.2026)

- **Ein Item pro Lauf × Variable × Vorhersageschritt × Kontrolle/Ensemble**, z. B. `11272026-0600-6-tot_prec-ctrl-…`.
- Suche: `POST /api/stac/v1/search` mit `collections`, `forecast:variable` (`TOT_PREC`), `forecast:perturbed` (`false` = Kontrolllauf),
  `forecast:reference_datetime` (Lauf, UTC) und `forecast:horizon` (ISO-Dauer, z. B. `P0DT06H00M00S`).
- Dateien liegen **nicht** auf data.geo.admin.ch, sondern auf **`rgw.cscs.ch`** (signierte S3-URLs mit Ablaufzeit), z. B.
  `icon-ch1-eps-202611270600-6-tot_prec-ctrl.grib2`.
- Collection-Assets: `horizontal_constants_icon-ch1-eps.grib2` (Gitter-Koordinaten), `vertical_constants_…`, `params_icon-ch1-eps.csv`.
- Am 27.11. um 10:01 UTC war der Lauf 06 UTC der neueste (09 UTC noch nicht da).
- Domain `rgw.cscs.ch` am 27.11.2026 freigegeben.

### Geprüft an echten Dateien (27.11.2026)

Dateien: Lauf 06 UTC, `TOT_PREC` Kontrolllauf, Schritte +5 h und +6 h (je 2,3 MB), dazu `horizontal_constants_icon-ch1-eps.grib2` (37 MB).

| Punkt | Befund |
|---|---|
| Format | GRIB2, 1 Message pro Datei, `grid_simple` 16 Bit, Lesen mit **eccodes** (Python-Paket `eccodes` + `eccodeslib`) |
| Parameter | `tp` Total Precipitation, Einheit **kg m⁻² = mm** |
| Kumulierung | `stepType` **accum**, `stepRange` **0–N** → Summe **seit Laufbeginn** |
| Stundenwert | **mm/h = TOT_PREC(N) − TOT_PREC(N−1)**; geprüft: keine negativen Werte, max. 20,7 mm/h |
| Unterschied zu Radar | ICON = **Stundenmittel**, Radar = **momentane Rate** → gleiche Farbskala, aber in meteocam als «Modell» kennzeichnen |
| Gitter | `unstructured_grid`, **1'147'980 Punkte**, `uuidOfHGrid` `17643da2574959b644d254a3cd6e2bc0` |
| Koordinaten | in den horizontalen Konstanten als `tlon` / `tlat` (Zellmittelpunkte, Grad), gleiche Punktzahl und UUID |
| Gebiet | ca. −0,8 … 17,7° O, 42,0 … 50,5° N (deckt Radargebiet ab) |
| Plausibilität | Niederschlagsfelder visuell plausibel (Schwerpunkt Südosten, kaum Regen in der Zentralschweiz) |

**Folge für die Pipeline:** Konstanten einmal laden und cachen (37 MB, UUID prüfen); pro Stunde zwei aufeinanderfolgende
Schritte holen und differenzieren; unstrukturiertes Gitter per Nächster-Nachbar-Index auf das Web-Mercator-Raster abbilden
(Index einmal berechnen und wiederverwenden). Bereitstellung ca. 4 h nach Laufbeginn → für +2 … +6 h ab jetzt die Schritte
ca. +6 … +10 des neuesten Laufs verwenden.

## Farbskala MeteoSchweiz

Quelle: Legende der MeteoSchweiz-App («Animationen – Niederschlag & Niederschlagstyp»), Screenshot von Chris
am 27.11.2026, Farben per Pixel-Messung abgelesen (einheitliche Flächen). Keine offizielle Tabelle in der Open-Data-Doku
(auch pysteps hat keine MeteoSwiss-Skala).

| Stufe | von mm/h | bis unter mm/h | Farbe | RGB |
|---|---|---|---|---|
| 1 | 0,2 | 1 | `#9B7D96` graulila | 155, 125, 150 |
| 2 | 1 | 2 | `#0000FF` blau | 0, 0, 255 |
| 3 | 2 | 4 | `#058C2D` dunkelgrün | 5, 140, 45 |
| 4 | 4 | 6 | `#05FF05` hellgrün | 5, 255, 5 |
| 5 | 6 | 10 | `#FFFF00` gelb | 255, 255, 0 |
| 6 | 10 | 20 | `#FFC800` orangegelb | 255, 200, 0 |
| 7 | 20 | 40 | `#FF7D00` orange | 255, 125, 0 |
| 8 | 40 | 60 | `#FF1900` rot | 255, 25, 0 |
| 9 | ≥ 60 | – | `#AF00DC` violett | 175, 0, 220 |

- **Unter 0,2 mm/h: transparent** (wie in der App). NaN (keine Radardaten): transparent.
- Deckkraft der Farben im Bild: voll; Transparenz regelt meteocam beim Anzeigen (Entscheid bei der Integration).
- Freigabe durch Chris: **erteilt 27.11.2026**.

## INCA-Nowcast über SFTP (geprüft 09.12.2026)

Zugang bestellt (Ticket INC000002382281), Abruf über GitHub Actions, Schlüssel = Secret `INCA_SSH_KEY`.

- Server `sftpnew.meteoswiss.ch`, Port 22, Benutzer `sftp_ogd_ro`, Verzeichnis `/sftp/ogd/` (Hauptverzeichnis)
- Host-Key ED25519 `SHA256:5H3HZqBMLmHpysTR2FC+ZvAMfZvuLRHJDxNojjzbe0I` (vom Mac gelesen 09.12.2026, beim ersten Abruf über GitHub vergleichen und in `known_hosts` fest hinterlegen)
- Angebot im Verzeichnis: INCA `RP`, `NT`, `PN` (alle 5 min, ca. 7 Tage zurück), `TT`, `TD`, `TG`, `CT`, `CL`, `CM`, `CH` (alle 10 min); Radar `RZC`, `CPC`, `BZC`/`MZC` (Hagel); Unterordner `BZC`, `MZC`, `BZCH`, `MZCH`, `RadarArchive`, `realtime`. **Kein `RR`** und kein Wind.

### Datei `RP_INCA_YYYYMMDDHHMM.nc` (Beispiel 202612091625)

| Eigenschaft | Wert |
|---|---|
| Format | NetCDF4, CF-1.6, ca. 9 MB |
| Variable | `RP` float32, mm/h, «Total precipitation rate (radar based nowcasting)», `_FillValue` −999 |
| Dimensionen | `time` 73 × `chy` 640 × `chx` 710 |
| Zeit | `seconds since <Dateizeit>`, 5-min-Schritte, 0 … +6 h (Dateizeit = UTC, Analysezeit) |
| Gitter | 1 km, **LV03 / EPSG:21781** (nicht LV95!), Zellmitten x 255 500 … 964 500, y −159 500 … 479 500, y aufsteigend (Zeile 0 = Süden) |
| Werte | in Schritten von 0,12 mm/h, im Beispiel keine Fehlwerte |

Folgen für die Pipeline: Umprojektion von EPSG:21781 (nicht 2056), Zeilen spiegeln, Gebiet grösser als Radar (Ränder ggf. ausserhalb des Kartenausschnitts).

## Punkt-Wetter: Höhenprofil aus ICON-CH1 (geprüft 10.12.2026, meteocam IB-149)

Dateien: Lauf 10.12.2026 06 UTC, Kontrolllauf, Schritt +2 h; dazu `vertical_constants_icon-ch1-eps.grib2` (172 MB).

### Höhenschichten (HHL)

| Punkt | Befund |
|---|---|
| Datei | `vertical_constants_icon-ch1-eps.grib2` (Collection-Asset), 81 Messages `h` (`generalVertical` 1 … 81), je 1'147'980 Punkte |
| Bedeutung | Höhe der **Schichtgrenzen** (Halbflächen) in m ü. M.; Grenze 1 = 22'000 m (oben), Grenze 81 = Modellboden = `h` (HSURF) der horizontalen Konstanten |
| Hauptflächen | 80 Schichten (`generalVerticalLayer` 1 … 80); Höhe der Schicht k = Mittel der Grenzen k und k+1 |
| Bodennahe Dicke | unterste Schicht ca. 20 m, Schicht 62 ca. 100 m, Schicht 44 ca. 165 m |
| Bis FL150 (≈ 4'570 m ISA) | Grenze 37 liegt überall ≥ 4'943 m → **Schichten 36 … 80 (45 Stück)** decken Boden bis über FL160 ab, auch über den Alpen (Grenze 36 max. 6'359 m) |
| Modellboden | geglättet: Jungfraujoch-Zelle 3'260 m (real 3'571 m), Alpnach 446 m, Kloten 423 m |

### Mehrschicht-Dateien (T, QV, P, U, V, CLC)

| Punkt | Befund |
|---|---|
| Aufbau | **80 Messages pro Datei**, Reihenfolge Schicht 1 (oben) … 80 (Boden), `grid_simple` 16 Bit |
| Grösse | jede Message gleich lang (T: 2'296'159 B), Datei 183,7 MB |
| Teil-Download | `rgw.cscs.ch` beantwortet **HTTP Range** (206) → nur Schichten 36 … 80 laden = ab Byte 35 × Messagelänge, **≈ 103 MB statt 184 MB** pro Grösse |
| Einheiten | T K, QV kg/kg, P Pa, U/V m/s, CLC % (laut `params_icon-ch1-eps.csv`) |
| Taupunkt | gibt es nur am Boden (`TD_2M`) → in der Höhe aus QV und P berechnen (Dampfdruck e = q·p / (0,622 + 0,378·q), Magnus über Wasser) |
| Plausibilität | Alpnach 08 UTC: Boden 4,0 °C, Inversion 7,3 °C auf 2'360 ft, 0,5 °C auf 5'500 ft, −12,6 °C auf 13'000 ft |

### Einzelwerte (Boden, ein Feld pro Datei, ca. 2,2 MB)

| Grösse | Einheit / Befund |
|---|---|
| `CEILING` | m **ü. M.** (Zelle im Nebel = Bodenhöhe, Jungfraujoch 3'270 m); **≈ 20'900 m = keine Wolkenuntergrenze** |
| `VIS` | m, 0 … ca. 80'000 |
| `HZEROCL` | m ü. M., Bitmap: **fehlt**, wo es am Boden schon unter 0 °C ist (7 %) |
| `SNOWLMT` | m ü. M., Bitmap (13 % fehlen), eccodes kennt den Namen nicht (`unknown`) |
| `CLCT`, `CLCL`, `CLCM`, `CLCH` | %, gesamt / tief (Boden – 800 hPa) / mittel (800 – 400 hPa) / hoch (400 – 0 hPa) |
| `T_2M`, `TD_2M` | K |
| `U_10M`, `V_10M` | m/s; `VMAX_10M` = Böe, Maximum der letzten Stunde |
| `TOT_PREC` | kumuliert seit Laufbeginn → Stundenwert = Differenz zweier Schritte (siehe oben) |
| `HBAS_SC`, `HTOP_SC` | nur seichte Konvektion, im Test leer → **nicht verwendet**; Wolkenobergrenze aus dem CLC-Profil |
| QNH | bewusst **nicht** übernommen (Entscheid Chris: nur verifizierte QNH aus METAR) |

**Folge für die Pipeline:** Stündlich den neuesten Lauf nehmen, der die laufende Stunde schon anbietet (Laufzeit «Modell 06Z»),
Mehrschicht-Grössen per Range nur ab Schicht 36 laden (6 × ≈ 103 MB), sofort auf die Zellen der Schweiz kürzen,
pro Gitterpunkt linear auf feste Höhen (alle 500 ft von 0 bis 16'000 ft ü. M.) interpolieren und als kleine Kacheln ablegen.
Format siehe `docs/architektur.md` («Profil»).

## Niederschlagstyp INCA `NT` (geprüft 13.12.2026, meteocam IB-257)

Gleicher SFTP-Zugang wie `RP` (Verzeichnis `/sftp/ogd/`), Dateien `NT_INCA_YYYYMMDDHHMM.nc`, alle 5 min, am 13.12. lagen 2'227 Dateien (05.12. … 13.12.) bereit.
Geprüft über `regenradar inca-check` auf GitHub Actions an `NT_INCA_202612131035.nc` (Winterlage mit Schnee) und an der Beispieldatei von MeteoSchweiz (`MeteoSwiss/publication-opendata-inca-data-nowcasting`, Juni 2021).

| Eigenschaft | Wert |
|---|---|
| Format | NetCDF4 / CF-1.6, ca. 1–2 MB, Lesen mit h5py wie `RP` |
| Variable | `NT` float32, Einheit `#`, `_FillValue` −999, `short_name` `PREC_TYPE` |
| Klassen (`long_name`) | 0 kein Niederschlag, 1 Regen, 2 Schneeregen («snow and rain»), 3 Schnee, 4 gefrierender Regen, 5 Regen mit Hagel |
| Gitter, Zeit | **identisch mit `RP`** derselben Laufzeit: LV03, 1 km, 640 × 710, Zeile 0 = Süden, 73 × 5 min (0 … +6 h) |
| Deckung | `NT ≥ 1` überall, wo `RP ≥ 0,2 mm/h` (Anzeigeschwelle); `NT` ist auch bei kleineren Raten gesetzt |
| Beispiel 13.12. 10:35 UTC, Schritt 0 | 0: 418'517 · 1: 22'845 · 2: 6'772 · 3: 6'252 · 4: 14 Zellen |
| Hagel | Klasse 5 laut Zenodo-Beschreibung nur in Analyse und ersten 30 min |
| Lizenz | Open Data MeteoSchweiz, CC BY 4.0 – «Source: MeteoSwiss» |

**Folge für die Pipeline:** Messung = `NT` Schritt 0 der Datei mit derselben Zeit wie das Radarbild (`first_only`); Prognose = Schritte der `NT`-Datei
desselben Laufs wie `RP`. Typ pro Zielpixel = nächste INCA-Zelle (kategorisch, ohne Interpolation); Zellen ohne Typ am Rand der geglätteten Regenfläche
bekommen den Typ der nächsten typisierten Zelle. Nur Pixel mit Regenrate ≥ 0,2 mm/h (gleiches geglättetes Feld wie das Regenbild) bekommen einen Typ.

### Farben Niederschlagstyp

Quelle: Legende «Niederschlagstyp» der MeteoSwiss-App, Screenshot von Chris am 13.12.2026, per Pixel gemessen (einheitliche Flächen).
Seit v0.7.1 (meteocam IB-490, Entscheid Chris 27.12.2026) dunkler: Auf der Karte der MeteoSwiss-App sind Schnee (`#B3BDC8`) und Schneeregen (`#65A9CB`)
dunkler als in der Legende (gemessen in einer Bildschirmaufnahme vom 27.12.2026). Die drei Schneestufen sind so gewählt, dass sie auch bei 40 % Deckkraft unterscheidbar bleiben.

| Typ | MeteoSchweiz (Legende) | regenradar | Bemerkung |
|---|---|---|---|
| Schneeregen | `#ADE7FC` | `#75B0CD` | weisse Flocken (Maske `flake`) |
| Schnee leicht (< 1 mm/h) | – | `#C6CCD4` | abgeleitet, weisse Flocken |
| Schnee mittel (1 … < 4 mm/h) | `#CBDBDA` | `#A9B2BE` | weisse Flocken |
| Schnee stark (≥ 4 mm/h) | – | `#8791A1` | abgeleitet, weisse Flocken |
| Gefrierender Regen | `#A4C5FA` | **`#FF2E9A`** | bewusst Warnfarbe (Entscheid Chris 13.12.2026) |
| Hagel | keine Typ-Farbe | transparent | Regenfarbe bleibt sichtbar, Hagelkörner (Maske `hail`) |
| Regen | – | transparent | Regenebene mit Intensitätsfarben darunter |
