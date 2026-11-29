# DLR-P3 Abschluss

**Status:** `DLR_P3_MARKET_STATE_RESEARCH_COMPLETE_WITH_LIMITATIONS`

Die Fünf-Sekunden-Hypothese aus DLR-P2C bleibt abgeschlossen. Diese Phase untersucht Marktzustände über ein Beobachtungsfenster von 5 Minuten, mit 5 Sekunden Informationsverzögerung und einem primären Zukunftsfenster von 15 Minuten. Beide Tage, 2026-11-26 und 2026-11-27, waren schon in P2C verwendet. Sie sind Entwicklungsdaten, keine unberührte Stichprobe.

Die kanonische Buchrekonstruktion trifft die gespeicherte P2-Widerstandsserie und die P2B-Buchänderung des 27.11. mit maximaler absoluter Abweichung 0,0 USDT. Identitätsbrüche der Zerlegung: 0 an beiden Tagen.

Die Statusregel stand vor der Auswertung fest. Ein Zustand gilt nur dann als vorläufig gestützt, wenn auf dem nicht überlappenden 15-Minuten-Raster jede Seite an beiden Tagen mindestens 20 gültige Fälle hat und die erwartete First-Passage-Quote die Quote derselben vorherigen Preisrichtung um mindestens 10 Prozentpunkte übersteigt. Das Minutenraster darf diesen Status nicht anheben.

## A. Lässt sich der Handelsdruck relativ zur Liquidität messen?

Ja, als Verhältnis. Primär ist das Verkaufsnotional der letzten 5 Minuten geteilt durch den Bid-Widerstand bis 1 % am Beginn dieses Fensters. Fehlende Abdeckung bleibt leer und wird nicht als null Liquidität gezählt. Auf den Minutenentscheidungen gibt es 1.385 gültige Verkaufsverhältnisse am 27.11. und 1.380 am 26.11. Der Median liegt bei 0,0088 beziehungsweise 0,0062. Verhältnisse über 1 sind zulässig, weil dasselbe Preisniveau nach einer Auffüllung erneut gehandelt werden kann. Das Verhältnis ist keine Verbrauchsquote des Buchs.

## B. Wie stark streut die Preiswirkung bei vergleichbarem Druck?

Die gleichzeitige Abwärtsbewegung hat auf beiden Tagen den Median 0. Der Spearman-Rang zwischen Verkaufsnotional und Abwärtsbewegung beträgt 0,24 am 27.11. und 0,35 am 26.11. Ein großer Teil der 5-Minuten-Fenster bewegt den Mid kaum, auch wenn gehandelt wird. Die bekannte Stelle 14:39:00–14:39:30 zeigt dasselbe in einem kurzen Fenster: 2.153.089,93 USDT Verkäufe, Mid-Änderung etwa −0,035 %.

## C. Welche Rolle hat der statische Widerstand?

Er ist der Nenner des relativen Drucks. Am Beginn des 14:39-Fensters in der 5-Minuten-Zeile 14:39:00 liegt der Bid-Widerstand bis 1 % bei 6,61 Mio. USDT. Der relative Verkaufsdruck dieser Zeile ist 0,22. Der Widerstand skaliert das Notional. Er erzeugt auf diesen zwei Tagen keine engere Beziehung zur gleichzeitigen Preisbewegung als das Notional selbst.

## D. Verbessert die Orderbook-Normalisierung die Beschreibung?

Nein, in der gleichzeitigen Beschreibung. Der Rangkorrelationskoeffizient des relativen Verkaufsdrucks mit der Abwärtsbewegung ist 0,23 am 27.11. und 0,35 am 26.11. Das rohe Verkaufsnotional liegt bei 0,24 und 0,35. Die Normalisierung verändert die Beschreibung praktisch nicht. Das ist keine Aussage über eine Handelsregel.

## E. Lassen sich Wiederauffüllungen zuverlässig erfassen?

Die vorab festgelegte Regel zählt eine aggregierte Größe auf einem festen Tick, die auf höchstens die Hälfte fällt und innerhalb von 300 Sekunden wieder auf mindestens 80 % der Menge davor steigt, solange der Tick beobachtbar bleibt. Gezählt wurden 26.120 Bid- und 25.058 Ask-Abschlüsse am 27.11., sowie 19.600 und 18.191 am 26.11. In jedem der 1.405 Fünf-Minuten-Entscheidungen je Tag liegt mindestens ein solcher Abschluss. Das Merkmal trennt deshalb keine Marktzustände. Es ist eine beobachtete Mengenrückkehr, keine Order-Identität und keine Trennung von Storno, Ausführung und neuer Limit-Order. Die Schwellen 50 % und 80 % wurden nach diesem Befund nicht angepasst.

## F. Worin unterscheiden sich die sechs Zustände?

Variante A trennt sie noch nicht. H1-A und H6-A sind dieselbe Bedingung: vorheriger Abwärtsschritt und hoher relativer Verkaufsdruck. H2-A und H5-A sind dieselbe Bedingung auf der Kaufseite. Die Trennung sollte über die Preiswirkung kommen.

H1-B verlangt zusätzlich eine niedrige Abwärtsbewegung. Diese Kombination hat an beiden Tagen 0 Fälle, im Minutenraster und im 15-Minuten-Raster. Hoher relativer Verkaufsdruck liegt in diesen Daten nicht im unteren Viertel der Abwärtsbewegung. Eine bullische Absorption in der festgelegten Form wurde nicht beobachtet. H2-B, das Spiegelbild, hat ebenfalls 0 Fälle.

H6-B verlangt hohe Verkaufs-Effizienz. Im abhängigen Minutenraster sind das 51 Fälle am 27.11. und 37 am 26.11. Im nicht überlappenden Raster bleiben 6 und 1.

## G. Was geschieht in den folgenden 15 Minuten?

Auf dem nicht überlappenden Raster, ±0,50 %, Delay 5 Sekunden, wird meist keine Grenze erreicht.

| Tag | N | zuerst oben | zuerst unten | keine Grenze |
|---|---|---|---|---|
| 2026-11-26 | 93 | 4,3 % | 3,2 % | 92,5 % |
| 2026-11-27 | 93 | 8,6 % | 7,5 % | 83,9 % |

H1-A, nicht überlappend: 27.11. 12 Fälle, oben 0,25, unten 0,25, keine Grenze 0,50, Median des 15-Minuten-Returns +0,20 %. 26.11. 10 Fälle, oben 0,00, unten 0,10, keine Grenze 0,90, Median −0,035 %. Die Richtung dreht sich zwischen den Tagen um. Beide Stichproben liegen unter 20.

## H. Wie oft wird zuerst die obere Grenze erreicht?

Minutenentscheidungen, abhängige Fenster, alle gültigen Zeilen, N = 1.405 je Tag.

| Grenze | 26.11. oben | 27.11. oben |
|---|---|---|
| ±0,25 % | 380 / 1.405 = 27,0 % | 487 / 1.405 = 34,7 % |
| ±0,50 % | 55 / 1.405 = 3,9 % | 148 / 1.405 = 10,5 % |
| ±1,00 % | 12 / 1.405 = 0,85 % | 48 / 1.405 = 3,4 % |

Das nicht überlappende Raster bei ±0,50 % bleibt bei 4,3 % und 8,6 %.

## I. Wie oft wird zuerst die untere Grenze erreicht?

| Grenze | 26.11. unten | 27.11. unten |
|---|---|---|
| ±0,25 % | 283 / 1.405 = 20,1 % | 368 / 1.405 = 26,2 % |
| ±0,50 % | 52 / 1.405 = 3,7 % | 114 / 1.405 = 8,1 % |
| ±1,00 % | 15 / 1.405 = 1,1 % | 36 / 1.405 = 2,6 % |

Nicht überlappend, ±0,50 %: 3,2 % und 7,5 %.

## J. Wie oft wird keine Grenze erreicht?

Bei ±0,50 % im Minutenraster: 1.298 / 1.405 = 92,4 % am 26.11. und 1.143 / 1.405 = 81,4 % am 27.11. Nicht überlappend: 92,5 % und 83,9 %. Bei ±1,00 % bleiben 98,1 % und 94,0 % ohne Berührung. `NEITHER_REACHED` bleibt im Nenner.

## K. Wie groß sind die Stichproben?

Minutenraster: 1.405 Entscheidungen je Tag. Fünf-Minuten-Raster: etwa ein Fünftel davon. Nicht überlappendes 15-Minuten-Raster: 93 gültige unbedingte Fälle je Tag. H1-A dort: 12 und 10. H3-A: 20 und 16. H4-A: 21 und 19. H1-B: 0 und 0. Gematchte Kontrollen für H1-A: 4 von 12 am 27.11. zugeordnet, 8 ohne Partner; 7 von 10 am 26.11., 3 ohne Partner.

## L. Was bleibt ohne überlappende Fenster?

Die nicht überlappende Quote von H1-A liegt am 27.11. 10,7 Prozentpunkte über der Abwärts-Baseline und am 26.11. 3,0 Prozentpunkte darunter. H6-A hebt die untere Quote am 27.11. um 13,6 Punkte bei 12 Fällen und am 26.11. um 3,9 Punkte bei 10 Fällen. Keine Variante erfüllt an beiden Tagen zugleich n ≥ 20 und 10 Punkte Abstand. Der vorab festgelegte Status aller sechs Hypothesen ist `INSUFFICIENT_DATA`.

## M. Was bleibt bei 5 Sekunden Verzögerung?

Bei H1-A ist die obere Quote am 27.11. bei Delay 0, 5 und 30 Sekunden jeweils 0,25 (N = 12) und am 26.11. jeweils 0,00 (N = 10). Die Verzögerung verschiebt dieses kleine Ergebnis nicht. Sie erzeugt auch keine größere Stichprobe.

## N. Liefern die DLR-Merkmale etwas über Preis und Momentum hinaus?

Auf dem abhängigen Minutenraster hebt H1-A die obere Quote am 27.11. nur um 3,2 Punkte und senkt sie am 26.11. um 2,8 Punkte. H6-A hebt die untere Quote in beiden abhängigen Rastern, die Mehrheit der Fälle berührt ±0,50 % trotzdem nicht. Auf dem nicht überlappenden Raster reicht die Fallzahl nicht für die festgelegte Stützschwelle, und die Richtung von H1-A ist zwischen den Tagen entgegengesetzt. Ein zusätzlicher Informationsgehalt über die vorherige Preisrichtung ist damit nicht belegt.

## O. Liefern sie etwas über Delta und OPI hinaus?

Das Vorzeichen des kanonischen `opi_delta` auf dem nicht überlappenden 27.11. hat bei negativem OPI 43 Fälle, oben 0,14, unten 0,12, keine Grenze 0,74. Das liegt nahe an der Gruppe mit vorherigem Abwärtsschritt (35 Fälle, oben 0,14, unten 0,11). Ein Verkaufs-Ungleichgewicht der Trades hat 55 Fälle, oben 0,11, unten 0,09, keine Grenze 0,80. Die Orderbook-Zustände trennen sich davon auf diesen zwei Tagen nicht in einer Weise, die die festgelegte Schwelle erreicht.

## P. Welche Hypothesen werden nicht gestützt?

Alle sechs, unter der festgelegten Regel: `INSUFFICIENT_DATA`. Zusätzlich ist die Absorption in Variante B an beiden Tagen leer. Das ist stärker als eine kleine Stichprobe: die definierte Kombination aus hohem Druck und geringer Preiswirkung kommt nicht vor.

## Q. Welche Gegenbeispiele gibt es?

Das Fenster [14:39:00, 14:39:30) am 27.11. hat 2.153.089,93 USDT aggressive Verkäufe. Die Zahl trifft die gespeicherte P2B-Zeile. Der Mid ändert sich in diesen 30 Sekunden nur um etwa −0,035 %. Die Entscheidung 14:40:00, deren Zukunft nach diesem Fenster beginnt, hat nach 15 Minuten einen Return von −1,18 % und nach 5 Minuten +0,16 %. Die kleine sofortige Preiswirkung ist keine Umkehr. Die Entscheidung 14:39:00, deren Zukunft das Verkaufsfenster noch enthält, liegt nach 15 Minuten bei −1,48 %. Das ist eine retrospektive Diagnose, kein Prognosenachweis.

## R. Unterschiede zwischen den Tagen

Am 26.11. bleibt ±0,50 % in 92,5 % der nicht überlappenden Fenster unberührt, am 27.11. in 83,9 %. Der 27.11. enthält den bekannten Abverkauf. Die Trades des 26.11. sind das originale Bybit-CSV, die des 27.11. das bereits normalisierte ClickHouse-CSV aus P2B. Jeder Tag hat vier Trade-Pausen über 60 Sekunden. Eine Pause ist keine belegte handelsfreie Zeit. Orderbuch und Trades bleiben getrennte Quellen.

## S. Was könnte eine spätere Prüfung rechtfertigen?

Nur als neue, vorher eingefrorene Frage, nicht als Fortsetzung dieser Schwellen. Offen ist, ob eine anders definierte Trennung von „Druck mit wenig Bewegung“ und „Druck mit viel Bewegung“ auf einem späteren Tag überhaupt Fälle erzeugt. Die jetzige Variante B erzeugt keine. Ebenso offen ist, ob die leichte Häufung unterer Berührungen nach hohem relativem Verkaufsdruck (H6-A) außerhalb dieser zwei Tage noch sichtbar ist. Beides ist hier nicht gestützt.

## T. Was sollte nicht weiterverfolgt werden?

Die Fünf-Sekunden-Orderbook-Sprünge aus P2C. Die Behauptung, hoher Verkaufsdruck bei kleiner sofortiger Bewegung sei bereits eine Umkehr. Die jetzige Wiederauffüllungs-Flagge als Zustand, weil sie in jedem Fünf-Minuten-Fenster anspringt. Eine nachträgliche Wahl der Minutenquote oder der Variante mit dem größten Abstand. Eine Kombination zu einem gewichteten Score.

## U. Einschränkungen

Zwei schon bekannte Tage. Überlappende Minutenfenster sind keine unabhängigen Versuche. Das nicht überlappende Raster hat für die Zustände meist unter 20 Fälle. Die kausalen Perzentile brauchen 60 frühere Minutenentscheidungen desselben Tages. Empfangszeiten fehlen. Level 2 ist aggregiert. OPI wird als reine Funktion `compute_opi_metrics` aufgerufen. Der Live-Loader, der ClickHouse und Kerzen lesen würde, wird nicht aufgerufen. Die First-Passage-Quoten sind Zielberührungen des Mid-Price, keine Fills.

## V. Nächste Phase

Keine Multi-Day-Validierung in diesem Auftrag und kein weiterer Download. Ein späterer Auftrag könnte die nächsten 30 vollständigen UTC-Tage nach dem 28.11.2026 in Kalenderreihenfolge nehmen, ohne Auswahl nach Ertrag: die ersten 10 zur Entwicklung, die nächsten 10 zur Kalibrierung, die letzten 10 unberührt zur Prüfung. An jeder Grenze ein Embargo von 15 Minuten plus der 30-Sekunden-Verzögerung, damit kein Label über den Schnitt reicht. Grobe Größe: etwa 1,5 GB Orderbucharchive, etwa 1,2 GB Ein-Sekunden-Features, Arbeitsspeicher ungefähr 250 MB pro Tag bei einem Replay. Vor dem Öffnen des Prüfabschnitts müsste eine neue Hypothese festgeschrieben werden. Die jetzigen sechs Varianten A sind dafür keine ausreichende Vorlage, weil sie sich paarweise gleichen und Variante B leer ist. Erfolgskriterium bliebe: nicht überlappende 15-Minuten-Fenster, ±0,50 %, Delay 5 Sekunden, mindestens 30 Fälle, mindestens 10 Prozentpunkte über der Baseline derselben Preisrichtung, `NEITHER_REACHED` im Nenner. Sonst verwerfen.

## Hypothesen

| Hypothese | Status aus Variante A |
|---|---|
| H1 Bullische Absorption | `INSUFFICIENT_DATA` |
| H2 Bärische Absorption | `INSUFFICIENT_DATA` |
| H3 Bullischer Erschöpfungskontext | `INSUFFICIENT_DATA` |
| H4 Bärischer Erschöpfungskontext | `INSUFFICIENT_DATA` |
| H5 Bullische Fortsetzung | `INSUFFICIENT_DATA` |
| H6 Bärische Fortsetzung | `INSUFFICIENT_DATA` |

Keiner dieser Status ist eine Aussage über profitables Handeln.

## Bestätigungen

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
