# DLR-P2C-2 – Unabhängige Replikation

Abschluss der Hypothesen: H1 `NO_OBSERVED_SUPPORT`, H2 `NO_OBSERVED_SUPPORT`, H3 `MIXED_RESULTS`, H4 `INSUFFICIENT_DATA`.

## Tagwahl

Bevorzugter Tag 2026-11-26. Orderbucharchiv HTTP 200, 40.378.931 Bytes, Name `ob200`. Originales Bybit-Trade-Archiv HTTP 200, 5.483.639 Bytes. Die Schwellen waren zu diesem Zeitpunkt bereits gehasht. 2026-11-25, 2026-11-24 und 2026-11-23 wurden nur per Größe geprüft und nicht geladen, weil der bevorzugte Tag technisch verwendbar war. Keine Auswahl nach Volatilität oder Trefferzahl.

## Datenqualität 2026-11-26

Schlanke Wiederverwendung von `ResearchBook` und `decompose_side`. Gegenprobe am 27.11.: maximale absolute Abweichung von `book_bid_h1` und `book_ask_h1` gegenüber dem P2B-Parquet ist 0,0 USDT auf 86.398 Vergleichen.

| Prüfung | Wert |
|---|---|
| Ereignisse im Archiv | 745.274 |
| Snapshots / Deltas | 1 / 745.270 |
| `u+1` fortlaufend | 745.270 |
| Sequenzlücken | 0 |
| Gekreuzte Bücher | 0 |
| Außerhalb des Tages | 3 |
| Gültige Sekunden | 86.399 |
| Identitätsbrüche der Rekonstruktion | 0 |
| Heatmap außerhalb 0,05000–0,07000 | 0 |
| Peak RSS | 242.560 kB |

Trades: originales Bybit-CSV, 138.905 Zeilen, 0 doppelte `trdMatchID`, 0 Abweichungen von `foreignNotional` gegen Preis mal Größe über 0,01. Vier Pausen über 60 s, längste 67,4 s. Eine Pause ist keine belegte handelsfreie Zeit. Orderbuchauswertungen und tradeabhängige Auswertungen bleiben getrennt. ClickHouse wurde für diesen Tag nicht verwendet. RPI-Zeilen bleiben im Bestand.

## Eingefrorene Regel auf dem 26.11.

Delay 1 s, vorwärts, kategorieübergreifend, 60 s. Unveränderte Preise sind keine Treffer.

Primäre absolute P99, Horizont 5 s:

| Kategorie | N | Quote | steigend / fallend / unverändert | Median | Momentum 10 s, dieselben Ereignisse |
|---|---|---|---|---|---|
| Bid-Abnahme | 54 | 0,278 | 17 / 15 / 22 | 0 | 0,222 |
| Ask-Abnahme | 49 | 0,286 | 14 / 12 / 23 | 0 | — |
| Bid-Zunahme | 105 | 0,248 | 26 / 21 / 58 | 0 | — |
| Ask-Zunahme | 84 | 0,298 | 16 / 25 / 43 | 0 | 0,155 |

H1: fallend ist die Minderheit der bewegten Sekunden. H2: unter den 41 bewegten Sekunden sind 25 gefallen und 16 gestiegen, 43 bleiben unverändert. Die vorab festgelegte Quote ist 25/84. Der Median ist 0.

Dieselbe Schwelle, Horizont 300 s, weiterhin sekundär:

| Kategorie | N | Quote | steigend / fallend / unverändert | Median |
|---|---|---|---|---|
| Bid-Abnahme | 53 | 0,547 | 23 / 29 / 1 | −0,035 |
| Ask-Zunahme | 84 | 0,345 | 48 / 29 / 7 | +0,044 |

Die 300-Sekunden-Ask-Zunahme des ersten Tages kehrt sich auf der eingefrorenen Regel um: mehr steigende Preise, positiver Median.

Relative P99, Horizont 5 s, Delay 1 s: Bid-Abnahme 16/55 = 0,291, Ask-Zunahme 43/146 = 0,295, Mediane 0. Die relative Schwelle wurde nicht nachträglich an den zweiten Tag angepasst.

Retrospektive Top-20-Diagnose, ausdrücklich keine Bestätigung der eingefrorenen Regel. Horizont 5 s, Delay 1 s: Bid-Abnahme 8/20 = 0,40 (11 steigend, 8 fallend), Ask-Zunahme 5/20 = 0,25. Horizont 300 s: Bid-Abnahme 14/20 = 0,70, Ask-Zunahme 9/20 = 0,45. Die 0,70 ist die Diagnose der größten Ereignisse im Rückblick und darf nicht als Out-of-Sample-Treffer der P99-Regel gelesen werden.

## Zone 0,25–0,50 %

Medianer Anteil an der sichtbaren Tiefe bis 2 %, 86.399 vollständige Sekunden:

| Tag | Bid | Ask |
|---|---|---|
| 2026-11-27 | 0,414 | 0,449 |
| 2026-11-26 | 0,421 | 0,444 |

Die Konzentration dieser relativen Zone ist an beiden Tagen sichtbar. Sieben Zonen und die Perzentile stehen in `liquidity_zone_comparison.csv` und Chart 08.

## Moving und persistent

Rückwärtsfenster, Zone 0,25–0,50 %. Persistent: Schwerpunkt bleibt innerhalb von 3 Ticks, während der Mid-Price mehr als 5 Ticks läuft. Moving: Schwerpunkt folgt dem Mid innerhalb von 3 Ticks. Sonst `CLASSIFICATION_UNCERTAIN`.

Fenster 60 s, 2026-11-26: Bid moving 13.789, persistent 40, uncertain 72.510. Ask moving 13.795, persistent 30, uncertain 72.514. Am 27.11. ist persistent ebenfalls klein (Bid 113, Ask 76) und uncertain die Mehrheit.

Weil die Zone relativ zum Mid definiert ist, folgt ihr Schwerpunkt dem Preis weitgehend durch die Definition. Das ist kein Nachweis, dass bestimmte Orders nachgezogen werden. Die persistente Klasse ist zu klein für eine Preisreaktionsaussage. Keine Order-Identität, keine Market-Maker-Identität.

## Was der zweite Tag der Hypothese widerspricht

- H1 auf der Primärzelle: 17 steigend gegen 15 fallend, Quote 0,278, Median 0.
- H2 auf der Primärzelle: Quote 0,298, Median 0, 43 unverändert.
- H2 bei 300 s auf der eingefrorenen P99: 48 steigend gegen 29 fallend, Median +0,044.
- Die retrospektive 5-Sekunden-Diagnose der größten Bid-Abnahmen zeigt 11 steigend gegen 8 fallend.

Wenige Ereignisse wären ein gültiges Ergebnis gewesen. Hier sind die Stichproben groß genug, um die Primärzelle als ohne beobachtete Unterstützung zu werten. Zwei Tage bleiben kein Strategiebeweis, auch dann, wenn eine sekundäre Zelle anders aussieht.
