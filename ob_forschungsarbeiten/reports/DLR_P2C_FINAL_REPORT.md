# DLR-P2C Abschluss

**Status:** `DLR_P2C_REPLICATION_NO_OBSERVED_SUPPORT`

Technisches Gate davor: `DLR_P2C_CAUSALITY_GATE_PASS`. Die Methodik ist gelaufen. Die primären Hypothesen H1 und H2 haben auf der vorab eingefrorenen Zelle keine beobachtete Unterstützung.

Pilot: DOGEUSDT Linear, 2026-11-27. Replikation: 2026-11-26. Kein DLR-P3.

## A. Waren die ursprünglichen Ereignis-Returns bereits kausal korrekt?

Nein. Die 75 Ereignisse und ihre CSV-Renditen sind exakt reproduziert (maximale absolute Abweichung 0,0). Die Rendite selbst ist nicht streng kausal.

## B. Welcher Zeitversatz wurde gefunden?

In `src/dlr_p2b/summarize.py` setzt `_event_row` den Ereignisstempel auf T0 = `idx − 1`. `idx` ist T1, die Sekunde, in der die Buchänderung von B0 nach B1 feststeht. `_window_stat` rechnet `(mid[T0+h] / mid[T0] − 1) × 100`. Referenzpreis ist P0. Das Fenster enthält die gleichzeitige Bewegung und endet bei T1+(h−1).

Die Buchänderung selbst verwendet nur B0 und B1. Ein späteres Buch steckt in diesem Merkmal nicht. Ein Empfangszeitstempel fehlt. T1 ist der frühestmögliche Archivzeitpunkt.

Die korrigierte Rendite ist `(mid[T1+d+h] / mid[T1+d] − 1) × 100`. Der synthetische Test, in dem der Preis nur während der Bildung springt und danach stillsteht, liefert die zukünftige Rendite 0.

## C. Wie verändern sich die Quoten nach der Korrektur?

Original 5 s, unverändert zählt nicht: Bid-Abnahme 17/19 = 0,895, Ask-Abnahme 16/20 = 0,800, Bid-Zunahme 16/19 = 0,842, Ask-Zunahme 14/17 = 0,824.

Kausal ab T1, Delay 0, Horizont 5 s: 9/19 = 0,474, 11/20 = 0,550, 8/19 = 0,421, 9/17 = 0,529. Mediane 0, +0,018, 0, −0,017.

Original 300 s: Bid-Abnahme 14/19 = 0,737, Ask-Zunahme 15/17 = 0,882. Kausal ab T1: Bid-Abnahme 11/19 = 0,579, Ask-Zunahme 14/17 = 0,824.

## D. Verzögerung 1, 2, 5 und 10 Sekunden

Dieselbe retrospektive Stichprobe, Horizont 5 s.

| Kategorie | 0 s | 1 s | 2 s | 5 s | 10 s |
|---|---|---|---|---|---|
| Bid-Abnahme | 0,474 | 0,474 | 0,368 | 0,421 | 0,211 |
| Ask-Abnahme | 0,550 | 0,350 | 0,300 | 0,450 | 0,500 |
| Bid-Zunahme | 0,421 | 0,421 | 0,421 | 0,263 | 0,368 |
| Ask-Zunahme | 0,529 | 0,412 | 0,294 | 0,471 | 0,529 |

Die primäre Zelle ist Delay 1 s. Dort liegen die vier Quoten zwischen 0,35 und 0,47, die Mediane bei 0. Bei Bid-Abnahme und Delay 10 s ist die Quote 4/19 = 0,211 und der Median +0,035. Die 300-Sekunden-Ask-Zunahme dieser 17 Ereignisse bleibt über alle fünf Delays bei 14/17. Das wurde nicht zur primären Regel erhoben.

## E. Anteil der Bewegung während der Ereignisbildung

Median |gleichzeitig| = 0,0532 Prozentpunkte. Median |originale 5 s| = 0,0709. Median des Verhältnisses = 0,80. Bei 45,3 % der 75 Ereignisse ist die gleichzeitige Bewegung betragsmäßig mindestens so groß wie die originale 5-Sekunden-Rendite. Median |kausale 5 s ab T1| = 0,0349.

## F. Bleibt das Muster bei unverändertem Mid während der Bildung?

Nein, soweit die Stichprobe reicht. Unveränderter Mid: Bid-Abnahme 0 Ereignisse, Ask-Zunahme 1 Ereignis mit anschließender positiver 5-Sekunden-Rendite. Höchstens ein Tick: Bid-Abnahme 2/4, Ask-Zunahme 3/6. Höchstens zwei Ticks: beide 0,50. Die großen Buchänderungen des Pilottags gehen meist mit einer gleichzeitigen Preisbewegung einher. Fälle ohne anschließende Bewegung sind in den Zählern als `flat` enthalten und sind keine Treffer.

## G. Besser als Momentum?

Auf denselben 75 Ereignissen, Delay 1 s, Horizont 5 s: Kategorie der Buchänderung 0,413 (N=75). Momentum 5/10/30/60 s: 0,403 / 0,366 / 0,333 / 0,314. Die Buchänderung liegt knapp über dem kurzen Momentum und unter dem Handelsdelta (0,444). Ein klarer zusätzlicher Informationsgehalt ist daran nicht zu sehen. Auf dem zweiten Tag liegt die eingefrorene Bid-Abnahme bei 0,278 und das 10-Sekunden-Momentum auf denselben 54 Ereignissen bei 0,222. Beide sind niedrig, der Median der Ereignisse ist 0.

## H. Besser als normale Vergleichszeitpunkte?

Die gematchten Kontrollen (Seed 20261127, nur bekannte Merkmale, 10 Ereignisse ohne Partner) haben Quoten 0,375 bis 0,429 und Median 0. Die Ereignisregel auf Delay 1 s hat 0,413. Ein Vorsprung ist nicht erkennbar. Der unbedingte Fall-Anteil aller Sekunden (0,232) ist dafür der falsche Vergleich, weil die meisten Sekunden unverändert sind.

## I. Außerhalb des großen Abverkaufs?

Das Fenster 14:15–15:15 UTC ist nachträglich. Kausale 5 s ab T1, Fenster und hineinreichenden Horizont ausgeschlossen: Bid-Abnahme 4/10 = 0,40, Ask-Zunahme 5/12 = 0,417. Nur im Fenster: Ask-Zunahme 4/5. Bei 300 s ohne Fenster bleibt Ask-Zunahme bei 9/12 = 0,75 auf der retrospektiven Liste. Das ist eine kleine, einseitige, nachträglich geschnittene Stichprobe.

## J. Wie viele nicht überlappende Beobachtungen bleiben?

Von 75 Kategorie-Ereignissen: 74 Zeitpunkte, ein Zeitpunkt mit zwei Kategorien. Vorwärts und kategorieübergreifend, 60 s: 54. Nicht überlappende Vorwärtsfenster: 70 bei 5 s, 54 bei 60 s, 35 bei 300 s. Das sind abhängige Beobachtungen. Es wurde kein Unabhängigkeitsintervall gerechnet.

## K. Welcher zweite Tag, und warum?

2026-11-26 UTC, der unmittelbar vorhergehende Kalendertag. Archiv und originales Trade-CSV waren vollständig genug (siehe P2C-2). Die drei älteren Tage wurden nicht geladen.

## L. Waren die Regeln vorher eingefroren?

Ja. `configs/dlr_p2c_frozen_replication_config.json`, Erstellungszeit 2026-11-28T17:07:55Z. SHA256 `f67dd60402ba18378bed47f12106012ab58a510db8709955e1e7fd249f2a8161`. Die Rohdateien des zweiten Tages tragen die Zeit 18:09:29 Ortszeit, nach dem Freeze.

## M. Wurde die Frozen Configuration unverändert verwendet?

Ja. Der Lauf bricht ab, wenn der Hash abweicht. Der Hash der Dateibytes ist nach der Replikation derselbe. Schwellen, Horizont, Delay und Entclusterung wurden am zweiten Tag nicht nachgezogen.

## N. Konnten H1 und H2 auf dem zweiten Tag vorläufig reproduziert werden?

Nein.

H1, absolute P99, Delay 1 s, Horizont 5 s: 15 fallend, 17 steigend, 22 unverändert, N=54, Quote 0,278, Median 0.

H2, dieselbe Zelle: 25 fallend, 16 steigend, 43 unverändert, N=84, Quote 0,298, Median 0.

Status beider Hypothesen: `NO_OBSERVED_SUPPORT`.

## O. Welche Ergebnisse widersprechen den Hypothesen?

- Die korrigierten 5-Sekunden-Quoten des ersten Tages liegen bei etwa 0,35 bis 0,55, die Mediane bei 0.
- H1 auf dem zweiten Tag hat mehr steigende als fallende Preise.
- H2 bei 300 s auf der eingefrorenen P99 des zweiten Tages: 48 steigend, 29 fallend, Median +0,044.
- Die retrospektive Top-20-Diagnose der Bid-Abnahme, 5 s, zweiter Tag: 11 steigend, 8 fallend.
- Die Kategorie der Buchänderung schlägt auf den 75 Ereignissen weder Handelsdelta noch die gematchten Kontrollen.

Die 300-Sekunden-Ask-Zunahme der 17 retrospektiven Ereignisse des ersten Tages (14/17, und 9/12 außerhalb des Abverkaufsfensters) bleibt eine einzelne sekundäre Beobachtung. Sie wurde durch die eingefrorene Regel auf dem zweiten Tag nicht reproduziert.

## P. Besteht die Zone 0,25–0,50 % auch am zweiten Tag?

Ja, als Anteil der relativen Distanzzone. Median bis 2 %: 27.11. Bid 0,414 und Ask 0,449, 26.11. Bid 0,421 und Ask 0,444.

## Q. Moving Liquidity und Persistent Liquidity

Die relative Zone folgt dem Mid-Price weitgehend, weil sie relativ definiert ist. Als „moving“ im 60-Sekunden-Fenster zählen am 26.11. etwa 13,8 Tausend Sekunden je Seite. „Persistent“ sind 40 Bid- und 30 Ask-Sekunden. Über 72 Tausend Sekunden bleiben `CLASSIFICATION_UNCERTAIN`. Eine Unterscheidung der anschließenden Preisreaktion ist daraus nicht tragfähig. Status H3: `MIXED_RESULTS`. Status H4: `INSUFFICIENT_DATA`. Keine Order-Identität.

## R. Datenqualität

Der 26.11. hat eine lückenlose `u+1`-Kette, keine gekreuzten Bücher, 86.399 gültige Sekunden und null Identitätsbrüche. Die schlanke Rekonstruktion trifft die P2B-Buchänderung des 27.11. auf 0,0 USDT. Das Trade-CSV ist das originale Bybit-Archiv, nicht ClickHouse: 138.905 Zeilen, keine Duplikate, keine Notional-Abweichung über 0,01. Vier Pausen über 60 s werden nicht als handelsfreie Zeit gelesen. Empfangszeiten fehlen. Level 2 ist aggregiert. Der Spread ging nicht in das Matching ein. Das Abverkaufsfenster und die Top-20-Liste sind rückblickend.

## S. Ressourcen

Ein Replay zur Zeit, nice 19. Peak RSS 242.560 kB. Download 45.862.570 Bytes (Orderbuch 40.378.931, Trades 5.483.639). Ergebnisdateien und Charts vor den Berichten zusammen unter 2 MB. Der BTC-Worker und die Collector liefen weiter. Keine Datenbankschreibung.

## T. Was noch nicht zulässig ist

Zwei Tage sind kein Nachweis einer Handelsregel. Die Quoten sind keine gebührenbereinigte Trefferquote und keine Ausführung. Die 300-Sekunden-Beobachtung des ersten Tages darf nicht nachträglich zur primären Hypothese erklärt werden. Die relative Zone belegt keine nachziehenden Orders. Kontrollen, die später am selben Tag liegen, sind keine Live-Regel. Abhängige Fenster sind keine unabhängigen Versuche.

## U. Nächste Forschungsphase

DLR-P3 startet nicht. Die 5-Sekunden-Primärzelle ist für diese beiden Tage abgeschlossen und ohne beobachtete Unterstützung. Ein späterer, eigene Freigabe verlangender Schritt könnte nur die übrig gebliebene 300-Sekunden-Beobachtung als neue Hypothese festschreiben, bevor irgendein weiterer Tag geöffnet wird. Dieser Auftrag lädt keinen weiteren Tag, setzt keine Schwelle nach Trefferquote und baut keine Entry- oder Exit-Regel.

## Bestätigungen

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

Hypothesen: H1 `NO_OBSERVED_SUPPORT`, H2 `NO_OBSERVED_SUPPORT`, H3 `MIXED_RESULTS`, H4 `INSUFFICIENT_DATA`.
