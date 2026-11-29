# Wissenschaftliche Quellen

Prüfung am 2026-11-28 über die arXiv-API (`export.arxiv.org`). Ein Abstract ist keine Begutachtung und kein Full Text. Wo der Abstract abbricht, werden keine weiteren Resultate ergänzt.

Status:

- `VERIFIED_ABSTRACT_ONLY` — Titel, Autoren, Datum und Abstract-Anfang von arXiv gelesen. Journalfassung und Full Text nicht gelesen.
- `VERIFIED_PREPRINT` — nur als Preprint auf arXiv vorhanden, Abstract gelesen.
- `SOURCE_MISMATCH` — der zitierte Titel stimmt nicht mit dem Datensatz unter dieser ID überein.
- `UNAVAILABLE` — die abgefragte ID lieferte keinen Eintrag.
- `UNVERIFIED` — in diesem Auftrag nicht geöffnet. Keine Ergebnisse daraus übernommen.

## Geprüft

### Cont, Kukanov, Stoikov — `VERIFIED_ABSTRACT_ONLY`

- Titel: The Price Impact of Order Book Events
- ID: https://arxiv.org/abs/1011.6402 , Version v3, published 2010-11-29
- Markt im Abstract: 50 US-Aktien, NYSE TAQ
- Aussage im Abstract: Über kurze Intervalle hängen Preisänderungen vor allem am Order Flow Imbalance am besten Bid und Ask. Der Zusammenhang ist linear, die Steigung ist umgekehrt proportional zur Markttiefe. Limit-Orders, Market-Orders und Stornos gehen ein.
- Prognose: Der Abstract beschreibt den Zusammenhang mit Preisänderungen, nicht eine Kostenrechnung und keine Strategie.
- Handelskosten, OOS, Trefferquote: im gelesenen Abstract-Teil nicht ausgewiesen.
- Relevanz: Motiviert DLR-05 und DLR-06. Der Markt ist nicht Bybit-Perps. Die Formel darf nicht unverändert als Krypto-Gesetz behandelt werden.

### Cont, Cucuringu, Zhang — `VERIFIED_ABSTRACT_ONLY`

- Titel: Cross-Impact of Order Flow Imbalance in Equity Markets
- ID: https://arxiv.org/abs/2112.13213 , v4, 2021-12-25
- Markt: Aktien, mehrere Assets
- Aussage: Ein aus mehreren Buchleveln gebautes OFI erklärt den gleichzeitigen Price Impact besser als nur das beste Level. Ist diese Information drin, liefern Cross-Impact-Modelle im Abstract keinen zusätzlichen Erklärungsgehalt für die gleichzeitige Bewegung.
- Relevanz: Multi-Level OFI ist ein Kandidat neben der einfachen Summe bis zum Zielpreis. Das ist Erklärung, kein Handelsnachweis.

### Donier, Bonart — `VERIFIED_ABSTRACT_ONLY`

- Titel: A Million Metaorder Analysis of Market Impact on the Bitcoin
- ID: https://arxiv.org/abs/1412.4503 , v3, 2014-12-15
- Markt: Bitcoin/USD-Börse der damaligen Daten, mehr als eine Million Metaorders. Nicht Bybit USDT-Perps.
- Aussage: Die Square-Root-Law des Market Impact gilt über vier Größenordnungen und entlang der Ausführung, nicht nur am Endpreis.
- Relevanz: Sichtbares Notional bis zu einem Prozentziel ist nicht dasselbe wie der nachhaltige Impact einer Metaorder. DLR-01 darf nicht als Impact-Funktion ausgegeben werden.

### Xu, Chen, Xiong, Zhang, Zhou, Stanley — `VERIFIED_ABSTRACT_ONLY`

- Titel: Limit-order book resiliency after effective market orders: Spread, depth and intensity
- ID: https://arxiv.org/abs/1602.00731 , v2, 2016-02-01
- Markt: chinesische Aktien
- Aussage: Nach Liquiditätsschocks werden Spread, Tiefe und Intensität gemessen. Der Abstract nennt das Verständnis der Erholung unvollständig und kündigt den Vergleich dieser Größen an. Konkrete Zahlen wurden hier nicht aus dem abgeschnittenen Abstract übernommen.
- Relevanz: DLR-03 und DLR-04. Nicht auf 15-Minuten-Krypto übertragen, solange wir es nicht selbst messen.

### Huang, Lehalle, Rosenbaum — `VERIFIED_ABSTRACT_ONLY`

- Titel: Simulating and analyzing order book data: The queue-reactive model
- ID: https://arxiv.org/abs/1312.0563 , v2, 2013-12-02
- Art: Modell. Intensitäten von Limit, Market und Cancel hängen vom Buchzustand ab, solange ein Referenzpreis konstant bleibt.
- Relevanz: DLR-04 und DLR-07 als Modellklasse. Keine Bybit-Parameter und keine Prognosequote.

### Gould, Bonart — `VERIFIED_ABSTRACT_ONLY`

- Titel: Queue Imbalance as a One-Tick-Ahead Price Predictor in a Limit Order Book
- ID: https://arxiv.org/abs/1512.03492 , v1, 2015-12-11
- Aussage: Bid/Ask-Queue-Imbalance hat im Abstract signifikante Vorhersagekraft für die Richtung der nächsten Mid-Bewegung, per logistischer Regression, auch als Wahrscheinlichkeit.
- Horizont: ein Tick, nicht 5–60 Minuten.
- Trefferquote und Markt: im gelesenen Abstract-Anfang nicht enthalten und deshalb hier nicht genannt.
- Relevanz: DLR-02 ist damit nicht automatisch ein 15-Minuten-Signal.

### Lokin, Yu — `VERIFIED_ABSTRACT_ONLY`

- Titel: Fill Probabilities in a Limit Order Book with State-Dependent Stochastic Order Flows
- ID: https://arxiv.org/abs/2403.02572 , v2, 2024-03-05
- Art: mathematisches Modell interagierender Queues, Fill-Wahrscheinlichkeiten jenseits des besten Levels.
- Relevanz: DLR-07 später. Keine empirische Bybit-Zahl aus diesem Abstract übernommen.

### Albers, Cucuringu, Howison, Shestopaloff 2021 — `VERIFIED_ABSTRACT_ONLY`

- Titel: Fragmentation, Price Formation, and Cross-Impact in Bitcoin Markets
- ID: https://arxiv.org/abs/2108.09750 , v1, 2021-08-22
- Markt: liquide Bitcoin-Märkte, Orderbuch und Trades, unter einer Sekunde.
- Der gelesene Abstract beschreibt den Aufbau der Features und bricht ab, bevor Ergebnisse stehen. Keine Trefferquote und keine Rendite aus diesem Text.

### arXiv 2502.18625 — `SOURCE_MISMATCH` und für das tatsächliche Paper `VERIFIED_ABSTRACT_ONLY`

- Zitierter Titel: To Make, or to Take, That Is the Question: Impact of LOB Mechanics on Natural Trading Strategies
- Tatsächlicher Titel unter https://arxiv.org/abs/2502.18625 , v2, 2025-02-25: The Market Maker's Dilemma: Navigating the Fill Probability vs. Post-Fill Returns Trade-Off
- Autoren: Jakob Albers, Mihai Cucuringu, Sam Howison, Alexander Y. Shestopaloff
- Markt im Abstract: Live-Experiment, Binance Bitcoin Perpetual
- Aussage: negative Korrelation zwischen Maker-Fill-Wahrscheinlichkeit und Return nach dem Fill. Tragfähige Maker-Strategien sind im Abstract oft konträr.
- Das ist Adverse Selection von Maker-Orders, nicht der Nachweis, dass DLR-Widerstand profitabel ist. Gebühren stehen im gelesenen Abschnitt nicht.

### Kitron, Wengrowicz — `VERIFIED_PREPRINT`

- Titel: Short-horizon mean reversion in cryptocurrency markets: a matched cross-market measurement
- ID: https://arxiv.org/abs/2608.21888 , v1, 2026-08-22
- Abstract-Angaben, nicht unabhängig nachgerechnet: bei 15 Minuten zeigen 90 % von 183 Binance-Paaren signifikante Richtungs-Umkehr, gegen 2,7 % von 187 US-Aktien und ETFs, in jedem genannten Coin-Jahr seit 2021. Die Autokorrelation der Returns auf den großen Coins liegt nahe null; das Vorzeichen der letzten Kerze trägt den Effekt. Protokoll wird als strikt out-of-sample bezeichnet.
- Nicht geprüft: Full Text, Definition von „signifikant“, Kosten, Bybit, DOGE im Einzelnen.
- Relevanz: Eine 15-Minuten-Fortsetzungsannahme ist auf Binance-Spot/Paaren dieser Studie eher die Gegenhypothese. Das ersetzt keine eigene Messung.

### 2607.09230 — `UNAVAILABLE`

Die arXiv-API lieferte am 2026-11-28 für `2607.09230` keinen Entry. Der Titel „When Does Order Flow Matter? State-Dependent L2 Liquidity-State Transitions in Crypto Futures“ wird nicht als Befund geführt.

## Nicht geöffnet — `UNVERIFIED`

Aus diesen Titeln wird nichts als Ergebnis übernommen.

| Zitat | URL | Grund des Status |
|---|---|---|
| Silantyev 2019, Order Flow Analysis of Cryptocurrency Markets | https://doi.org/10.1007/s42521-019-00007-w | Volltext und Abstract in diesem Lauf nicht gelesen |
| Donier, Bouchaud 2015, Why Do Markets Crash? | https://doi.org/10.1371/journal.pone.0139356 | nicht geöffnet |
| Testing Stylized Facts of Bitcoin Limit Order Books | https://www.mdpi.com/1911-8074/12/1/25 | nicht geöffnet |
| Order Book Liquidity on Crypto Exchanges | https://doi.org/10.3390/jrfm18030124 | nicht geöffnet |
| Corradi, Zaccaria, Pietronero 2015 | https://doi.org/10.1103/PhysRevE.92.062802 | nicht geöffnet |
| Cont, Stoikov, Talreja 2010 | https://doi.org/10.1287/opre.1090.0780 | nicht geöffnet |
| The Determinants of Limit Order Cancellations | https://doi.org/10.1111/fire.12363 | nicht geöffnet |
| What Shapes Order Outcomes? | https://doi.org/10.1016/j.najef.2026.102737 | nicht geöffnet |
| The Good, the Bad, and Latency | https://doi.org/10.1080/14697688.2025.2515933 | nicht geöffnet |
| Do Order-Book States Predict Passive-Buy Toxicity? | https://ssrn.com/abstract=6693260 | nicht geöffnet |
| Order Flow and Cryptocurrency Returns | https://doi.org/10.1016/j.finmar.2026.101047 | nicht geöffnet |
| Coverage-Constrained Selective Prediction | https://www.mdpi.com/1999-4893/19/8/704 | nicht geöffnet |
| Glassnode Book Churn | https://research.glassnode.com/book-churn/ | Industrie-Seite, nicht geöffnet, kein Peer-Review-Nachweis |

Bybit-Dokumentation, als Schnittstellenbeschreibung gelesen über die Suchtreffer, nicht als wissenschaftliche Studie:

- https://bybit-exchange.github.io/docs/v5/market/orderbook — REST-Tiefe bis 1000 für Linear, Felder `ts`, `u`, `seq`, `cts`
- https://bybit-exchange.github.io/docs/v5/websocket/public/orderbook — Level 1/50/200/1000 mit unterschiedlichen Push-Intervallen

Diese Seiten beschreiben das Live-API. Sie sind nicht das historische Archiv.

## Stand nach DLR-P2

Am 2026-11-28 wurden die Websocket-Seiten für Orderbook und Public Trade vollständig gelesen, nicht nur über Suchtreffer. Daraus stammen die im P2-Bericht verwendeten Regeln für Snapshot, Delta, Menge null, `u`, `seq`, `ts`, `cts` und Trade-Feld `T`. Keine der oben genannten Arbeiten wurde dadurch auf `VERIFIED_FULL_TEXT` gehoben. Titelkorrektur und `SOURCE_MISMATCH` zu arXiv 2502.18625 bleiben. `2607.09230` bleibt `UNAVAILABLE`. Die `UNVERIFIED`-Liste bleibt ungelesen. Aus diesen Quellen wird weiterhin kein Treffer, keine Rendite und kein Handelsergebnis übernommen. Der P2-Pilot misst einen Bybit-Tag. Er validiert DLR nicht.
