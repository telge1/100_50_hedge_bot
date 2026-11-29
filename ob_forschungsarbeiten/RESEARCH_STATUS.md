<!-- DLR-P4-START -->
**DLR-P4:** `DLR_P4_VALIDATION_COMPLETE_WITH_LIMITATIONS`

Bewegungsprognose: `MARKET_ACTIVITY_FORECAST_PRELIMINARY_SUPPORT`

Orderbook: `ORDERBOOK_INCREMENTAL_VALUE_NOT_OBSERVED`

Retrospektiver Holdout. Keine Strategie, keine Pools, keine Live-Orders.

```text
NO_PRODUCTION_CHANGES
NO_LIVE_ORDERS
NO_EXISTING_STRATEGY_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DASHBOARD_CHANGES
NO_DATABASE_WRITES
NO_VALIDATION_DATA_IN_CALIBRATION
NO_VALIDATION_PARAMETER_OPTIMIZATION
NO_FUTURE_INFORMATION_IN_FEATURES
NO_PROFIT_OPTIMIZATION
NO_EXISTING_WORKER_INTERRUPTION
NO_DUPLICATE_DLR_REPLAY_WORKERS
NO_GIT_COMMIT
NO_GIT_PUSH
```
<!-- DLR-P4-END -->

# DLR Status

**Abschluss DLR-P3A:** `DLR_P3A_EXPLORATORY_CANDIDATES_FOUND`

Datum: 2026-11-29. Nur der isolierte Forschungsordner. Keine weiteren Handelstage, keine Strategie, kein DLR-P4.

Die vorher geschriebene Regel behält fünf Merkmale. Drei sind Preis oder Verkaufsnotional; die tiefen-normalisierte Variante liegt auf dem rohen Verkauf. Beim fünften Merkmal dreht der Mittelwertunterschied das Vorzeichen. Die beiden Tage bleiben bereits untersuchte Explorationsdaten. P3-Ergebnisse wurden nicht überschrieben.

```text
NO_PRODUCTION_CHANGES
NO_LIVE_ORDERS
NO_EXISTING_STRATEGY_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DASHBOARD_CHANGES
NO_DATABASE_WRITES
NO_NEW_HISTORICAL_DOWNLOADS
NO_FUTURE_INFORMATION_IN_FEATURES
NO_PROFIT_OPTIMIZATION
NO_GIT_COMMIT
NO_GIT_PUSH
```

## Vorheriger Abschluss DLR-P3

**Abschluss DLR-P3:** `DLR_P3_MARKET_STATE_RESEARCH_COMPLETE_WITH_LIMITATIONS`

Datum: 2026-11-28. Nur der isolierte Forschungsordner. Keine Multi-Day-Validierung und kein DLR-P4.

Die Fünf-Sekunden-Hypothese aus P2C bleibt ohne Unterstützung. P3 prüft 5-Minuten-Zustände gegen ein 15-Minuten-First-Passage-Fenster von ±0,50 %, mit 5 Sekunden Verzögerung. Die nicht überlappende Stichprobe hat je Tag 93 unbedingte Fenster. Davon berühren 92,5 % am 26.11. und 83,9 % am 27.11. keine der beiden Grenzen. Die festgelegte Absorption „hoher Druck und geringe Preiswirkung“ hat an beiden Tagen 0 Fälle. Alle sechs Hypothesen stehen auf `INSUFFICIENT_DATA`. Die Wiederauffüllungsregel schlägt in jedem 5-Minuten-Fenster an und trennt keine Zustände.

```text
NO_PRODUCTION_CHANGES
NO_LIVE_ORDERS
NO_EXISTING_STRATEGY_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DASHBOARD_CHANGES
NO_DATABASE_WRITES
NO_NEW_HISTORICAL_DOWNLOADS
NO_FUTURE_INFORMATION_IN_FEATURES
NO_PROFIT_OPTIMIZATION
NO_GIT_COMMIT
NO_GIT_PUSH
```

## Vorheriger Abschluss DLR-P2C

`DLR_P2C_REPLICATION_NO_OBSERVED_SUPPORT`

Technisches Gate: `DLR_P2C_CAUSALITY_GATE_PASS`. Datum: 2026-11-28. Nur der isolierte Forschungsordner. Kein DLR-P3.

Die P2B-Ereignisrendite verwendet den Mid-Price an T0 und das Fenster `[T0, T0+h]`. Sie enthält die Preisbewegung während der Buchänderung. Kausal ab T1, Delay 1 s, Horizont 5 s, fallen die retrospektiven Quoten des 27.11. auf etwa 0,35 bis 0,47, Mediane 0. Die originale CSV ist dabei exakt reproduziert.

Auf dem vorher eingefrorenen 26.11. (SHA256 `f67dd60402ba18378bed47f12106012ab58a510db8709955e1e7fd249f2a8161`, absolute P99, Delay 1 s, Horizont 5 s) liegt Bid-Abnahme bei 15/54 = 0,278 und Ask-Zunahme bei 25/84 = 0,298. Beide Mediane sind 0. H1 und H2: `NO_OBSERVED_SUPPORT`. Die Zone 0,25–0,50 % hält an beiden Tagen etwa 41–45 % der Tiefe bis 2 %. H3: `MIXED_RESULTS`. H4: `INSUFFICIENT_DATA`.

```text
NO_PRODUCTION_CHANGES
NO_LIVE_ORDERS
NO_EXISTING_STRATEGY_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DASHBOARD_CHANGES
NO_DATABASE_WRITES
NO_THRESHOLD_OPTIMIZATION_ON_REPLICATION_DAY
NO_GIT_COMMIT
NO_GIT_PUSH
```

## Vorheriger Abschluss DLR-P2B

`DLR_P2B_FORENSICS_PASS_WITH_LIMITATIONS`

## Was P2B gezeigt hat

Für DOGEUSDT Linear, UTC-Tag 2026-11-27, wurde die DLR-P2-Rekonstruktion unverändert wiederverwendet. Alle ±1-%-Werte des P2-Parquets stimmen auf 0,00 USDT. Die sechs P2A-Gesamtänderungen stimmen auf 0,00000 USDT.

Die festgelegte Zerlegung `Total = Fenster(altes Buch, neue Grenzen) + Buch(neue Grenzen)` hält auf jedem vollständigen Schritt. Über den Tag macht der Fenstereffekt etwa 3,0 % der Betragssumme auf dem Bid und 2,6 % auf dem Ask aus. In einzelnen Sekunden, besonders 14:33:53, ist er der größere Teil, weil eine Grenze um einen Tick wandert und ein schon vorhandenes Level ins Fenster nimmt.

Während des Rückgangs von 14:30 bis 15:05:28 bleibt die Bid-Tiefe bis −1 % fast gleich, weil eine positive Buchänderung und ein negativer Fenstereffekt sich ungefähr ausgleichen. Große Preislevel erreichen über 1 Mio. USDT und fallen auf demselben Preis auf zweistellige USDT-Beträge. Bei der größten Preisnähe liegt dort nicht das Maximum.

Die drei Abendereignisse sind Bid-Mengenänderungen ohne Fenstereffekt und ohne aufgezeichnete Public Trades in der Sekunde und den Nachbarsekunden. Eine Ursache oder eine Absicht ist daraus nicht belegt.

## Was P2B nicht gezeigt hat

- Keine Vorhersage und keine statistische Signifikanz. Chart 7 ist eine Ein-Tages-Beschreibung.
- Keine Trennung von Ausführung, Storno und neuer Limit-Order.
- Keine Order-Identität und kein Spoofing-Nachweis.
- Keine andere Tage und keine anderen Symbole.
- Die vollen ±2 % bleiben eine Folge von 200 Leveln bei diesem Preis.

## Vorheriger Stand

- DLR-P0/P1: `DLR_P0_P1_COMPLETE_WITH_LIMITATIONS`
- DLR-P2: `DLR_P2_PILOT_PASS_WITH_LIMITATIONS`
- DLR-P2A: `DLR_P2A_RAW_DATA_VERIFIED_WITH_LIMITATIONS`
- Externe Stichprobe: `DLR_P2A_INDEPENDENT_VERIFICATION_PASS_WITH_LIMITATIONS`

Die Quellenstatus aus P1 sind nicht hochgestuft.

## Nächste Phase

DLR-P3 beginnt nicht automatisch. Ein sinnvoller nächster Schritt wäre ein zweiter Tag mit derselben Rekonstruktion und derselben Zerlegung, nach einer eigenen Freigabe. Keine Strategie und keine neuen historischen Downloads ohne diese Freigabe.
