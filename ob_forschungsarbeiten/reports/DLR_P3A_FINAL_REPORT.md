# DLR-P3A Fingerprint-Bericht

Status: `DLR_P3A_EXPLORATORY_CANDIDATES_FOUND`

Die vorher geschriebene Regel behält fünf Merkmale. Drei davon sind Preis oder Verkaufsnotional. Die tiefen-normalisierte Variante liegt fast auf dem rohen Verkaufsnotional. Beim fünften Merkmal dreht das Vorzeichen des Mittelwertunterschieds zwischen den Tagen.

Beide Tage waren schon in P2C und P3 verwendet. Die Ergebnisse sind explorativ. Sie sind keine unabhängige Validierung und kein Handelsnachweis.

## A bis Z

A. Unvollständig in der P3-Auswertung waren die vier weiteren Beobachtungsfenster, die Abstände außer ±1 %, drei der vier Normalisierungen, eine trennscharfe Wiederauffüllung, die getrennte Definition von H1-A und H6-A und die ereignisgenaue First-Passage-Wertung. Die einseitig abgeschnittene Absorption war methodisch widersprüchlich.

B. P3A berechnet 30, 60, 180, 300 und 900 Sekunden für jede Minutenentscheidung. Die Abdeckung steht in der Feature-Matrix.

C. Alle sieben kumulierten Abstände und die Normalisierungen Start, Mittelwert, Median und Ende sind gespeichert. Die sieben Zonen sind die Differenzen benachbarter kumulierter Bänder.

D. Nicht überlappende 15-Minuten-Fenster, explorative Grenze ±0,25 %. 26.11.: n=93, aufwärts 28, abwärts 12, seitwärts 53, unvollständig 0. 27.11.: n=93, aufwärts 28, abwärts 23, seitwärts 42, unvollständig 0.
Dieselbe Stichprobe, P3-Grenze ±0,50 %. 26.11.: n=93, aufwärts 4, abwärts 3, seitwärts 86, unvollständig 0. 27.11.: n=93, aufwärts 8, abwärts 7, seitwärts 78, unvollständig 0.

E. Auf dem nicht überlappenden 15-Minuten-Raster stimmen Sekunden-Mid und Ereignis-Mid bei ±0,25 % und bei ±0,10 % in allen 93 Fenstern überein: 0 verpasste Berührungen, 0 Klassenwechsel, an beiden Tagen. Auf dem abhängigen Minutenraster gibt es einzelne intrasekundäre Treffer. Bei ±0,25 % verpasst der Sekundentakt 3 von 1.395 Fenstern am 26.11. und 4 von 1.395 am 27.11.; die Klasse wechselt 3- beziehungsweise 5-mal. Bei ±0,10 % sind es 1 und 0 verpasste Berührungen, bei 5 und 3 Klassenwechseln. Bei ±0,50 % sind es am 26.11. 11 verpasste Berührungen und 12 Klassenwechsel, am 27.11. 3 und 3. Gegen die Trade-Preise wechselt die Klasse auf dem Minutenraster bei ±0,25 % etwa 100-mal je Tag. Ein identischer Zeitstempel auf beiden Seiten kam nicht vor.

F. Welche Merkmale sich vor Auf- und Abwärtsbewegungen unterscheiden, steht vollständig in `fingerprint_effect_sizes.csv`. Ein Unterschied ist hier die Median-Differenz auf dem nicht überlappenden Raster. Er ist keine Prognose.

G. Der Vergleich Bewegung gegen Seitwärtsphase ist die Spalte `MOVE_VERSUS_RANGE`. 80 Merkmale haben auf beiden Tagen in diesem Vergleich einen deutlich größeren Betrag als im Richtungsvergleich. Das sind Volatilitätsmerkmale.

H. Ein Merkmal beschreibt vor allem Volatilität, wenn sein Betrag bei Bewegung gegen Seitwärts größer ist als bei Aufwärts gegen Abwärts. Diese Merkmale sind von der Kandidatenliste ausgeschlossen.

I. Trendfortsetzung gegen Trendwende ist `CONTINUATION_VERSUS_REVERSAL`. Der vorherige Trend ist die 300-Sekunden-Richtung mit der unveränderten 2-Tick-Regel. Die Stichproben dieser Zellen sind klein.

J. Die medianen Absolutbeträge je Fenster stehen in `observation_window_comparison.csv`. Daraus wird kein bestes Fenster ausgewählt.

K. Tiefen-normalisierter Druck: 2026-11-26 Median |d| 0,17; 2026-11-27 Median |d| 0,59.
L. Dynamische Buchänderung: 2026-11-26 Median |d| 0,17; 2026-11-27 Median |d| 0,23.
M. Wiederauffüllung: 2026-11-26 Median |d| 0,15; 2026-11-27 Median |d| 0,50.
N. Zonenliquidität, nicht Order-Lebensdauer: 2026-11-26 Median |d| 0,16; 2026-11-27 Median |d| 0,10.
O. Preis und Volatilität: 2026-11-26 Median |d| 0,07; 2026-11-27 Median |d| 0,15.
O. Handelsfluss inklusive Delta und CVD-Änderung: 2026-11-26 Median |d| 0,23; 2026-11-27 Median |d| 0,43.
O. Kanonischer OPI: 2026-11-26 Median |d| 0,12; 2026-11-27 Median |d| 0,28.

Der absolute Cohen-d der vorherigen 300-Sekunden-Rendite im Richtungsvergleich beträgt 0,07 am 26.11. und 0,58 am 27.11. Ein Kandidat muss diesen Betrag auf beiden Tagen um mindestens 0,05 übertreffen.

P. Die gematchten Paare stehen in `matched_control_comparison.csv`. Die Nachbarn werden nur über vorherige Richtung, Rendite, Volatilität und Handelsnotional gewählt. Nicht gematchte Fälle sind ausgewiesen.

Q. Die Ausschlussvariante entfernt Entscheidungen, deren zukünftiges 15-Minuten-Fenster den 27.11. von 14:15 bis 15:15 UTC berührt. Ein Kandidat muss dort dasselbe Vorzeichen behalten und je Gruppe mindestens 8 Fälle haben.

R. Von 1096 Richtungsvergleichen mit zwei Medianen haben 508 auf beiden Tagen dasselbe Vorzeichen. Die übrigen werden nicht zu einem gemeinsamen Effekt zusammengezogen.

S. Die Effekttabelle enthält 32880 Zeilen. Jede Zeile ist ein Merkmal, ein Tag, ein Raster und ein Vergleich. Schwache Zeilen sind nicht gelöscht.

T. Die P3-Annahme, eine binäre Wiederauffüllung oder eine einseitig abgeschnittene Absorption trenne spätere Bewegungen, wird von P3A nicht wieder verwendet. Wo ein Merkmal am ersten Tag positiv und am zweiten Tag negativ ist, bleibt das als Widerspruch stehen.

U. Die Regel behält fünf Zeilen. Das ist keine bestätigte Prognose.

- `bin_600_300_signed`: Preisrendite von Minute −10 bis −5. Cohen-d 0,64 und 0,84, Median höher vor `UP_FIRST`. Das ist ein Preismerkmal. Gegen Seitwärts liegt |d| unter 0,09.
- `w30_total`: Handelsnotional der letzten 30 Sekunden, höher vor `DOWN_FIRST`. Cohen-d −0,50 und −0,75. Kein Orderbuchmerkmal.
- `bin_900_600_sell` und `bin_900_600_rel_sell`: aggressives Verkaufsnotional von Minute −15 bis −10 und dieselbe Größe geteilt durch die Bid-Tiefe. Cohen-d −0,30 gegen −0,31 am 26.11. und −0,81 gegen −0,82 am 27.11. Die Normalisierung verschiebt den Effekt praktisch nicht.
- `w180_d025_rel_sell_start`: die Mediane haben dasselbe Vorzeichen, die Mittelwerte nicht. Cohen-d ist am 26.11. +0,24 und am 27.11. −0,64. Diese Zeile erfüllt nur die Medianregel. Sie begründet keine spätere Hypothese.

Buchänderung und Wiederauffüllung bleiben unter der Regel. In den gematchten Paaren dreht ihr Vorzeichen zwischen den Tagen.

V. Nicht weiter als Fingerprint: die binäre Wiederauffüllungsregel, die einseitig abgeschnittene Absorption, identische Hypothesenpaare, eine Auswahl des besten Fensters auf diesen zwei Tagen und jede Zusammenfassung widersprüchlicher Tageszeichen.

W. Der 26.11. nutzt die originale Bybit-Trade-CSV, der 27.11. die vorhandene normalisierte CSV. Der Abgleich der ±1-%-Bid-Tiefe gegen P2 liegt bei 0,0000 USDT, der Abgleich der Buchänderung gegen P2B bei 0,0000 USDT. Preis-MA fehlt. Order-Lebensdauern lassen sich aus aggregierten Leveln nicht bestimmen. Lücken über 60 Sekunden machen die Handelsmerkmale des betroffenen Fensters ungültig, nicht null.

X. Spitze des zusätzlichen Prozesses: 373796 kB. Ein Replay zur Zeit. Die Artefaktgröße nach den Berichten steht in `resource_usage.json`.

Y. Eine spätere Prüfung auf weiteren Tagen ist nur sinnvoll, wenn die Frage vorher eingefroren wird. Dreißig Tage sind ein möglicher Umfang, kein automatischer Nachweis. Kalibrierung und ein unberührter Testblock müssen getrennt bleiben. Zwischen den Blöcken liegt ein Embargo von mindestens 15 Minuten plus der 5-Sekunden-Verzögerung. Überlappende Minuten bleiben abhängige Beobachtungen. Diese Phase hat keine weiteren Tage geladen.

Z. Nicht zulässig: ein Handelsvorteil, eine Entry- oder Exit-Regel, eine optimale Schwelle, eine kausale Aussage über einzelne Teilnehmer, eine Behauptung, das Orderbuch sei prognostisch, und jede Verwendung der beiden Tage als unberührte Stichprobe.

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
