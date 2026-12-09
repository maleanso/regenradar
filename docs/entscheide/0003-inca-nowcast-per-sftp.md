# ADR 0003 – INCA-Nowcast per SFTP statt eigener Hochrechnung

Datum: 09.12.2026 · Status: angenommen (Chris) · ersetzt in Teilen ADR 0002

## Ausgangslage

ADR 0002 sah eine eigene Hochrechnung aus dem Radar (pysteps) für 0–2 h vor, weil INCA nicht frei verfügbar war.
MeteoSchweiz bietet INCA auf Anfrage über einen SFTP-Server an (einmalig CHF 220.– exkl. MwSt., keine SLA,
Schlüsseltausch mind. CHF 82.50). Chris hat den Zugang am 08.12.2026 bestellt, er läuft seit 09.12.2026.

## Entscheid

- Die Prognose 0 … +6 h kommt aus **INCA `RP`** (radarbasierte Niederschlagsrate, 5-min-Schritte, 1 km).
  Ein bestelltes `RR` gibt es auf dem Server nicht; `RP` deckt die Karte ab.
- Abruf im bestehenden GitHub-Actions-Lauf mit `paramiko`, Schlüssel nur als Secret `INCA_SSH_KEY`,
  Host-Key fest im Code (`inca.HOST_KEY_SHA256`), Abweichung = Abbruch.
- Nur jeder zweite Lauf wird neu gerendert (`nowcast_every` 10 min, ca. 70 PNG pro Lauf), um R2-Schreibzugriffe zu halbieren.
- Die eigene Hochrechnung (ROADMAP 3b) entfällt. ICON bleibt als Rückfallebene: Modellbilder nur nach dem letzten
  Nowcast-Bild oder wenn kein Nowcast-Lauf jünger als 45 min vorhanden ist.

## Folgen

- `index.json` bekommt `nowcast` (Lauf, Intervall) und Bilder mit `kind` = `nowcast`.
- meteocam muss `nowcast` anzeigen (heute filtert die Ebene auf `radar`).
- Fällt SFTP aus, bleibt der zuletzt gespeicherte Lauf bis 45 min alt sichtbar; Radar und Modell laufen weiter.
- Sobald das Nachfolgeprodukt über die Open-Data-API kommt, wird der SFTP-Abruf ersetzt (MeteoSchweiz kündigt die
  Abschaltung mind. 1 Monat vorher an).
