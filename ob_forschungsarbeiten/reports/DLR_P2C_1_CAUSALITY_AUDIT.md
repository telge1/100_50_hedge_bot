# DLR-P2C-1 – Kausalitätsaudit

Technisches Gate: `DLR_P2C_CAUSALITY_GATE_PASS`

Pilotstag: DOGEUSDT Linear Perpetual, 2026-11-27 UTC. Die P2- und P2B-Dateien wurden gelesen und nicht überschrieben. Die korrigierte Auswertung liegt nur unter `results/dlr_p2c/`.

## Originale Berechnung

Die exportierten Ereignis-Returns stehen in `src/dlr_p2b/summarize.py`.

- `largest_events` wählt je Kategorie die 20 betragsgrößten 1-Sekunden-Änderungen des bereits zerlegten `book_bid` beziehungsweise `book_ask` über den ganzen Tag.
- `_event_row` setzt `from_idx = idx - 1`. `idx` ist die Sekunde, in der die abgeschlossene Buchänderung liegt. Das ist T1. `from_utc` und `mid_before` gehören zu T0 = T1 − 1 s.
- `_window_stat(..., forward=True)` rechnet `(mid[T0+h] / mid[T0] − 1) × 100`. Das Fenster ist `[T0, T0+h]`. Es enthält die Preisbewegung der Ereignisbildung und endet eine Sekunde vor T1+h.
- `_decluster` sortiert innerhalb der Kategorie nach dem Betrag der Buchänderung und behält Ereignisse mit mindestens 60 Sekunden Abstand. Das ist eine rückblickende Auswahl.
- `attach_paths` hängt `pre_*` und `post_*` an `from_idx` an. Horizonte: 5, 10, 30, 60, 300, 900 Sekunden.
- Fehlende Fenster liefert `_window_stat` als `None`. Sie werden nicht als Rendite 0 gespeichert.

Die Buchänderung selbst verwendet das Buch vor T0 und das Buch vor T1. In diesem Merkmal steckt kein späteres Buch. Der Fehler liegt in der Rendite: Referenzpreis ist P0, und das Fenster beginnt vor dem Informationszeitpunkt.

Ein Empfangszeitstempel ist im Archiv nicht vorhanden. T1 ist der frühestmögliche Informationszeitpunkt der Exchange-Zeit, nicht die Live-Verfügbarkeit.

## Reproduktion der 75 Ereignisse

Aus `results/dlr_p2b/exploratory_event_response.csv`, `decluster_kept` und ohne `both_sides`: 75 Ereignisse, 74 verschiedene T0, eines davon mit zwei Kategorien (`2026-11-27T14:41:31Z` ist nur ein Beispiel der Liste; der doppelte Zeitpunkt ist 14:41-nah in `overlap_and_clustering_audit.json` als Index 52891 dokumentiert). 33 Ereignisse liegen in 14:15–15:15 UTC.

Die originale Formel trifft die CSV mit maximaler absoluter Abweichung 0,0. Die extern genannten 5-Sekunden-Quoten sind damit die P2B-Formel, unveränderte Preise nicht als Treffer:

| Kategorie | Original 5 s | Original 300 s |
|---|---|---|
| Bid-Abnahme | 17/19 = 0,895 | 14/19 = 0,737 |
| Ask-Abnahme | 16/20 = 0,800 | 10/20 = 0,500 |
| Bid-Zunahme | 16/19 = 0,842 | 5/19 = 0,263 |
| Ask-Zunahme | 14/17 = 0,824 | 15/17 = 0,882 |

## Kausale Rendite

`Concurrent_Return = (mid[T1] / mid[T0] − 1) × 100`.

`Future_Return(h, d) = (mid[T1+d+h] / mid[T1+d] − 1) × 100`.

Median des Betrags der gleichzeitigen Bewegung: 0,0532 Prozentpunkte. Median des Betrags der originalen 5-Sekunden-Rendite: 0,0709. Das Verhältnis der Mediane liegt bei 0,80. Bei 34 von 75 Ereignissen ist der Betrag der gleichzeitigen Bewegung mindestens so groß wie der Betrag der originalen 5-Sekunden-Rendite.

Kausale 5-Sekunden-Quote ab T1, Delay 0, unverändert zählt nicht:

| Kategorie | Quote | steigend / fallend / unverändert | Median |
|---|---|---|---|
| Bid-Abnahme | 9/19 = 0,474 | 6 / 9 / 4 | 0 |
| Ask-Abnahme | 11/20 = 0,550 | 11 / 8 / 1 | +0,018 |
| Bid-Zunahme | 8/19 = 0,421 | 8 / 8 / 3 | 0 |
| Ask-Zunahme | 9/17 = 0,529 | 6 / 9 / 2 | −0,017 |

Primäre Verzögerung 1 Sekunde, Horizont 5 Sekunden, dieselbe retrospektive Stichprobe:

| Kategorie | Quote | Median |
|---|---|---|
| Bid-Abnahme | 9/19 = 0,474 | 0 |
| Ask-Abnahme | 7/20 = 0,350 | 0 |
| Bid-Zunahme | 8/19 = 0,421 | 0 |
| Ask-Zunahme | 7/17 = 0,412 | 0 |

Weitere Delays stehen in `delay_sensitivity.csv` und in Chart 02. Bei Bid-Abnahme fällt die 5-Sekunden-Quote von 0,474 bei Delay 0 auf 0,211 bei Delay 10 Sekunden (4/19), Median dann +0,035.

Die 300-Sekunden-Quote der Ask-Zunahme bleibt auf dieser retrospektiven Stichprobe bei 14/17 = 0,824 für Delay 0, 1, 5 und 10. Das ist ein sekundärer Horizont mit 17 Beobachtungen, kein vorab eingefrorener Replikationsbeleg.

## Preis schon während der Bildung

Kontextregel, vor der Auswertung festgelegt: 10-Sekunden-Rendite bis T0. `FLAT`, wenn der Mid-Price sich um höchstens zwei Ticks ändert.

Ereignisse mit unverändertem Mid während der Bildung sind fast leer: Bid-Abnahme 0, Ask-Zunahme 1. Höchstens ein Tick: Bid-Abnahme 2/4, Ask-Zunahme 3/6, Mediane nahe 0. Höchstens zwei Ticks: beide primären Kategorien 0,50. Die großen Ereignisse tragen in der Regel schon eine gleichzeitige Preisbewegung. Eine Aussage der Form „500.000 USDT Bid verschwinden bei stillstehendem Preis, danach fällt der Preis“ ist an dieser Stichprobe nicht belegbar.

## Baselines auf denselben 75 Ereignissen

Delay 1 s, Horizont 5 s. Unverändert ist kein Treffer.

| Regel | Quote | N |
|---|---|---|
| Momentum 5 / 10 / 30 / 60 s | 0,403 / 0,366 / 0,333 / 0,314 | 67 / 71 / 72 / 70 |
| Vorzeichen der gleichzeitigen Bewegung | 0,411 | 73 |
| Handelsdelta in [T0, T1) | 0,444 | 72 |
| Statische Imbalance an T1 | 0,387 | 75 |
| Kategorie der Buchänderung | 0,413 | 75 |

Die Buchänderung liegt in derselben Bandbreite wie die einfacheren Regeln. Der unbedingte Anteil fallender Sekunden über 86.394 gültige Sekunden ist 0,232, weil die meisten Sekunden unverändert sind (Median 0). Diese Tagesquote ist kein Vergleichspartner für eine Ereignisquote.

Gematchte Kontrollzeitpunkte, Seed 20261127, nur Merkmale bis zum Kontrollzeitpunkt, Abstand mindestens 120 s, Stunde ±1, vorherige 10-Sekunden-Rendite innerhalb 0,05 Prozentpunkten, Volatilitätsverhältnis 0,5 bis 2, Kontroll-|Buchänderung| unter P95. Spread wurde nicht gematcht, weil das P2B-Parquet keinen Spread führt. 10 Ereignisse ohne Partner. Kontrollquoten je Kategorie: 0,375 (N=16), 0,421 (N=19), 0,375 (N=16), 0,429 (N=14), Mediane 0. Ein Vorsprung der Ereignisse gegenüber diesen Kontrollen ist nicht erkennbar.

## Abverkauf und Abhängigkeit

14:15–15:15 UTC ist nachträglich definiert. Kausale 5-Sekunden-Quote ab T1, ohne dieses Fenster und ohne Horizontüberlappung hinein: Bid-Abnahme 4/10 = 0,40, Ask-Zunahme 5/12 = 0,417. Nur im Fenster: Ask-Zunahme 4/5 = 0,80.

Bei 300 s ohne das Fenster: Bid-Abnahme 5/10 = 0,50, Ask-Zunahme 9/12 = 0,75. Die zweite Zahl bleibt auf 12 retrospektiven Ereignissen erhöht. Sie ist kein live verwendbares Regime.

Überlappung der bestehenden 75: V1 = 75 innerhalb der Kategorie. V2, vorwärts und kategorieübergreifend, 60 s, ohne Betragssortierung: 54. V3, nicht überlappende Vorwärtsfenster: 70 bei 5 s, 54 bei 60 s, 35 bei 300 s. Das sind keine unabhängigen Bernoulli-Versuche. Es wurde kein Binomialintervall ausgegeben.

## Freeze

`configs/dlr_p2c_frozen_replication_config.json`, geschrieben 2026-11-28T17:07:55Z.

SHA256 der Dateibytes: `f67dd60402ba18378bed47f12106012ab58a510db8709955e1e7fd249f2a8161`

Absolute P99 aus allen 86.398 endlichen 1-Sekunden-Beträgen, nicht aus der Top-20-Liste: Bid 832.586,37 USDT, Ask 828.614,48 USDT. Relative P99, Betrag der Buchänderung an T1 geteilt durch die Tiefe derselben Seite an T0: Bid 0,1462, Ask 0,1488.

Primärzelle: H1 Bid-Abnahme und H2 Ask-Zunahme, getrennt, Schwelle P99, Horizont 5 s, Delay 1 s. Die Datei wurde danach nicht geändert. Der zweite Tag wurde danach geladen (Datei-Zeit 18:09:29 Ortszeit).
