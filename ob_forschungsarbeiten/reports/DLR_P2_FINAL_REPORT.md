# DLR-P2 Abschlussbericht

**Status: `DLR_P2_PILOT_PASS_WITH_LIMITATIONS`**

Ein UTC-Tag, DOGEUSDT Linear. Rekonstruktion, sichtbare Liquidität, Abdeckung und ein sekundenweiser Trade-Join. Keine Strategie, kein Prognosemodell, kein Backtest, kein DLR-P3.

Die Charts liegen unter `charts/dlr_p2/`.

## A. Welcher Pilottag?

`DOGEUSDT`, linearer USDT-Perpetual, **2026-11-27 UTC**.

Der Tag war der P1-Kandidat. Die lokalen Public Trades decken ihn ab: 221 516 Zeilen in `orderbook_analysis.public_trades_canonical`, erster Trade 00:00:00.736 UTC, letzter 23:59:54.538 UTC. Es musste kein anderer Tag gesucht und kein öffentliches Trade-Archiv heruntergeladen werden. Die Auswahl folgt der Datenlage, nicht einer besonderen Preisbewegung.

## B. Wie groß war das Archiv?

55 358 544 Bytes, komprimiertes ZIP. Der unkomprimierte JSONL-Inhalt hat 326 096 126 Bytes und wurde nur gestreamt, nicht auf die Platte geschrieben.

## C. Wie viele Snapshots und Deltas?

804 905 Ereignisse im Archiv. Davon angewendet: **1 Snapshot** und **804 900 Deltas**. Vier Ereignisse liegen außerhalb des UTC-Tages und wurden nicht angewendet.

## D. Wie viele Datenlücken?

**Keine `u`-Lücke.** Jedes angewendete Delta hat `u = vorheriges u + 1`. Kein Rücksprung, kein doppeltes `u`, kein gekreuztes Buch, keine negative Menge, kein fehlendes `cts`.

`seq` ist davon getrennt. 804 737 Deltas erhöhen `seq` um mehr als 1, keines läuft rückwärts. Die Bybit-Websocket-Dokumentation beschreibt `seq` als Cross Sequence zum Vergleich verschiedener Tiefen: die kleinere Nummer ist früher erzeugt. Sie verlangt für Level 200 keine lückenlose +1-Folge. Diese Sprünge sind deshalb keine Datenlücken.

Die Regel „`u` muss um genau 1 steigen“ steht so nicht im Level-200-Text. Sie ist hier eine konservative Forschungsregel, weil ein fehlendes Delta das Buch still falsch lassen würde. An diesem Tag hat sie kein Intervall verworfen.

`MutableBook` wurde gelesen und nicht importiert. Die Klasse liest das ZIP nicht. Ihre `u`-Prüfung ist eine lokale Live-Konvention, nicht die Archivdatei.

## E. Wie viele gültige 1-Sekunden-Features?

Die Datei hat 86 400 Zeilen. **86 399 sind gültig.** Die Sekunde `2026-11-27T00:00:00Z` ist `MISSING_SNAPSHOT`: der erste Snapshot trägt `cts` innerhalb dieser Sekunde, und das Feature benutzt nur Ereignisse vor dem Sekundenstart. Drei Trades dieser Sekunde haben deshalb kein Buch.

## F. Abdeckung für ±0,5 %, ±1 % und ±2 %

Unter den 86 399 gültigen Sekunden, zeitgleich gewichtet:

| Abstand | Bid | Ask | Beide |
|---|---:|---:|---:|
| ±0,50 % | 100 % | 100 % | 100 % |
| ±1,00 % | 100 % | 100 % | 100 % |
| ±2,00 % | 100 % | 100 % | 100 % |

Dasselbe gilt für ±0,10 %, ±0,25 %, ±0,75 % und ±1,50 %. Die längste Phase unzureichender Abdeckung ist 0 Sekunden. Eine ungültige Sekunde, der Tagesanfang.

Jede gültige Sekunde hat 200 Bid- und 200 Ask-Level. Die sichtbare Spanne liegt zwischen **3,38 % und 3,55 %**, Median 3,45 %. Der Mid bleibt zwischen 0,056265 und 0,059065. Bei Tick 0,00001 kann ein volles 200-Level-Buch an diesem Preis nicht enger als etwa 3,4 % sein, solange die Level dicht liegen. Die 100-%-Abdeckung bis ±2 % ist damit eine Eigenschaft dieses Preises, dieses Ticks und dieser Tiefe. Sie gilt nicht automatisch bei höherem Preis, dünnerem Buch oder einem anderen Symbol.

## G. Minimum, Median und Maximum des sichtbaren Widerstands

Definition A, nur gültige Sekunden, USDT. Das ist das sichtbare Notional innerhalb der Grenze, nicht das Notional einer späteren Ausführung.

| Abstand | Ask min | Ask Median | Ask max | Bid min | Bid Median | Bid max |
|---|---:|---:|---:|---:|---:|---:|
| ±0,10 % | 107 049 | 377 044 | 1 569 221 | 75 710 | 408 439 | 2 482 637 |
| ±0,25 % | 618 736 | 1 247 691 | 2 774 946 | 590 247 | 1 406 023 | 3 955 523 |
| ±0,50 % | 2 361 760 | 4 264 840 | 6 234 041 | 2 130 693 | 4 385 716 | 7 409 700 |
| ±1,00 % | 3 365 141 | 5 940 569 | 7 994 838 | 3 608 016 | 6 132 386 | 9 400 867 |
| ±2,00 % | 4 370 127 | 6 624 856 | 8 838 757 | 4 424 412 | 7 022 032 | 10 438 882 |

## H. Wie stark schwankt der Widerstand für ±1 %?

Ask bis +1 %: von 3,37 auf 7,99 Millionen USDT, also etwa das **2,4-Fache** vom Minimum zum Maximum. Median 5,94 Millionen. Das 25-%- und das 75-%-Quantil liegen bei 5,62 und 6,16 Millionen. Der größte Teil der Sekunden liegt also eng, die Ränder des Tages ziehen die Spanne auseinander.

Bid bis −1 %: von 3,61 auf 9,40 Millionen USDT, etwa das **2,6-Fache**. Median 6,13 Millionen.

Der Öffnungs-Snapshot aus P1, Mid 0,056435, trifft die neue Rechnung bis auf die damalige Rundung: Ask +1 % exakt 5 375 060,50339 gegen den gerundeten P1-Wert 5 375 060,50. Die übrigen drei P1-Vergleiche weichen um weniger als einen Cent ab.

## I. Wie verteilen sich die Widerstände auf die Segmente?

Median des zusätzlichen Notionals in jedem Band, gültige Sekunden, USDT. Das innerste Band ist der Stand bis 0,10 %. Jedes weitere Band ist der Zuwachs bis zur nächsten Grenze.

| Band | Ask-Median | Bid-Median |
|---|---:|---:|
| bis 0,10 % | 377 044 | 408 439 |
| 0,10–0,25 % | 860 131 | 989 949 |
| 0,25–0,50 % | 3 010 883 | 2 971 806 |
| 0,50–0,75 % | 1 108 297 | 1 244 639 |
| 0,75–1,00 % | 532 278 | 456 491 |
| 1,00–1,50 % | 338 069 | 417 079 |
| 1,50–2,00 % | 349 689 | 363 431 |

Der größte sichtbare Block liegt zwischen 0,25 % und 0,50 %. Jenseits von 1 % kommt nur noch wenig Notional dazu. Das beschreibt die Form dieses Buches. Es sagt nicht, welches Band eine Bewegung aufhält.

Definition B und C sind in der Parquet-Datei als eigene Spalten gespeichert und nicht in diese Tabelle gemischt. A zählt den ganzen Level bis zum inklusiven Tick. B zählt bis zum ersten Level auf oder jenseits des exakten Ziels nur eine Mindestmenge. C leert diesen Level ganz.

## J. Konnten die Public Trades synchronisiert werden?

Ja, auf die Sekunde und kausal. Quelle ist die lokale Tabelle, nur gelesen. 221 516 Zeilen, 221 516 verschiedene Trade-IDs, keine Notional-Abweichung von Preis mal Menge, Seiten nur Buy und Sell. Buy ist der aggressive Kauf, Sell der aggressive Verkauf. Die Kerzenfarbe wird nicht benutzt.

Das Buch der Zeile `T` kennt nur Orderbook-Ereignisse mit `cts < T`. Die Trades der Zeile liegen in `[T, T+1s)`. Ein Trade bekommt kein späteres Buch. Innerhalb der Sekunde ist der Join nicht ereignisscharf.

`cts` und `ts` weichen im Mittel 23,4 ms ab, höchstens 125 ms. Keine Sekunde ist `UNSYNCED_TIMESTAMPS`. Eine künstliche Verschiebung wurde nicht eingeführt.

24 480 Sekunden haben mindestens einen Trade. Davon liegt eine Sekunde, der Tagesanfang, auf einem noch fehlenden Buch. Vier Trade-Pausen dauern länger als 60 Sekunden: 72 s ab 07:55:37, 103 s ab 09:31:01, 77 s ab 21:27:58 und 87 s ab 23:53:36 UTC. Das Orderbook läuft über diese Pausen mit fortlaufendem `u` weiter. Die Pausen sind Lücken im Handelsstrom, keine Orderbook-Lücken.

## K. Maximaler RAM

**885 664 kB, etwa 0,84 GiB.** Ziel war 1 GiB, harte Grenze 1,5 GiB. Der Prozess lief mit niedriger Priorität. Der RSS-Wert stieg während des Durchlaufs an und wurde vom Allocator nicht zurückgegeben. Weitere Tage sollten in einem frischen Prozess laufen, nicht in derselben Sitzung aneinandergehängt werden.

## L. Dauer

**25,4 Sekunden** für Entpacken im Strom, Buchaufbau, Features, Trade-Join, Parquet, Kennzahlen und vier Charts.

## M. Größe der Feature-Datei

`results/dlr_p2/liquidity_resistance_1s.parquet`, **37 530 339 Bytes**, Zstd. 86 400 Sekunden.

Alle Forschungsartefakte dieses Piloten, einschließlich ZIP und Trade-CSV, belegen 115 461 187 Bytes. Grenze war 2 GiB. Download war nur das ZIP, 55 358 544 Bytes, Grenze 250 MiB. Die Trades kamen aus der lokalen Datenbank.

## N. Geschätzter Bedarf für 30 und 331 Tage

Schätzungen, dieser eine Tag linear hochgerechnet. Keine Vermessung der übrigen Archive. P1 hat an anderen 2026-Tagen ZIP-Größen von etwa 28 bis 66 MB gesehen. 331 mal dieser 55-MB-Tag ist deshalb nicht die Archivsumme.

| | 30 Tage | 331 Tage |
|---|---:|---:|
| ZIP, wenn jeder Tag so groß wäre | 1,55 GiB | 17,1 GiB |
| Laufzeit, ein Tag nach dem anderen | 13 Minuten | 2,3 Stunden |
| Parquet | 1,05 GiB | 11,6 GiB |
| RAM, ein frischer Prozess pro Tag | 0,84 GiB | 0,84 GiB |

## O. Welche Einschränkungen bleiben?

- Ein Symbol, ein Tag.
- Die ±2-%-Abdeckung ist an Preis, Tick und 200 Level gebunden.
- Der Sekundenstart 00:00:00 hat kein Buch. Chart B lässt dieses Panel leer.
- Der Join ist sekundenweise, nicht Trade gegen das unmittelbar vorhergehende Buchereignis.
- Ausführung, Storno und neue Limits sind weiterhin nicht getrennt.
- `u+1` ist eine Forschungsregel, an diesem Tag nur deshalb unsichtbar, weil sie nie verletzt wurde.
- Die Literaturstatus aus P1 sind unverändert. Nichts davon ist ein Beleg für diesen Piloten, und der Pilot ist kein Beleg für eine Vorhersage.
- Die drei 15-Minuten-Fenster sind nach der realisierten Volatilität dieses Tages ausgesucht, nur zur Ansicht. 14:30 UTC ist das unruhigste Fenster, 19:15 liegt am Median, 21:15 ist das ruhigste.

## P. Sind die technischen Voraussetzungen für DLR-P3 erfüllt?

Für weitere DOGEUSDT-Tage mit Tiefe 200 ja: das Buch lässt sich streamen, die statische Kurve ist definiert, fehlende Abdeckung wird nicht als Null gespeichert, und ein Tag passt in die gesetzten Grenzen.

Nicht erfüllt ist eine Freigabe, eine Stichprobe über mehr als einen Tag, und jede Übertragung auf ein teureres Symbol oder eine geringere Tiefe. DLR-P3 wird hier nicht gestartet.

## Q. Wurden Produktion, Module oder Dienste verändert?

Nein. Neue und geänderte Dateien liegen unter `ob_forschungsarbeiten/`. Die 43 bereits vorher geänderten getrackten Dateien außerhalb dieses Ordners sind unangetastet. Kein Commit, kein Push. Kein Schreibzugriff auf ClickHouse. Kein Prozess wurde gestoppt oder gestartet. Der BTC-Replay blieb unangetastet.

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

## Charts

- `charts/dlr_p2/chart_a_full_day.png` — Preis, ±1-%-Widerstand, Ratio, Kauf- und Verkaufsnotional, minutenweise.
- `charts/dlr_p2/chart_b_resistance_curves.png` — Kurven um 06:00, 12:00 und 18:00 UTC. 00:00 UTC bleibt leer.
- `charts/dlr_p2/chart_c_detail_windows.png` — drei 15-Minuten-Fenster zur Inspektion.
- `charts/dlr_p2/chart_d_coverage.png` — Abdeckung je Abstand.

## Tests

15 Methoden in `tests/dlr_p2/test_replay.py`, alle bestanden. Sie decken Snapshot, Delta, Löschen, Reset, Sortierung, gekreuztes Buch, beide Notionals, Zielticks, teilweise und fehlende Abdeckung, Division durch null, die kausale Sekunde, den kausalen Trade-Zeitpunkt und ein veraltetes oder ungültiges Buch ab. Sollwerte sind synthetisch. Der historische Öffnungs-Snapshot zusätzlich gegen die P1-Zahlen, Differenz unter einem Cent.
