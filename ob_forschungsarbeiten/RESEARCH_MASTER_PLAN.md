# DLR Forschungsplan

Stand: 2026-11-28. Der Plan ist vorläufig. P3 ist abgeschlossen. Eine Multi-Day-Validierung beginnt nicht automatisch. Jede weitere Phase braucht eine eigene Freigabe.

| Phase | Inhalt | Status |
|---|---|---|
| DLR-P0 | Wissenschaftliche Dokumentation und mathematische Grundlagen | in diesem Auftrag dokumentiert, viele Quellen nur als Abstract oder unprüft |
| DLR-P1 | Lesender Daten- und Infrastruktur-Audit | in diesem Auftrag, mit den im Abschlussbericht genannten Lücken |
| DLR-P2 | Historische Orderbook-Rekonstruktion und Datenvalidierung | Ein-Tages-Pilot DOGEUSDT 2026-11-27, mit Einschränkungen. |
| DLR-P2A | Unabhängige Prüfung der Rohdaten dieses Tages | `DLR_P2A_RAW_DATA_VERIFIED_WITH_LIMITATIONS` |
| DLR-P2B | Forensik der sichtbaren Liquidität und feste Preislevel | `DLR_P2B_FORENSICS_PASS_WITH_LIMITATIONS` |
| DLR-P2C | Kausalität der Ereignisrenditen und ein eingefrorener zweiter Tag | `DLR_P2C_REPLICATION_NO_OBSERVED_SUPPORT` |
| DLR-P3 | Marktzustand und 15-Minuten-First-Passage | `DLR_P3_MARKET_STATE_RESEARCH_COMPLETE_WITH_LIMITATIONS`. Keine Multi-Day-Validierung. |
| DLR-P4 | Dynamische Liquiditätsveränderung und Beständigkeit | nicht begonnen |
| DLR-P5 | Depth-Normalized Trading Pressure und Price Impact | nicht begonnen |
| DLR-P6 | First Passage und isolierte Prognoseanalyse | nicht begonnen |
| DLR-P7 | Kombination mit Market Structure und PD1-Pools | nicht begonnen |
| DLR-P8 | Trendfortsetzung, Absorption und Trenderschöpfung | nicht begonnen |
| DLR-P9 | Take-Profit-Auswahl und Trade-Holding-Forschung | nicht begonnen |
| DLR-P10 | Unabhängige Validierung und Wirtschaftlichkeit | nicht begonnen |
| DLR-P11 | Optionaler isolierter Research-Viewer | nicht begonnen |

## Reihenfolge der Merkmale

1. Statische Liquidität allein.
2. Liquiditätsasymmetrie.
3. Dynamische Veränderung.
4. Beständigkeit.
5. Relativer Handelsdruck.
6. Tatsächliche Preiswirkung, einschließlich des bestehenden OPI.
7. Erst danach Market Structure.
8. Erst danach PD1-Pools als Zielgrenzen, und nur mit Information, die zum Entscheidungszeitpunkt schon bekannt war.

Jedes zusätzliche Merkmal muss einen messbaren zusätzlichen Prognosenutzen gegen eine einfache Baseline zeigen. Gleichzeitige Erklärung einer Preisbewegung ist kein Nachweis für die nächste Bewegung. Eine hohe Trefferquote ist kein Nachweis, dass nach Gebühren, Slippage, Funding und Latenz etwas übrig bleibt.

## Kausalität

Features dürfen nur verwenden, was zum Entscheidungszeitpunkt schon vorlag: keine zukünftigen Orderbook-Updates, Trades, Kerzen oder Pools, keine rückwirkend bestätigten Trendlinien, keine Normalisierung mit späteren Daten, keine Vermischung von Exchange-Zeit und lokaler Empfangszeit.

## Validierung, sobald Zahlen entstehen

Getrennte Zeiträume, Walk-forward, Purging und Embargo bei überlappenden Horizonten, Baselines, Out-of-Sample, Monate, Marktphasen, mehrere Symbole, Konfidenzintervalle, Stichprobengröße, Klassenbalance, Kalibrierung, Overfitting, multiples Testen, Gebühren, Slippage, Funding, Latenz. Zuerst prüfen, ob ein robuster Zusammenhang existiert. Keine Optimierung auf maximalen Profit.

## Datenqualität

Fehlende Liquidität ist nicht dasselbe wie Liquidität der Größe null. Zulässige Kennzeichnungen: `FULL_COVERAGE`, `PARTIAL_COVERAGE`, `OUTSIDE_BOOK_RANGE`, `STALE_BOOK`, `SEQUENCE_GAP`, `MISSING_SNAPSHOT`, `TRADE_DATA_INCOMPLETE`, `UNSYNCED_TIMESTAMPS`.

## Was dieser Auftrag nicht tut

Keine Tradingstrategie, keine neuen Indikatoren, keine Backtests. P2, P2A, P2B, P2C und P3 sind abgeschlossene Forschungsphasen. Eine Prüfung auf weiteren Tagen startet nicht aus diesem Plan.
