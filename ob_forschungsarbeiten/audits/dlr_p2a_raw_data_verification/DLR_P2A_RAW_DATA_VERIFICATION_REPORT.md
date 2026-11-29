# DLR-P2A Prüfung der Originaldaten

**Status: `DLR_P2A_RAW_DATA_VERIFIED_WITH_LIMITATIONS`**

Geprüft wurde nur der bereits vorhandene DOGEUSDT-Tag 2026-11-27. Kein neuer Download, keine Änderung an der DLR-P2-Rechnung, kein Backtest.

Die Kontrollsummen sind unabhängig mit Dezimalarithmetik aus den Originalzeichenketten gebildet. Die DLR-Widerstandsfunktion wurde dafür nicht aufgerufen.

## 1. Sind die Originaldaten vollständig und nachvollziehbar?

Das Orderbook-Archiv ja. ZIP SHA256 `9267f784e75c58112002ccc3746169f18810dedc5455122485b333dd9319f3ed`, 55 358 544 Bytes. Die erste Zeile ist ein Snapshot mit 200 Bid- und 200 Ask-Level, Symbol DOGEUSDT, `u` 6226893, `seq` 369200860857, `ts` und `cts`. SHA256 dieser unveränderten Zeile: `9ce5dc8cd0a500d5ae1b9bb286bc908fad7406eb8317eb75eea87a4208abd8cd`, 8322 Bytes.

Die ersten 100 folgenden Delta-Zeilen stehen unverändert in `02_original_deltas.jsonl`. Alle 400 Snapshot-Level stehen einzeln in `03_snapshot_levels.csv`.

Die Public Trades liegen lokal nur als normalisierte ClickHouse-Spalten vor, nicht als originale Bybit-Nachricht. `06_original_public_trades.jsonl` sagt das ausdrücklich und enthält keine nachgebauten Originalpayloads.

## 2. Werden die Quantity-Einheiten korrekt interpretiert?

Ja, als Menge der Basiswährung DOGE, nicht als USDT.

Belege aus der Instrument-Abfrage `category=linear`, `symbol=DOGEUSDT` am 2026-11-28:

- `contractType` LinearPerpetual, `baseCoin` DOGE, `quoteCoin` USDT, `settleCoin` USDT.
- `tickSize` 0.00001, `qtyStep` 1, `minOrderQty` 1.
- `minNotionalValue` 5, also eine eigene USDT-Untergrenze. Die Quantity ist damit nicht selbst das USDT-Notional.
- Im Instrument-Objekt gibt es kein Feld `contractSize`, `multiplier` oder `contractMultiplier`.

Die Order-Dokumentation von Bybit nennt die Quantity bei Perpetuals die Kontraktmenge und sagt, dass Perps immer nach Quantity geordert werden. Die Wahl `baseCoin` oder `quoteCoin` gilt dort nur für Spot-Market-Orders. Ein linearer BTCUSDT-Beispielauftrag verwendet Quantity-Werte wie `0.001`, also die Basismenge.

Ein zusätzlicher Kontraktmultiplikator ist für dieses Instrument nicht ausgewiesen. Die Rechnung verwendet deshalb Multiplikator 1.

## 3. Wird das USDT-Notional korrekt berechnet?

Ja. Für dieses Instrument ist `notional_usdt = price_usdt × quantity_base`.

Unabhängige Summe des Opening-Snapshots, Asks mit Preis bis zum inklusiven Tick 0.05699:

- 56 Level
- Menge 94 845 609
- Notional **5 375 060,50339 USDT**

Der zuvor gerundete Wert 5 375 060,50 USDT ist diese Summe auf den Cent gerundet. Die ungerundete P2-Zahl ist identisch. Differenz 0,00000 USDT. Dasselbe gilt für Bid −1 % und für beide Seiten bei ±2 %.

Das gesamte Ask-Buch hat 117 354 131 DOGE und 6 671 782,81910 USDT. Das gesamte Bid-Buch hat 133 932 410 DOGE und 7 496 957,28298 USDT. Das größte einzelne Level hat 734 104,80060 USDT. Die Millionenbeträge sind Summen vieler Level, kein Skalierungsfaktor und keine schon in USDT angegebene Quantity.

Bei den gespeicherten Public Trades ist `notional = price × size` keine unabhängige Börsenangabe. Der Live-Parser setzt das Feld selbst aus den Bybit-Feldern `p` und `v`. In den ersten 100 zeitlich sortierten Zeilen stimmt diese lokale Rechnung, 0 Abweichungen. Das bestätigt die gespeicherte Formel, nicht ein separates Börsen-Notional.

## 4. Werden die Delta-Mengen korrekt verarbeitet?

Ja. Bybit ersetzt die Menge eines Preislevels. Menge 0 löscht das Level. Sie wird nicht zur bisherigen Menge addiert.

Das erste Delta setzt Bid 0.05643 von 530 688 auf 512 968. Direkt danach steht 512 968 im Buch. Die falsche Addition ergäbe 1 043 656. In den ersten 100 Deltas gibt es 4 Löschungen mit Menge 0. Keines dieser Preise ist danach noch vorhanden.

## 5. Stimmen unabhängiger Replay und DLR-P2 überein?

Ja, an den geprüften Stellen.

Nach genau 100 Deltas haben beide Bücher dieselben 400 Preise und dieselben Mengen. `04_reconstructed_book.csv` hat 400 Zeilen und keine Abweichung.

Zusätzlich wurde das vollständige Buch nach dem Snapshot, nach jedem der ersten 100 Deltas und danach an jedem 5000. Ereignis verglichen. 0 Abweichungen. Das ist nicht ein Ausdruck jeder einzelnen der 804 900 Deltas, aber eine dichte Stichprobe über das ganze Archiv.

Der eine Schritt, der nicht `u+1` ist, liegt außerhalb des Tages: der letzte Archiveintrag ist ein Snapshot um 2026-11-28 00:00:00.280 UTC mit derselben `u` wie der Eintrag davor. Innerhalb des 27.11. bleibt `u` lückenlos. P2 hat diesen Eintrag nicht angewendet. Das ist kein Rekonstruktionsfehler des Pilottags.

Die sechs geprüften Sekundenänderungen aus der P2-Datei stimmen mit der unabhängigen Neurechnung auf 0,00000 USDT überein.

## 6. Sind die Millionenbeträge tatsächlich in den Originaldaten enthalten?

Ja. 5 375 060,50339 USDT sind Preis mal Menge der 56 Ask-Level bis +1 % im Original-Snapshot. Dieselbe Größenordnung bleibt über den Tag erhalten und lässt sich an den sechs Sprungsekunden aus den Originaldeltas neu rechnen.

## 7. Lassen sich die auffälligen Liquiditätssprünge nachvollziehen?

Ja, als beobachtete Mengen- und Fensteränderungen. Nicht als bewiesene Stornos oder Ausführungen.

14:30–14:45 UTC, die drei größten Beträge:

| Zeitpunkt | Größte Seite | Änderung | Davon Mengenänderung | Davon Fensterverschiebung | Trades in der Sekunde |
|---|---|---:|---:|---:|---:|
| 14:33:53 | Bid −1 % | +2 215 683 USDT | +693 539 | +1 522 171 | 2 244 USDT, 24 Trades |
| 14:38:35 | Bid −1 % | +2 022 074 USDT | +1 970 112 | −28 286 | 1 184 USDT, 17 Trades |
| 14:43:01 | Ask +1 % | +1 819 744 USDT | +1 697 022 | −1 227 | 6 827 USDT, 22 Trades |

Um 14:33:53 fällt der Mid um einen Tick, von 0.058085 auf 0.058075. Die untere 1-%-Grenze wandert von 0.05751 auf 0.05750. Rund 1,52 Millionen USDT waren schon im Buch und rutschen nur ins Messfenster. Der Rest ist eine echte Änderung der absoluten Levelmengen. Die Trades dieser Sekunde sind etwa tausendmal kleiner als die Buchänderung.

21:15–21:30 UTC, Mid unverändert, Fensterverschiebung 0:

| Zeitpunkt | Bid −1 % | Ask +1 % | Trades in der Sekunde und den Nachbarsekunden |
|---|---:|---:|---:|
| 21:15:35 | −853 266 | −23 313 | 0 |
| 21:18:59 | −753 416 | −16 991 | 0 |
| 21:27:25 | −772 390 | +65 658 | 0 |

Diese drei Rückgänge sind ausschließlich geänderte absolute Mengen auf Preisen, die im 1-%-Fenster bleiben. In der Sekunde davor, in der Sekunde selbst und in der Sekunde danach gibt es keinen Public Trade. Eine Ausführung aus diesem Tradebestand erklärt sie nicht. Ob die Menge storniert, ersetzt oder außerhalb dieses Fensters gehandelt wurde, sagen die Level-2-Deltas nicht.

## 8. Wurden Berechnungs-, Skalierungs- oder Rekonstruktionsfehler festgestellt?

Nein. Die unabhängige Summe, der absolute Delta-Ersatz, die Löschungen und der Vergleich der beiden Bücher zeigen keinen solchen Fehler. Die vorhandene P2-Rechnung wurde nicht korrigiert, weil nichts zu korrigieren war.

## 9. Welche Unsicherheiten bleiben?

- Es gibt keinen originalen Bybit-Trade-Payload im lokalen Bestand. Die gespeicherte Notional-Spalte ist lokal aus Preis mal Menge gebildet.
- Die Dokumentation sagt „Kontraktmenge“ und das Instrument nennt DOGE als Basiswert. Der Satz „1 Kontrakt = 1 DOGE“ steht nicht als eigenes Multiplikatorfeld in der Antwort. Ein Multiplikator ist auch nicht vorhanden.
- Der Vollvergleich der beiden Bücher ist eine Stichprobe über das Archiv, vollständig für die ersten 100 Deltas und danach alle 5000 Ereignisse.
- Level 2 zeigt die neue absolute Menge. Ausführung und Storno bleiben dabei ungetrennt.
- Ein Snapshot nach Mitternacht mit wiederholter `u` gehört nicht zum Pilottag.

```text
NO_PRODUCTION_CHANGES
NO_LIVE_ORDERS
NO_EXISTING_STRATEGY_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DASHBOARD_CHANGES
NO_DATABASE_WRITES
NO_GIT_COMMIT
NO_GIT_PUSH
```
