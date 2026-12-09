# Roadmap

Stand: 01.12.2026

## Phase 1 – Proof of Concept (−3 h bis +6 h)

- [x] 1. Repo-Struktur, CLAUDE.md, ROADMAP.md, README, CHANGELOG, ADR 0001
- [x] 2. Daten analysieren → `docs/daten.md`
  - [x] Radar PRECIP an echter Datei geprüft (27.11.2026)
  - [x] INCA: nicht frei verfügbar → ADR 0002 (Hochrechnung 0–2 h + ICON-CH1 2–6 h, INCA anfragen)
  - [x] ICON-CH1 `TOT_PREC` an echter Datei geprüft (27.11.2026)
  - [x] Farbskala MeteoSchweiz aus App-Legende (freigegeben 27.11.2026)
  - [x] Anfrage INCA an MeteoSchweiz via Kontaktformular gesendet (Chris, 01.12.2026)
  - Antwort 02.12.2026 (Ticket INC000002382281): INCA nur via SFTP, NetCDF, Zugang mit ed25519 Public-Key, einmalig CHF 220.– exkl. MwSt., keine SLA, wird nach Erscheinen des Nachfolgers (Open Data) mit mind. 1 Monat Vorankündigung abgeschaltet. Alternative E4 Lokalprognosen = Punktdaten (~6000 Orte), nicht für die Karte.
  - [x] Rückfragen beantwortet (08.12.2026): Nachfolger kommt über die Open-Data-API (kein SFTP mehr), keine IP-Beschränkung, Daten alle 5 min neu und 48 h verfügbar, Schlüsseltausch kostet mind. CHF 82.50
  - [x] Entscheid Chris (08.12.2026): INCA bestellen, Abruf über GitHub Actions. ed25519-Schlüssel auf dem Mac erzeugt (Kommentar `regenradar-inca`), privater Teil im Passwortmanager und als GitHub-Secret `INCA_SSH_KEY`
  - [x] Public-Key + Rechnungsadresse an MeteoSchweiz gesendet (08.12.2026)
  - Antwort 09.12.2026: Port 22, Daten im Hauptverzeichnis, kein Host-Key-Fingerprint publiziert (→ selbst auslesen, über zwei Netze vergleichen, in known_hosts fest hinterlegen)
  - [x] Zugang erhalten und vom Mac getestet (09.12.2026), Beispieldatei RP geprüft → `docs/daten.md`. Achtung: kein `RR`, dafür `RP` (5 min, 0–6 h, LV03)
  - [ ] MeteoSchweiz kurz bestätigen, dass der Zugriff klappt (Chris)
  - [ ] Ersten Abruf über GitHub Actions: Host-Key vergleichen
  - [x] INCA-Abruf in die Pipeline eingebaut (09.12.2026, Branch `feat/inca`, ADR 0003) – ersetzt 3b
  - [ ] meteocam: Nowcast-Bilder in der Ebene «Regen» anzeigen (heute nur `radar`)
- [x] 3. Pipeline: Dateien → PNG + `index.json` (27.11.2026, Branch `feat/pipeline`, 18 Tests)
  - [~] 3b. Eigene Hochrechnung aus dem Radar – entfällt, ersetzt durch INCA (ADR 0003)
  - Umrechnung in mm/h, Umprojektion nach EPSG:3857, transparente PNG mit Farbskala
  - `index.json` mit Zeitstempel, Art (Messung/Prognose), Ausdehnung (Bounds), Quelle
  - Alte Bilder ausserhalb −3 h löschen
  - pytest mit kleiner Beispieldatei
- [x] 4. Integration meteocam: Ebene «Regen» (27.11.2026, meteocam Branch `dev/rr-regen-layer`, ADR 0018 dort)
- [x] 5. Automatisierung (GitHub Actions Cron) und R2-Bucket – live seit 27.11.2026 (`docs/betrieb.md`), meteocam v0.81.0 zeigt die Ebene

**Stopp – weiter zu Phase 2 erst nach Freigabe durch Chris.**

## Integration meteocam – Wünsche von Chris (27.11.2026)

Umsetzung im Repo meteocam, erst nach «entwickle».

- [x] R1. Eigener Icon-Knopf «Regen» auf der **linken** Kartenseite
- [x] R2. Prüfen: METAR-Knopf ebenfalls auf die linke Seite verschieben (zusammen mit «Regen»)
- [x] R3. Beim Einschalten erscheint der Zeitschieber **ganz unten, fixiert** (−3 h … +6 h, Play/Pause, Markierung «jetzt», Messung/Prognose klar unterscheidbar)
- [x] R4. Legende in mm/h (Farbskala MeteoSchweiz), «Source: MeteoSwiss», Hinweis «kein offizielles Flugwetterprodukt»
- [x] R5. Mobil gut bedienbar (iPhone, iPad, EFB)
- [x] R6. Gut sichtbare **Warnung zum Alter der Daten** (Zeitpunkt der letzten Messung und des Modelllaufs, auffällig wenn veraltet) mit Hinweis **«nur für Versuchszwecke»**

## Darstellung – Wünsche von Chris (01.12.2026)

- [x] D1. (09.12.2026: Chris hat geglättet gewählt → IB-139 in meteocam, `pipeline/regenradar/smooth.py`) **Vergleich «roh» gegen «geglättet»**: Radar (1 km) und Modell je einmal ohne und einmal mit Glättung rendern, Beispielbilder derselben Zeit nebeneinander (Zoom Schweiz und Zoom Region, z. B. Alpnach). Chris entscheidet danach. Wichtig: Glättung sieht feiner aus, ist aber **nicht genauer** – falls gewählt, in der Legende transparent machen. Umsetzung erst nach «entwickle».

## Phase 2 – Ideen (noch nicht freigegeben)

- Längere Vorausschau mit ICON-Modellniederschlag (ICON-CH1/CH2)
- Alternative Ausführung statt GitHub Actions: Cloudflare Container oder kleiner VPS (siehe ADR 0001)
- Wind: **keine Höhenwinde**; höchstens gemessener Wind von Bodenstationen (SwissMetNet, 10-min-Werte) als Punkte auf der Karte (Chris, 01.12.2026)
- Niederschlagstyp (Regen/Schnee) und Hagel wie in der MeteoSchweiz-App (Datenquelle offen)
