# Mathematische Grundlagen

Konzept, keine Implementierung. Keine Schwellen für Long oder Short.

## DLR-01 Statischer Widerstand

Referenzpreis P. Zwei Kandidaten, die nicht vermischt werden dürfen:

- Mid = (bestes Bid + bestes Ask) / 2
- Last Trade, zeitlich nicht nach dem Buch-Timestamp

Für einen Abstand d in {0,001; 0,0025; 0,005; 0,0075; 0,01; 0,02}:

```text
Upper = P * (1 + d)
Lower = P * (1 - d)
```

Sichtbares Ask-Notional in Quote-Währung, nur Level mit Preis bis zum Ziel:

```text
R_up(d) = Summe (ask_price_i * ask_qty_i)
```

Analog `R_down(d)` für Bids, die nicht unter dem unteren Ziel liegen.

Konventionen, die vor dem ersten Rechenlauf festzuschreiben sind:

- Ziellevel einschließen, wenn der Levelpreis das Ziel erreicht. „Erreicht“ heißt: es gibt sichtbare Menge auf oder vor dem Ziel. Das ist nicht dasselbe wie „das Ziellevel ist leergeräumt“.
- Menge ist Basisgröße, Notional ist Preis mal Menge in USDT. Für lineare USDT-Perps ist der Kontraktmultiplikator 1, solange die Bybit-Spezifikation das für das Symbol so sagt. Das ist pro Symbol zu prüfen, nicht zu raten.
- Tick-Rundung: Ziele auf das Tick-Gitter des Symbols legen und die Richtung dokumentieren. Ein Ziel zwischen zwei Ticks darf nicht still auf beide Arten gezählt werden.
- Last Execution Price einer hypothetischen Market-Order und VWAP der sichtbaren Level sind zwei Ausgaben. DLR-01 berichtet zuerst das sichtbare Notional, nicht einen prognostizierten VWAP.
- Das Buch wird als eingefroren angenommen. Neue Limits, Stornos und Trades während der gedachten Ausführung fehlen. DLR-01 ist deshalb keine Prognose des nötigen Volumens.

Stichprobe, nur dieser eine Zeitpunkt, DOGEUSDT, Snapshot 2026-11-27 00:00:00.305 UTC, Mid 0,056435, 200 Level je Seite: die Spanne war etwa ±3,54 %. Bis +1 % lagen 56 Ask-Level und etwa 5,38 Millionen USDT, bis −1 % 56 Bid-Level und etwa 5,86 Millionen USDT. Bis ±2 % jeweils 113 Level. Das gilt für diesen Snapshot, nicht als Tagesgesetz.

## DLR-02 Asymmetrie

```text
Liquidity_Ratio = R_down / R_up
Liquidity_Imbalance = (R_down - R_up) / (R_down + R_up)
```

Positiv: mehr sichtbares Bid- als Ask-Notional im jeweiligen Abstand. Negativ: mehr Ask.

Wenn eine Seite kein Level im Abstand hat, ist das `OUTSIDE_BOOK_RANGE` oder `PARTIAL_COVERAGE`, nicht die Zahl 0. Division durch null und 0/0 werden nicht zu einem Signal. Beide Fälle bleiben fehlend. Keine festen Long-/Short-Schwellen.

## DLR-03 Dynamik

Fenster: 1 s, 5 s, 10 s, 30 s, 1 min, 5 min, 15 min.

```text
Liquidity_End = Liquidity_Start + Added - Cancelled - Executed
```

Auf aggregiertem Level 2 ist die Zerlegung oft nicht eindeutig: eine Mengenabnahme kann Ausführung, Storno oder beides sein, und gleichzeitig kann neue Menge dazukommen. Direkt messbar ist die Nettoänderung der sichtbaren Menge auf einem Preis. Executed lässt sich nur dann zuordnen, wenn ein Trade dieselbe Zeit und denselben Preis trifft, und auch dann bleibt eine gleichzeitige Neueinstellung unsichtbar. Keine exakte Drei-Wege-Rekonstruktion behaupten, wenn die Daten sie nicht tragen.

Zwei Messfenster sind nötig:

- A. Preisband, das mit dem Mid mitwandert. Eine Änderung kann nur daher kommen, dass der Mid wandert und andere Level ins Fenster rutschen.
- B. Festes absolutes Preisband. Eine Änderung ist dort eine echte Mengenänderung.

Ohne B ist A kein Liquiditätsverbrauch.

## DLR-04 Beständigkeit

Auf Level-2-Aggregaten gibt es keine Lebensdauer einer einzelnen Order. Messbar sind nur: wie lange ein Preislevel Menge größer null zeigt, wie stark sich diese Menge ändert, wie oft sie sich ändert, ob sie bei Annäherung des Mid verschwindet, und ob Menge nach einem Rückgang wieder erscheint.

Namen für spätere Variablen, noch ohne feste Formel: `Level_Persistence`, `Depth_Stability`, `Book_Churn`, `Depth_Volatility`, `Replenishment_Rate`, `Liquidity_Depletion_Rate`, `Liquidity_Survival`.

```text
Effective_Resistance = Summe (price_i * quantity_i * persistence_weight_i)
```

ist eine Hypothese. Die Gewichte sind nicht festgelegt und nicht aus den gelesenen Abstracts abgeleitet. Neue Liquidität wird getrennt gezählt, nicht in dasselbe Gewicht gesteckt.

## DLR-05 Relativer Druck

```text
Relative_Buy_Pressure = Aggressive_Buy_Notional / Ask_Resistance
Relative_Sell_Pressure = Aggressive_Sell_Notional / Bid_Resistance
```

Aggressive Seite ist der Taker: bei uns `side = Buy` oder `Sell` in `public_trades_canonical`. Fenster: 5 s, 15 s, 30 s, 1 min, 5 min, 15 min.

Drei Nenner, alle kausal, keiner mit Daten von nach dem Fensterende:

- Widerstand am Fensteranfang
- Durchschnitt nur aus den Buchzuständen innerhalb des Fensters
- Widerstand am Fensterende

Werte über 1 sind zulässig. Sie bedeuten nicht, dass das Buch zu 100 % verbraucht wurde. Nachfüllung erzeugt genau dieses Bild. Der Quotient ist keine Verbrauchsquote.

## DLR-06 Preiswirkung

Das kanonische OPI liegt in `backtester/short/dashboard/research_charts/orderflow_price_impact_v1.py`, Funktion `compute_opi_metrics`.

```text
opi_total = price_change_pct / (total_usdt / 1_000_000)
opi_delta = price_change_pct / (abs(delta_usdt) / 1_000_000)
```

`price_change_pct` kommt aus Kerzen, `total_usdt` und `delta_usdt` aus Public Trades. Unter 10 000 USDT Gesamtvolumen oder unter 1 000 USDT absolutem Delta bleibt der jeweilige Wert leer (`low_volume`, `low_delta`). Fenster der Funktion: 15, 30 oder 60 Minuten. Das Orderbook geht nicht in diese Formel ein.

Wiederverwendung später nur durch Aufruf dieser Funktion. Keine zweite OPI-Formel in DLR.

Offene Fragen, noch ohne Messung: ob Kaufdruck den Preis weiter hebt, ob Verkaufsdruck absorbiert wird, ob die Preiswirkung bei gleichem Druck sinkt, ob sie bei sinkender Liquidität steigt, und wie temporärer von nachhaltigem Impact zu trennen ist. Die Square-Root-Literatur sagt, dass sichtbares Notional und nachhaltiger Impact nicht dasselbe sind.

## DLR-07 First Passage

Grenzen ±0,25 %, ±0,50 %, ±1,00 %. Horizonte 5, 15, 30, 60 Minuten.

Ausgaben: `UPPER_FIRST`, `LOWER_FIRST`, `NEITHER_REACHED`, `AMBIGUOUS`, `DATA_INCOMPLETE`.

`AMBIGUOUS`, wenn die Reihenfolge der beiden Berührungen in der verfügbaren Auflösung nicht festliegt. Später dürfen ACTIVE PD1-Pools die Grenzen ersetzen, aber nur Pools, deren `known_at` vor der Entscheidung liegt. Keine Wahrscheinlichkeiten aus dem Liquidity Ratio ableiten, bevor eine eigene Auswertung das trägt.

## Festgelegt in DLR-P2

Diese Konvention gilt für den Piloten DOGEUSDT Linear, Tick 0,00001, Mengenschritt 1, Kontraktmultiplikator 1. Sie ist eine Messvorschrift, keine Prognoseformel.

- Referenzpreis ist der Mid. Last Trade wird nicht hineingemischt.
- Buchzeit ist `cts`. `ts` wird nur zum Vergleich gehalten. Trades nutzen `trade_ts`.
- Eine Feature-Sekunde `T` trägt das Buch nach allen Ereignissen mit `cts < T` und die Trades mit `T <= trade_ts < T+1s`.
- Ziel-Tick Ask, Definition A: größter Tick, der nicht über `Mid * (1+d)` liegt. Der ganze Level zählt.
- Ziel-Tick Bid, Definition A: kleinster Tick, der nicht unter `Mid * (1-d)` liegt.
- Definition B addiert auf dem ersten Level jenseits dieses Ziels nur die Mindestmenge 1. Definition C addiert dort die ganze Menge. A, B und C bleiben getrennte Spalten. Die Spalten `resistance_up_*` und `resistance_down_*` sind A.
- Liegt das äußerste Level vor dem Ziel-Tick, ist der Wert leer und der Status `OUTSIDE_BOOK_RANGE`. Nicht 0.
- `Liquidity_Ratio` bei A für ±1 % bleibt leer, wenn der Nenner 0 ist oder eine Seite keine volle Abdeckung hat.

## Begriffe aus der Recherche, kurz

| Begriff | Bedeutung für die Frage |
|---|---|
| Cumulative Market Depth | Summe der sichtbaren Menge bis zu einem Preis. Das ist DLR-01. |
| Virtual Market Impact | Preis, den eine hypothetische Market-Order im eingefrorenen Buch erzielen würde. Nicht der spätere Marktpreis. |
| OFI | Saldo aus Limit, Cancel und Execution, klassisch am Touch. |
| Multi-Level OFI | Dasselbe über mehrere Level. |
| TFI | Saldo der ausgeführten Taker-Seite, ohne das ruhende Buch. |
| Depth-Normalized Order Flow | Druck geteilt durch Tiefe. DLR-05. |
| Liquidity Asymmetry | Bid- gegen Ask-Notional. DLR-02. |
| Depletion / Replenishment | Menge verschwindet oder kommt wieder. Auf L2 oft nur netto sichtbar. |
| Persistence / Survival | Wie lange ein Level Menge hält. Auf L2 nicht die Lebensdauer einer Order. |
| Resiliency | Wie schnell Tiefe und Spread nach einem Schock zurückkehren. |
| Book Churn | Intensität der Umschreibung des Buches. |
| Market Impact / Decay | Preisänderung durch Handeln, und wie viel davon vergeht. |
| Order Flow Persistence | Ob Taker-Druck im Vorzeichen bleibt. |
| Queue Imbalance | Mengenverhältnis am besten Bid und Ask. |
| Queue-Reactive Model | Zustandabhängige Raten von Limit, Market, Cancel. |
| First Passage | Welche Grenze zuerst erreicht wird. DLR-07. |
| Latent Liquidity | Liquidität, die nicht im sichtbaren Buch steht. DLR sieht sie nicht, solange wir nur das publizierte Buch haben. |
