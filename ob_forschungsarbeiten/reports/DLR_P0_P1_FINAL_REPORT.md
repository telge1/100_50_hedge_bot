# DLR-P0/P1 Abschlussbericht

**Status: `DLR_P0_P1_COMPLETE_WITH_LIMITATIONS`**

Datum: 2026-11-28. Nur Dokumentation und lesende Prüfungen. Keine Implementierung, kein Backtest, kein DLR-P2.

## A. Wurde der Forschungsordner angelegt?

Ja. `ob_forschungsarbeiten/` war vorher nicht vorhanden. Struktur, `.gitignore`, Dokumentation, Audits und die beiden Ergebnis-JSON liegen darin. Große ZIP-Stücke und Rohdaten sind von der lokalen Ignore-Liste erfasst.

## B. Welche Quellen wurden verifiziert?

Abstract gelesen, Full Text nicht: 1011.6402, 2112.13213, 1412.4503, 1602.00731, 1312.0563, 1512.03492, 2403.02572, 2108.09750, 2502.18625, 2608.21888.

`2608.21888` ist ein Preprint vom 2026-08-22.

`2502.18625` hat einen anderen Titel als zitiert. Der arXiv-Titel ist „The Market Maker's Dilemma: Navigating the Fill Probability vs. Post-Fill Returns Trade-Off“.

`2607.09230` lieferte keinen arXiv-Eintrag. Status `UNAVAILABLE`.

Silantyev, Donier/Bouchaud PLOS, die MDPI- und Elsevier-Titel, Cont/Stoikov/Talreja, die Cancellation- und Survival-Papiere, SSRN 6693260 und Glassnode Book Churn bleiben `UNVERIFIED`. Daraus steht hier kein Ergebnis.

## C. Welche Aussagen sind belastbar?

Belastbar als Literatur, nicht als unser Messwert:

- Kurzes Aktien-OFI hängt linear mit der gleichzeitigen Preisänderung zusammen, die Steigung mit der Tiefe.
- Mehrere Buchlevel erklären diesen gleichzeitigen Impact besser als nur das beste Level.
- Auf einem älteren Bitcoin/USD-Markt folgt der Impact großer Metaorders einer Square-Root-Kurve. Sichtbare Tiefe ist nicht der nachhaltige Impact.
- Queue-Imbalance sagt im Abstract die nächste Mid-Bewegung voraus. Horizont: ein Tick. Keine von uns gelesene Trefferquote.
- Maker-Fills auf Binance-BTC-Perps gehen im Abstract mit schlechterem anschließendem Return einher.
- Ein Binance-Preprint berichtet bei 15 Minuten überwiegend Mean-Reversion. Die Abstract-Zahlen sind nicht nachgerechnet und nicht Bybit.

Nicht belastbar: jede DLR-Prognose, jede Profitabilität, jede Übernahme der ungeprüften Papiere.

## D. Welche Orderbook-Module haben wir?

- OB200-Collector und 1-Sekunden-Features in `orderbook_analyse`, Dashboard-Replay in `ob200_walls.py`.
- OB1000 on-demand, RAM plus Shadow.
- Full Book (`orderbook.full`) mit Gap-Erkennung, kontinuierlich für BTC und DOGE, ram-only-Prozess PID 2228739.
- Imbalance-Features `(bid-ask)/(bid+ask)` in `orderbook_v2/features.py`.
- OPI, Delta und CVD wie in Abschnitt K.
- PD1 über `process_rolling_close`. Unverändert.

Die Levelzahl allein belegt nicht die prozentuale Preisspanne.

## E. Welche historischen Orderbook-Daten haben wir schon?

Eigene Shadows, Größen vom Audit:

- ob200_v3: 3,8G, BTC und DOGE
- ob1000_v1: 14G, 56 Symbole
- full_ob_v1: 6,0G, BTC und DOGE
- edge flight recorder: 1,6G
- capacity: 49M, 15 Symbole

Das sind kurze eigene Mitschnitte, nicht das Archiv ab 2023. Die prozentuale Abdeckung dieser Dateien wurde nicht gemessen.

## F. Gibt es öffentliche Bybit-Orderbook-Archive für DOGEUSDT?

Ja. `https://quote-saver.bycsi.com/orderbook/linear/DOGEUSDT/` antwortete HTTP 200. Linear, USDT-Perp, eine Datei pro Tag.

## G. Zeiträume und Tiefe

2023-01-18 bis 2026-11-27, 1410 Tage, keine Kalenderlücke. Tiefe 500 bis 2025-08-20, Tiefe 200 ab 2025-08-21. Format ZIP/JSONL, Snapshot und Delta, Millisekunden, `u` und `seq`.

2026-01-01 bis 2026-11-27 ist vollständig im Listing und durchgehend ob200.

## H. Können wir den statischen Widerstand für ±1 % zuverlässig rekonstruieren?

Für einen Snapshot ja. Am 2026-11-27 00:00:00.305 UTC, Mid 0,056435, reichte das Buch etwa ±3,54 %. ±1 % und ±2 % lagen darin, mit etwa 5,4 und 6,0 Millionen USDT auf der Ask-Seite. Zuverlässig über die Zeit: nicht gezeigt. Es gibt nur diesen einen Snapshot. Dünnere Bücher können die Spanne verfehlen. Die richtige Kennzeichnung ist dann `OUTSIDE_BOOK_RANGE`, nicht Notional null.

## I. Können wir dynamische Liquiditätsveränderungen rekonstruieren?

Das Format erlaubt es: ein Snapshot setzt das Buch, Deltas ändern Level, `u` nummeriert die Updates. Im dekomprimierten Anfang der Stichprobe folgten 131 835 Deltas ohne `u`-Bruch. Ein ganzer Tag wurde nicht rekonstruiert. Ausführungen, Stornos und neue Limits sind auf diesen aggregierten Deltas nicht sauber trennbar. Nettoänderung ja, Drei-Wege-Zerlegung nur eingeschränkt und nur zusammen mit Trades.

## J. Können wir das mit unseren Public Trades synchronisieren?

Noch nicht gezeigt. Beide Seiten haben Millisekunden-Zeitstempel. Ein Join wurde nicht gerechnet. Die bekannte DOGE-Trade-Abdeckung aus dem Inventar vom 2026-11-26 beginnt erst am 2026-06-26 und hat sichtbare Monatslöcher, während das Orderbook-Archiv seit 2023 durchgehend ist. Die heutige FINAL-Zählung ist am ClickHouse-Speicherlimit gescheitert.

## K. Welche Module können später kanonisch wiederverwendet werden?

Nur durch Aufruf, nicht durch eine zweite Implementierung, und erst nach Freigabe:

- `compute_opi_metrics` und `load_orderflow_price_impact` für die Preiswirkung. OPI kennt das Orderbook nicht.
- `load_orderflow` und `apply_cvd` für Delta. Fehlende Buckets bleiben Lücken, nicht null.
- `process_rolling_close` beziehungsweise der publizierte ACTIVE-Stand für Poolgrenzen, mit `known_at` vor der Entscheidung.
- `MutableBook` in `ob200_walls.py` als vorhandene Snapshot/Delta-Anwendung für eigene ob200-Shadows. Das Bybit-Archiv ist ein anderes Dateiformat. Ob dieselbe Funktion es lesen kann, ist nicht geprüft und wird nicht stillschweigend angenommen.
- `orderbook_v2/features.py` für die schon definierten Imbalance-Bänder.

Ein kanonisches Price-MA-Faktor-Modul wurde nicht gefunden.

## L. Geschätzter Ressourcenbedarf

Schätzungen.

- Vier gesehene 2026-Tage im Mittel, mal 331 Tage: etwa 16 GiB ZIP für DOGE 2026. Einzelne Tage liegen bei 28 MB, 55 MB und 66 MB. Ein ob500-Tag 2025-01-15 hat 370 MB. Die volle Historie von 1410 Tagen ist deshalb keine seriöse Punktschätzung.
- Abgeleitete 1-Sekunden-Zeilen für 331 Tage: etwa 29 Millionen Zeilen. Bei 200 Bytes grob 6 GB vor Kompression. Ein Minutenraster ist etwa sechzigmal kleiner.
- Jetzt frei: etwa 6,3 GiB RAM, Swap fast voll, 151 GB Platte, ClickHouse-Limit 6,44 GiB bereits überschritten bei einer Leseabfrage, BTC-PD1-Worker etwa 1 GB RSS und 87 % einer CPU. Ein Massendownload oder eine schwere Rekonstruktion passt nicht in dieses Bild.

## M. Welche Daten fehlen noch?

- Spannenverteilung über viele Zeitpunkte, nicht ein Snapshot.
- Ein validierter Tages-Replay mit Lückenkennzeichnung.
- Frische Trade-Inventur ohne die Speichergrenze zu sprengen.
- Trade-Historie für die Orderbook-Jahre vor Juni 2026 und für die Löcher danach.
- Dieselbe Prüfung für BTC, SOL, BNB, XRP, LINK. XAU hat im gesehenen Collector kein Public-Trade-Flag.
- Nachweis der Zeitgleichheit von `cts` und `trade_ts`.

## N. Nächste Phase

DLR-P2, aber nicht jetzt und nicht als Bulk-Download. Nach Freigabe ein einzelner DOGEUSDT-Tag ob200, Rekonstruktion, Anteil der Zeit mit `FULL_COVERAGE` für ±1 % und ±2 %, und ein kleiner Join auf die Trades desselben Tages. Erst wenn das stabil ist, ein Monat. Die Literaturphase bleibt nebenher offen für die noch `UNVERIFIED` Quellen. Keine Strategie und kein Indikator in P2.

## O. Wurden Produktion oder Services verändert?

Nein. Neue Dateien nur unter `ob_forschungsarbeiten/`. Kein Schreibzugriff auf ClickHouse. Kein Prozess gestartet oder gestoppt. Kein Commit, kein Push.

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

Download in diesem Auftrag: Listing 149 822 Bytes, ZIP-Anfang 8 388 608 Bytes, ZIP-Ende 262 224 Bytes, arXiv-XML 22 267 Bytes. Summe 8 822 921 Bytes.
