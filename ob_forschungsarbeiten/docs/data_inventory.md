# Dateninventar

Zahlen, die nicht aus einer heutigen Abfrage oder einer gelesenen Datei stammen, stehen hier nicht. Details in den JSON-Audits.

## Öffentliches Bybit-Orderbook, DOGEUSDT Linear

Quelle: `https://quote-saver.bycsi.com/orderbook/linear/DOGEUSDT/`, Listing am 2026-11-28, HTTP 200.

- 1410 Dateien, 1410 Kalendertage, keine Lücke von 2023-01-18 bis 2026-11-27.
- Tiefe 500 vom 2023-01-18 bis 2025-08-20 (946 Tage).
- Tiefe 200 vom 2025-08-21 bis 2026-11-27 (464 Tage). Kein Tag mit beiden Tiefen.
- Container: ZIP, innen eine JSONL-Datei. Beobachtet: `type` snapshot oder delta, `topic` `orderbook.200.DOGEUSDT`, `ts` und `cts` in Millisekunden, Level als `[Preis, Menge]`, dazu `u` und `seq`.
- Wunschfenster 2026-01-01 bis zuletzt: 331 Tage, alles ob200, letzter Tag im Listing ist der 2026-11-27. Der 2026-11-28 war zum Listing-Zeitpunkt noch nicht da.

Content-Length einiger HEAD-Stichproben, nicht die Summe aller Dateien:

| Tag | Tiefe | Bytes |
|---|---:|---:|
| 2023-01-18 | 500 | 70 840 755 |
| 2023-07-01 | 500 | 32 237 199 |
| 2024-01-01 | 500 | 25 919 989 |
| 2025-01-15 | 500 | 370 459 250 |
| 2025-08-20 | 500 | 214 673 477 |
| 2025-08-21 | 200 | 176 842 514 |
| 2026-01-01 | 200 | 58 826 499 |
| 2026-06-01 | 200 | 66 214 688 |
| 2026-11-01 | 200 | 27 954 174 |
| 2026-11-27 | 200 | 55 358 544 |

Schätzung, gekennzeichnet: der Mittelwert der vier 2026-Tage mal 331 Tage ist etwa 16,1 GiB. Das ist kein gemessener Speicherbedarf. Der größte gesehene Tag hat 370 MB, der kleinste 26 MB.

## Gemessen in DLR-P2, nur 2026-11-27

Das ZIP für diesen Tag hat 55 358 544 Bytes und wurde vollständig gelesen. Innen 326 096 126 Bytes JSONL, nicht auf die Platte entpackt. Ein Snapshot und 804 900 Deltas, `u` durchgehend +1, keine Sequence-Lücke. `seq` springt fast durchgehend und wurde nicht als Lücke gewertet. 86 399 gültige Sekunden, beide Seiten durchgehend 200 Level, sichtbare Spanne mindestens etwa 3,38 %. Public Trades desselben Tages aus `orderbook_analysis.public_trades_canonical`: 221 516 Zeilen, 221 516 verschiedene Trade-IDs, erster Trade 00:00:00.736 UTC, letzter 23:59:54.538 UTC. Vier Pausen über 60 Sekunden, die längste 102,5 Sekunden. Das ist ein Tag, keine Aussage über andere Tage.

Heruntergeladen wurden 8 388 608 Bytes vom Anfang und 262 224 Bytes vom Ende der Datei vom 2026-11-27, plus das Listing von 149 822 Bytes. Der ganze Tag wurde nicht gespeichert. Zusammen mit dem arXiv-XML liegt der Download bei etwa 8,8 MB, unter dem Limit von 100 MiB.

In den ersten dekomprimierten Zeilen: ein Snapshot und danach 131 835 Deltas ohne Bruch der Update-ID `u`. Die erste Delta-Nachricht hatte nur positive Mengen. Die Konvention „Menge 0 löscht das Level“ stammt aus der Bybit-Websocket-Beschreibung und wurde in dieser einen Delta nicht beobachtet.

## Eigenes Orderbook auf der Platte

Unter `/home/telgenbuescher/projects/orderbook_analyse/data/orderbook_raw_shadow/`:

| Pfad | Umfang laut `du` | Symbole |
|---|---|---|
| ob200_v3 | 3,8G | BTCUSDT, DOGEUSDT |
| ob1000_v1 | 14G | 56 Verzeichnisse, darunter BTC, BNB, LINK |
| full_ob_v1 | 6,0G | BTCUSDT, DOGEUSDT |
| full_ob_edge_flight_recorder | 1,6G | BTCUSDT, DOGEUSDT |
| full_ob_capacity_v1 | 49M | 15 Symbole, darunter DOGE, SOL, BNB, LINK |

Das ist nicht die Bybit-Historie ab 2023. Es sind eigene Mitschnitte, zeitlich viel kürzer. Die Levelzahl 200, 1000 oder „full“ sagt allein nicht, ob ±1 % oder ±2 % im Buch liegen. Das wurde an diesen lokalen Dateien nicht gemessen.

Zusätzlich schreibt der OB200-Collector 1-Sekunden-Features nach `orderbook_analysis.orderbook_features_1s_v2`. Das sind abgeleitete Features, kein rekonstruierbares Buch.

Ein ram-only Orderbook-Prozess lief (PID 2228739). Sein Buch ist nicht die Historie.

## Public Trades

Kanonische Tabelle: `orderbook_analysis.public_trades_canonical`. Taker-Seite, Preis, Basisgröße, USDT-Notional, `trade_ts` in Millisekunden, `trade_id`. Engine ReplacingMergeTree. Lesen für Zählungen soll FINAL oder `uniqExact(trade_id)` nutzen.

Die heutige FINAL-Abfrage für sieben Symbole wurde von ClickHouse abgebrochen: Memory-Limit 6,44 GiB, Code 241. Es gibt deshalb keine frischen Zeilenzahlen.

Ein älteres Inventar vom 2026-11-26, Datei `research/scientific_orderflow_indicator_review_r1/data_inventory_results.json`, enthält nur DOGE und SOL, und die Zählungen sind nicht FINAL:

- DOGEUSDT: Monate 2026-06 (ab dem 26.), 07, 08, 09 (bis 26.09.), 11 (ab 10.11.). Erste Zeit 2026-06-26, letzte 2026-11-26 16:18 UTC. 34 687 858 Rohzeilen. Oktober fehlt in diesem Inventar.
- SOLUSDT: ab 2026-07-19, dieselbe Monatslückenform, 47 867 503 Rohzeilen, letzte Zeit ebenfalls 2026-11-26 16:18 UTC.
- BTC, BNB, XRP, LINK, XAU: in diesem Inventar nicht enthalten. Das heißt nicht, dass die Tabelle leer ist.

Der laufende Collector auf Port 8787 hat `--enable-public-trades` und das 51-Symbole-Kerzenuniversum, darin BTC. Der XAU-Collector auf 8788 hat dieses Flag nicht. Das Dashboard schließt XAUUSDT von Public-Trade-Profilen aus.

Ein Bybit-Trade-Archiv für DOGEUSDT am 2026-11-27 antwortete mit HTTP 200 und 8 775 269 Bytes. Es wurde nicht heruntergeladen.

Ein Zeitabgleich mit dem Orderbook-Archiv wurde nicht gerechnet. Die Zeitstempel könnten zusammenpassen. Ob sie es tun, ist offen. Die Orderbook-Historie beginnt 2023, die im alten Inventar sichtbaren DOGE-Trades erst am 2026-06-26 und mit Löchern. Für die gemeinsamen Tage fehlt der Nachweis.

## Kerzen

1-Minuten-Kerzen in `signal_generator.candles_1m` sind die Basis der PD1-Linien. Sie sind nicht das Orderbook und wurden in diesem Auftrag nicht neu vermessen.

## Was fehlt

- Eine über den Tag verteilte Messung, wie oft das DOGE-Buch ±1 % und ±2 % wirklich trägt.
- Eine geprüfte Rekonstruktion von Snapshot plus Delta über mindestens einen ganzen Tag.
- Frische, speicherschonende Trade-Inventur für DOGE, BTC, SOL, BNB, XRP, LINK und XAU.
- Trade-Historie, die zur Orderbook-Historie ab 2023 passt. Im bekannten Inventar ist sie kürzer und lückenhaft.
- Ein Nachweis, dass `cts` und `trade_ts` ohne Versatz zusammenfallen.
- Lokale Full-Depth-Mitschnitte über die kurzen Shadow-Fenster hinaus.
