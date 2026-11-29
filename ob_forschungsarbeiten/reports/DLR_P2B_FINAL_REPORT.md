# DLR-P2B Abschlussbericht

Status: `DLR_P2B_FORENSICS_PASS_WITH_LIMITATIONS`

Symbol und Tag: DOGEUSDT Linear Perpetual, 2026-11-27 UTC. Kein weiterer Handelstag. Keine Strategie, keine Schwellen, keine Entry- oder Exit-Regel.

Die Zerlegung ist eine festgelegte additive Konvention, nicht die einzige denkbare Zuordnung von Effekten, die in derselben Sekunde auftreten.

```text
Total_Change       = R(B1, W1) - R(B0, W0)
Window_Shift_Effect = R(B0, W1) - R(B0, W0)
Book_Change_Effect  = R(B1, W1) - R(B0, W1)
Total_Change       = Window_Shift_Effect + Book_Change_Effect
```

`R(B, W)` ist das sichtbare Notional von Buch B innerhalb der Preisgrenzen W. Die Tick-Grenzen kommen aus `src/dlr_p2/resistance.py`, Funktion `_bounds`. Fehlt die Abdeckung einer benötigten Grenze, bleibt der Wert leer. Er wird nicht als null Liquidität gespeichert und nicht extrapoliert.

## Berechnungsverfahren

Kanonische Wiederverwendung, unverändert:

- Parser: `src/dlr_p2/parse.py`, `iter_archive`
- Buch: `src/dlr_p2/book.py`, `ResearchBook.apply_snapshot` und `apply_delta`
- Anwendung eines Events: `src/dlr_p2/replay.py`, `_apply`
- Tick-Grenzen: `src/dlr_p2/resistance.py`, `_bounds`

Der Sekundenstart sieht nur Events mit `cts` kleiner als dieser Start. Das ist dieselbe Uhr wie in DLR-P2. Trades der normalisierten Datei liegen im Intervall `[T, T+1s)` und ändern das Buch dieser Zeile nicht.

Heatmaps sind Schnappschüsse, keine Mittelwerte. Der volle Tag nimmt das Buch am Anfang jedes 30-Sekunden-Abschnitts. Die Detailfenster nehmen jede Sekunde. Ein Preis bleibt auf seiner absoluten Y-Koordinate. Tickgröße 0,00001. Grau liegt außerhalb des sichtbaren Buchs. Ein leeres Level innerhalb der Spanne von fernstem Bid bis fernstem Ask ist beobachtet und dunkel, nicht grau. Die lineare Farbskala sättigt am 99. Perzentil der positiven Level-Notionals, damit ein einzelnes großes Level die Skala nicht allein belegt. Die logarithmische Skala zeigt kleine und große Konzentrationen in derselben Datei. Beide Skalen sind in USDT beschriftet.

Distanzzonen sind nicht überlappend: 0–0,10 %, 0,10–0,25 %, 0,25–0,50 %, 0,50–0,75 %, 0,75–1 %, 1–1,50 %, 1,50–2 %. Die Summe der Zonen ist das kumulierte Notional bis 2 %, wenn die Abdeckung vollständig ist. Die Kontrollgleichung je Zone hält auf diesem Tag mit einer maximalen Abweichung von 3,6e-10 USDT.

Feste Bänder werden am Referenz-Mid eingefroren und 15 Minuten nicht verschoben. Getrennt gespeichert sind das Notional, das aktuell auf Bid oder Ask innerhalb des Bandes liegt, und der verbleibende Weg vom aktuellen Preis bis zur eingefrorenen Grenze. Liegt die Grenze bereits hinter dem Markt, ist der Status `PASSED`, nicht null.

Positive und negative Leveländerungen zählen nur Preise, die in beiden verglichenen Büchern und im neuen Fenster liegen. Ein neu sichtbares oder nicht mehr sichtbares Level ist davon getrennt und wird nicht als neue Order oder als Storno gelesen. Level-2-Mengen sind aggregiert. Mehrere Ausführungen, Stornos und neue Limits können in einem Update zusammenfallen. Die Differenz aus Mengenrückgang und Handelsvolumen wird nicht als Storno ausgegeben.

Die Entclusterung der größten Ereignisse ist vor der Renditeberechnung festgelegt: innerhalb jeder Kategorie die betragsgrößte Buchänderung behalten und jedes weitere Ereignis verwerfen, dessen Zeitpunkt weniger als 60 Sekunden entfernt liegt.

## A. Wurde die bisherige Orderbook-Rekonstruktion unverändert wiederverwendet?

Ja. Es gibt keine zweite Buch-Engine. Der Vergleich mit allen gültigen P2-Werten für ±1 % Ask und ±1 % Bid umfasst 172 798 Zahlenpaare. Die größte absolute Abweichung ist 0,00 USDT. Der erste Snapshot liefert für Ask +1 % weiterhin 5 375 060,50339 USDT. Im Tag liegen 804 905 Archivzeilen, davon 4 außerhalb des UTC-Tages, 804 900 Deltas mit `u+1`, 0 Sequenzlücken im Tag, 86 399 gültige Sekunden. Die erste Sekunde bleibt `MISSING_SNAPSHOT`.

## B. Wurden die sechs bekannten Audit-Ereignisse reproduziert?

Ja. Jeder P2A-Gesamtwert kommt auf 0,00000 USDT wieder heraus.

| Zeitpunkt | Seite | Mid alt → neu | Grenze alt → neu | Gesamt | Fenster | Buch | P2A-Fenster, andere Konvention |
|---|---|---|---|---:|---:|---:|---:|
| 14:33:53 | Bid | 0,058085 → 0,058075 | 0,05751 → 0,05750 | 2 215 683,31 | 1 522 170,76 | 693 512,55 | 1 522 170,76 |
| 14:33:53 | Ask | derselbe Mid | 0,05866 → 0,05865 | 629 199,98 | −387,86 | 629 587,84 | −387,86 |
| 14:38:35 | Bid | 0,057675 → 0,057695 | 0,05710 → 0,05712 | 2 022 074,06 | −28 285,79 | 2 050 359,86 | −28 285,79 |
| 14:38:35 | Ask | derselbe Mid | 0,05825 → 0,05827 | −1 414 341,02 | 23 151,97 | −1 437 492,99 | 23 151,97 |
| 14:43:01 | Bid | 0,057315 → 0,057285 | 0,05675 → 0,05672 | −1 177 771,42 | 2 528,59 | −1 180 300,01 | 2 528,59 |
| 14:43:01 | Ask | derselbe Mid | 0,05788 → 0,05785 | 1 819 744,48 | −2 665,53 | 1 822 410,00 | −1 227,22 |
| 21:15:35 | Bid | 0,057695 → 0,057695 | 0,05712 → 0,05712 | −853 266,22 | 0 | −853 266,22 | 0 |
| 21:15:35 | Ask | unverändert | 0,05827 → 0,05827 | −23 312,88 | 0 | −23 312,88 | 0 |
| 21:18:59 | Bid | 0,057735 → 0,057735 | 0,05716 → 0,05716 | −753 415,76 | 0 | −753 415,76 | 0 |
| 21:18:59 | Ask | unverändert | 0,05831 → 0,05831 | −16 991,50 | 0 | −16 991,50 | 0 |
| 21:27:25 | Bid | 0,057675 → 0,057675 | 0,05710 → 0,05710 | −772 389,87 | 0 | −772 389,87 | 0 |
| 21:27:25 | Ask | unverändert | 0,05825 → 0,05825 | 65 658,34 | 0 | 65 658,34 | 0 |

## C. Ist die additive Messfenster-Zerlegung mathematisch korrekt?

Ja, für diese Konvention. Auf jedem vollständigen 1-Sekunden-Schritt und in jeder Distanzzone gilt die Identität. Es gab 0 Identitätsbrüche. Um 14:43:01 weicht das Ask-Fenster von der P2A-Komponente ab (−2 665,53 gegen −1 227,22). Die Gesamtsumme ist dieselbe. P2A hatte die gleichzeitigen Effekte anders aufgeteilt. Die P2B-Formel hält das alte Buch fest und verschiebt nur die Grenzen. Das ist absichtlich und erklärt die Differenz.

Um 14:33:53 rückt die Bid-Grenze um genau einen Tick, von 0,05751 auf 0,05750. Der Fenstereffekt von 1 522 170,76 USDT ist damit das Notional, das auf dem alten Buch bereits auf 0,05750 lag und durch die neue Grenze ins Fenster kommt. Das ist keine in dieser Sekunde neu entstandene Liquidität von 1,52 Millionen.

## D. Wie groß ist über den gesamten Tag der Anteil des Messfenstereffekts?

Bezogen auf die Summe der Beträge von Fenster- und Buchänderung, ±1 %, 86 398 vollständige Sekunden:

- Bid: Fenstereffekt 2,969 % der Betragssumme. In 791 Sekunden ist der Betrag des Fensters größer als der Betrag der Buchänderung.
- Ask: 2,590 %. In 904 Sekunden ist das Fenster betragsmäßig größer.

Die vorzeichenbehafteten Tagessummen heben sich fast auf. Bid: Fenster −13,28 Mio. USDT, Buch +13,09 Mio. USDT. Ask: Fenster −21,72 Mio., Buch +21,67 Mio. Das mitlaufende Fenster und die tatsächliche Buchänderung arbeiten über den Tag gegeneinander. Die Betragssumme der 1-Sekunden-Buchänderungen liegt bei etwa 11,1 Mrd. USDT je Seite. Das ist die Intensität der sekündlichen Änderungen, keine Bestandsgröße. Dieselbe Liquidität kann viele Male zu- und abnehmen.

## E. Wie groß sind die tatsächlich beobachteten Nettoveränderungen auf festen Preisniveaus?

Nur Preise, die in beiden aufeinanderfolgenden Büchern und im neuen ±1-%-Fenster liegen:

- Bid, Summe der Zunahmen 15,808 Mrd. USDT, Summe der Abnahmen −15,907 Mrd. USDT.
- Ask, Zunahmen 15,179 Mrd. USDT, Abnahmen −15,266 Mrd. USDT.

Auch das sind aufsummierte 1-Sekunden-Nettoänderungen aggregierter Level, keine Brutto-Orderflüsse. Neu sichtbare und nicht mehr sichtbare Level sind darin nicht enthalten. Deshalb ist die Nettosumme dieser gegenseitig beobachteten Änderungen nicht gleich der Buchänderung des Fensters.

Die größten einzelnen Bid-Level an den drei Abendzeitpunkten verlieren jeweils etwa 0,62 bis 0,66 Mio. USDT auf einem Preis, rund 42 Basispunkte unter dem Mid. Details stehen in Abschnitt K.

## F. Welche Distanzzonen verändern sich besonders stark?

Der Bestand sitzt vor allem in 0,25–0,50 %. Median-Anteil am sichtbaren Notional bis 2 %: Bid 41,4 %, Ask 44,9 %. Median-Notional dort: Bid 2,97 Mio. USDT, Ask 3,01 Mio. USDT.

Dieselbe Zone hat auch die größte Betragssumme der 1-Sekunden-Buchänderungen: Bid 8,94 Mrd. USDT, Ask 8,89 Mrd. USDT. Die näheren Zonen 0–0,10 % und 0,10–0,25 % sind im Bestand kleiner, im Verhältnis zu ihrer Größe aber ebenfalls sehr bewegt. Die äußeren Zonen 1–2 % haben kleinere Buchänderungen und einen höheren Anteil des Fenstereffekts, weil dort die wandernde Außengrenze liegt.

## G. Wie stabil sind große sichtbare Liquiditätskonzentrationen?

Das Preislevel und die darauf liegende Menge sind zweierlei.

Die zehn größten Bid-Preise erreichen Maximalnotionals zwischen 1,03 und 2,35 Mio. USDT. Ihr Minimum auf demselben Preis liegt zwischen 5 und 60 USDT. Sie bleiben über viele Stunden im sichtbaren Buch, weil 200 Level an diesem Preis etwa ±3,4 % abdecken und der Tag nur wenig weiter läuft. Diese lange Sichtbarkeit ist kein Nachweis einer ruhenden Einzelorder.

Wenn der Mid einem solchen Preis am nächsten kommt, liegt dort nicht das Maximum. Auf 0,05750 ist das Maximum 2,35 Mio. USDT, das Notional bei der größten Annäherung 28 790 USDT. Auf 0,05789 Bid ist das Maximum 1,08 Mio. USDT und das Notional bei der Annäherung 18 236 USDT. Die große Menge und der Zeitpunkt der größten Preisnähe fallen nicht zusammen.

Eine Gruppierung benachbarter Preise oberhalb des 99. Perzentils der Level-Sekunden verbindet fast die gesamte Tagesspanne zu einer einzigen Kette je Seite. Sie trennt damit keine einzelne Wand. Das 95. Perzentil eines Level-Sekunden-Notionals liegt bei etwa 174 000 USDT auf dem Bid und 156 000 USDT auf dem Ask. Das 99. Perzentil liegt bei etwa 634 000 und 458 000 USDT.

## H. Was geschah im Orderbook vor dem großen Abverkauf?

Beobachtete Tatsachen:

- Das Tageshoch des Mid liegt um 14:07:09 bei 0,059065. Die Bid-Tiefe bis −1 % ist dort 6,377 Mio. USDT.
- Bis 14:15:00 fällt der Mid auf 0,058835. Die Bid-Tiefe fällt auf 5,257 Mio. USDT. Die Buchänderung in diesem Abschnitt ist −1,323 Mio. USDT, der Fenstereffekt +0,203 Mio. USDT. Verkaufsnotional 170 284 USDT, Kaufnotional 89 851 USDT.
- Innerhalb des Fensters 14:15–15:15 liegt der höchste Mid um 14:15:07 bei 0,058845. Die letzte Sekunde, die noch innerhalb von 0,1 % dieses Hochs liegt, ist 14:21:28, Mid 0,058795, Bid-Tiefe 5,135 Mio. USDT.
- Von 14:15:00 bis 14:30:00 fällt der Mid weiter auf 0,058565. Die Bid-Tiefe steigt in diesem Abschnitt auf 5,838 Mio. USDT. Buchänderung +0,334 Mio. USDT, Fenster +0,248 Mio. USDT. Verkäufe 566 076 USDT, Käufe 277 675 USDT.

Interpretation, nicht belegt als Ursache: Vor 14:15 nimmt die sichtbare Bid-Menge im −1-%-Fenster ab, während der Preis schon leicht fällt. Zwischen 14:15 und 14:30 fällt der Preis weiter, die sichtbare Bid-Menge nimmt aber zu. Es gibt damit keinen einheitlichen Abbau der Kaufliquidität unmittelbar vor jedem Abschnitt des Rückgangs.

## I. Was geschah während des Abverkaufs?

Das Tief im Fenster und zugleich das Tagestief ist 15:05:28, Mid 0,056265. Vom Hoch um 14:15:07 sind das −4,38 %.

Von 14:30:00 bis 15:05:28 bleibt die Bid-Tiefe bis −1 % fast unverändert: 5,838 Mio. zu 5,861 Mio. USDT. Darunter liegen eine Buchänderung von +2,743 Mio. USDT und ein Fenstereffekt von −2,720 Mio. USDT. Der fallende Preis schiebt das Messfenster nach unten und nimmt damit gemessenes Notional aus dem Fenster. Gleichzeitig wird im neuen Fenster aggregierte Bid-Liquidität sichtbar. Beides ist auf diesem Abschnitt ungefähr gleich groß und entgegengesetzt. Die stabile Kurve der ±1-%-Tiefe ist deshalb nicht ein unverändertes Buch.

Verkäufe in diesem Abschnitt: 9,883 Mio. USDT. Käufe: 5,810 Mio. USDT. Das sind normalisierte Public Trades.

Einzelne Abschnitte, jeweils 30 Sekunden:

- 14:33:53, wie in Abschnitt B. Ein großer Teil des Bid-Sprungs ist der eine Tick 0,05750, der ins Fenster rutscht. In derselben Sekunde liegen 1 025 USDT Käufe und 1 218 USDT Verkäufe.
- 14:34:00–14:34:30: Mid −0,36 %, Verkäufe 400 513 USDT, Bid-Fenster +1,885 Mio. USDT, Bid-Buch +0,501 Mio. USDT.
- 14:38:35: Mid +0,000020. Bid-Buch +2,050 Mio. USDT, Ask-Buch −1,437 Mio. USDT. Die Fensterterme sind klein. In der Sekunde 1 163 USDT Käufe und 21 USDT Verkäufe.
- 14:39:00–14:39:30: größtes Verkaufsnotional des Fensters, 2,153 Mio. USDT, Käufe 159 311 USDT. Mid nur −0,035 %. Bid-Buch −1,142 Mio. USDT. Die Bid-Tiefe am Anfang dieser 30 Sekunden ist 7,767 Mio. USDT.
- 14:43:01: Ask-Buch +1,822 Mio. USDT, Bid-Buch −1,180 Mio. USDT. Käufe in der Sekunde 5 639 USDT, Verkäufe 1 187 USDT.
- 15:05:05: Bid-Buch −703 603 USDT, Fenstereffekt nur +1 263 USDT, aufgezeichnetes Verkaufsnotional in der vorigen Sekunde 20 USDT. Der Mid steht bei 0,056605, die Bid-Tiefe bei 4,442 Mio. USDT.
- Am Tief selbst, 15:05:28 bis 15:05:30, ist die sekündliche Bid-Buchänderung positiv, bei kleinem aufgezeichnetem Verkaufsnotional.

## J. Was geschah vor der anschließenden Erholung?

Um 15:15:00 steht der Mid bei 0,057185, von 0,056265 aus also bereits höher. Bis dorthin ist die Bid-Buchänderung +3,709 Mio. USDT und der Fenstereffekt −3,593 Mio. USDT. Käufe 2,099 Mio. USDT, Verkäufe 1,284 Mio. USDT.

Die Hälfte des Rückgangs von 0,058845 auf 0,056265 ist ein Mid von 0,057555. Dieser Wert wird um 15:35:38 erreicht. In den 60 Sekunden davor fällt die Bid-Tiefe von 6,648 Mio. auf 6,016 Mio. USDT. Buchänderung −0,483 Mio. USDT, Fenster −0,149 Mio. USDT. Käufe 38 216 USDT, Verkäufe 8 890 USDT.

Das ist eine Beschreibung der sichtbaren Mengen um den Wiederanstieg. Es ist kein Long-Signal und keine belegte Ursache der Erholung.

## K. Was erklärt die auffälligen Liquiditätsveränderungen am Abend?

Die drei Ereignisse haben einen unveränderten Mid, ein Fenster von 0 und in der Ereignis-Sekunde sowie in den Nachbarsekunden keine aufgezeichneten Public Trades.

Jeweils ein Bid-Preis trägt den größten Teil:

- 21:15:35, Preis 0,05745, etwa 42,5 Basispunkte unter dem Mid. Beobachtete Abnahme 661 397 USDT. Das Level war in den 60 Sekunden davor durchgehend sichtbar, 60 Sekunden zuvor mit 623 123 USDT. Nach 60 Sekunden liegen dort wieder 629 221 USDT, nach 180 Sekunden 613 406 USDT.
- 21:18:59, Preis 0,05749, Abnahme 628 922 USDT, ebenfalls etwa 42 Basispunkte unter dem Mid. 60 Sekunden zuvor lagen dort nur 94 758 USDT. Nach 60 und nach 180 Sekunden wieder etwa 94 753 USDT. Die große Menge war kurzlebig.
- 21:27:25, Preis 0,05743, Abnahme 615 459 USDT. 60 Sekunden zuvor 108 477 USDT. Nach 60 Sekunden 15 280 USDT, nach 180 Sekunden 86 383 USDT. Diese Menge kommt innerhalb von drei Minuten nicht auf den vorherigen großen Stand zurück.

Die Ask-Seite bewegt sich in denselben Sekunden um −23 313, −16 991 und +65 658 USDT. Der Preis ändert sich in den folgenden 180 Sekunden um höchstens etwa 0,10 %. Ab 21:27:58 folgt in den normalisierten Trades eine Lücke von 76 585 ms. Diese Lücke ist keine bewiesene handelsfreie Marktphase.

Beobachtet ist ein einseitiger, handelsarmer Rückgang aggregierter Bid-Mengen auf einzelnen Preisen. Nicht belegt ist, wer die Menge geändert hat, ob es eine Stornierung, eine Ausführung außerhalb der vorhandenen Trades oder mehrere überlagerte Vorgänge waren, und ob jemand den Preis beeinflussen wollte. Spoofing wird nicht behauptet.

## L. Gibt es explorative Hinweise, dass Liquiditätsveränderungen zeitlich vor Preisbewegungen auftreten?

Die 20 größten 1-Sekunden-Buchänderungen je Kategorie wurden nach dem Betrag der Buchänderung ausgewählt, nicht nach der späteren Rendite. Entclustert bei 60 Sekunden bleiben 19 Bid-Abnahmen, 20 Ask-Abnahmen, 19 Bid-Zunahmen und 17 Ask-Zunahmen.

Die Mediane der Mid-Änderung liegen meist bei wenigen Hundertsteln bis etwa 0,2 Prozent. Die Quartilsbänder schließen die Null ein, am Horizont +900 Sekunden oft sehr weit. Beispiele für den Median, nicht für eine Regel:

- Nach den großen Bid-Abnahmen ist der Median bei +60 Sekunden −0,07 % und bei +300 Sekunden −0,17 %. Das untere Quartil bei +300 Sekunden ist −0,30 %, das obere −0,01 %.
- Nach den großen Ask-Zunahmen ist der Median von +5 bis +300 Sekunden negativ, bei +300 Sekunden −0,23 %. Auch hier kreuzt die Streuung die Null an mehreren Horizonten nicht immer, an +900 Sekunden aber schon.

Das ist eine retrospektive Beschreibung eines Tages. Viele der großen Ereignisse liegen im selben Abverkauf. Chart 7 ist mit `SINGLE_DAY_EXPLORATORY_ANALYSIS` und der jeweiligen Anzahl N beschriftet. Daraus folgt keine Prognosefähigkeit.

## M. Gibt es Gegenbeispiele?

Ja.

- 14:15–14:30: der Preis fällt, die Bid-Buchänderung ist positiv.
- 14:39: das größte Verkaufsnotional des Crash-Fensters, 2,15 Mio. USDT in 30 Sekunden, bewegt den Mid nur um −0,035 %, während die Bid-Tiefe am Anfang bei 7,77 Mio. USDT liegt und das Bid-Buch um 1,14 Mio. USDT abnimmt.
- 15:05:05: Bid-Buch −0,70 Mio. USDT bei etwa 20 USDT aufgezeichnetem Verkauf. Das Tagestief ein paar Sekunden später fällt mit positiven Bid-Buchänderungen zusammen, nicht mit diesem Abbau.
- Die Abendereignisse ändern große Bid-Mengen ohne aufgezeichnete Trades und ohne eine Preisbewegung von mehr als etwa 0,10 % in den folgenden drei Minuten.
- Die größten Preislevel sind bei der größten Annäherung des Preises nur noch mit einigen Zehntausend USDT sichtbar, nicht mit ihrem Millionen-Maximum.

## N. Welche Schlussfolgerungen lassen sich ausdrücklich noch nicht ziehen?

- Keine Ursache des Abverkaufs und keine Ursache der Erholung.
- Keine Aussage, dass eine Liquiditätsänderung eine Preisänderung auslöst oder umgekehrt.
- Keine Storno-Rechnung der Form Menge minus Handelsvolumen.
- Keine Lebensdauer einer einzelnen Order und keine Identität eines Marktteilnehmers.
- Kein Spoofing-Nachweis.
- Keine Handelsschwelle, kein Long- oder Short-Signal, kein gewichteter DLR-Score.
- Keine statistische Signifikanz und keine profitable Vorhersage aus einem Tag.
- Keine Übertragbarkeit auf andere Tage, andere Symbole oder eine geringere Buchtiefe. Die volle Abdeckung bis ±2 % gilt an diesem Preis, weil 200 Level etwa ±3,4 % überspannen.

## O. Welche Datenqualitätsprobleme bestehen weiterhin?

- Die Public Trades sind der normalisierte ClickHouse-Export. Es sind keine originalen Bybit-WebSocket-Nachrichten. Das Notional ist lokal Preis mal Menge.
- Vier Lücken über 60 Sekunden in diesen Trades, darunter 21:27:58 bis 21:29:15. Sie sind nicht als bewiesen handelsfreie Phasen zu lesen.
- Level-2-Deltas tragen absolute, aggregierte Mengen. Ein Update kann mehrere Vorgänge zusammenfassen.
- Die erste Sekunde des Tages hat Trades und noch kein Buch.
- Der Kontraktmultiplikator ist aus dem Fehlen eines solchen Feldes in den Instrumentdaten geschlossen, nicht aus einem Satz „1 Kontrakt = 1 DOGE“.
- P2A hat die vollständige Buchgleichheit stichprobenartig geprüft. Dieser Lauf hat jeden P2-±1-%-Wert des Tages reproduziert, nicht jede einzelne Levelmenge gegen ein zweites unabhängiges Vollbuch.
- Die Diagnose-Fenster 14:15–15:15, 14:30–14:45, 21:15–21:30 und 19:15–19:30 sind nachträglich gewählt.

## P. Welche Ressourcen wurden verbraucht?

Ein Prozess, `nice` 19. Laufzeit 179 Sekunden. Höchster RSS 324 328 kB, etwa 0,31 GiB. Ziel war 1 GiB, harte Grenze 1,5 GiB. Beide sind eingehalten. Forschungsartefakte unter `results/dlr_p2b` und `charts/dlr_p2b` zusammen 110 619 800 Bytes, unter der Grenze von 2 GiB. Keine unkomprimierte JSONL-Kopie. Kein zweiter Replay. Der historische BTC-Worker und die Collector wurden nicht gestoppt.

## Q. Welche nächste Forschungsphase wird empfohlen?

Dieselbe Rekonstruktion und dieselbe Zerlegung an einem zweiten, vorher festgelegten Tag. Erst dann lässt sich sehen, ob der kleine durchschnittliche Fensteranteil, der große Einzelfall durch einen Tick, und das Auseinanderfallen von Maximalmenge und Menge bei Preisnähe wieder auftreten. Keine Schwellenoptimierung und keine Strategie. Diese Phase beginnt hier nicht.

## Tests

27 Tests, darunter die bisherigen P2-Tests und die P2B-Fälle für reines Fenster, reines Buch, beide zugleich, die Identität, neue und verschwundene Level, fehlende Abdeckung, feste Grenzen, Zonensumme, Snapshot-Reset, die sechs Ereignisse und den unveränderten Snapshot-Wert. Ergebnis: OK. Ausgabe: `results/dlr_p2b/test_results.txt`.

## Bestätigung

```text
NO_PRODUCTION_CHANGES
NO_LIVE_ORDERS
NO_EXISTING_STRATEGY_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DASHBOARD_CHANGES
NO_DATABASE_WRITES
NO_NEW_HISTORICAL_DOWNLOADS
NO_GIT_COMMIT
NO_GIT_PUSH
```

DLR-P3 wurde nicht begonnen.
