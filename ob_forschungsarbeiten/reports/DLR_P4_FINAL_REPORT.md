# DLR-P4 Abschluss

Technischer Status: `DLR_P4_VALIDATION_COMPLETE_WITH_LIMITATIONS`

Bewegungsprognose: `MARKET_ACTIVITY_FORECAST_PRELIMINARY_SUPPORT`

Orderbook-Zusatznutzen: `ORDERBOOK_INCREMENTAL_VALUE_NOT_OBSERVED`

Die zehn Kalibrierungstage und die zwanzig Validierungstage sind ein retrospektiver Holdout. Die Validierung liegt zeitlich nach der Kalibrierung und vor den bereits untersuchten Tagen 26.11. und 27.11. Das ist keine prospektive Live-Prüfung.

## A bis Z

A. Verfügbare zusätzliche Tage laut HEAD: 30 von 30.
B. Heruntergeladene Bytes: 1817705966.
C. Verstrichene Sekunden der Pipeline: 1489.
D. Datenqualität: Qualitätsgrenze eingehalten. 2026-10-27: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 0 | 2026-10-28: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 1 | 2026-10-29: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 0 | 2026-10-30: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 0 | 2026-10-31: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 18 | 2026-11-01: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 13 | 2026-11-02: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 2 | 2026-11-03: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 3 | 2026-11-04: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 0 | 2026-11-05: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 1 | 2026-11-06: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 3 | 2026-11-07: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 35 | 2026-11-08: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 28 | 2026-11-09: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 1 | 2026-11-10: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 3 | 2026-11-11: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 0 | 2026-11-12: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 0 | 2026-11-13: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 0 | 2026-11-14: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 0 | 2026-11-15: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 0 | 2026-11-16: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 1 | 2026-11-17: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 2 | 2026-11-18: gültig 86398, fehlend 2, u_jump 0, Trade-Lücken 2 | 2026-11-19: gültig 86398, fehlend 2, u_jump 0, Trade-Lücken 0 | 2026-11-20: gültig 86398, fehlend 2, u_jump 0, Trade-Lücken 0 | 2026-11-21: gültig 86398, fehlend 2, u_jump 0, Trade-Lücken 3 | 2026-11-22: gültig 86398, fehlend 2, u_jump 0, Trade-Lücken 4 | 2026-11-23: gültig 86398, fehlend 2, u_jump 0, Trade-Lücken 0 | 2026-11-24: gültig 86398, fehlend 2, u_jump 0, Trade-Lücken 2 | 2026-11-25: gültig 86399, fehlend 1, u_jump 0, Trade-Lücken 1
E. Beobachtete 15-Minuten-Rate für ±0,25 % in der Validierung: 0,707.
F. Brier M0 0,246, Brier M3 0,167. Ein niedrigerer Wert ist besser. Das Unsicherheitsintervall für M0 minus M3 schließt null ein: False.
G. M1 Brier 0,165, ROC-AUC 0,786.
H. M2 Brier 0,167 gegenüber M1 0,165.
I. M3 Brier 0,167 gegenüber M2 0,167.
J. Verfügbar ist `canonical_opi_15m` über `compute_opi_metrics` auf dem 15-Minuten-Fenster. `canonical_opi_5m` ist `NOT_AVAILABLE`, weil der kanonische Loader nur 15, 30 und 60 Minuten baut. Ein ATR wurde nicht gefunden und nicht neu geschrieben.
K. M4 Brier 0,185 auf derselben Stichprobe wie M3.
L. Absoluter Brier-Unterschied M3 minus M4: -0,0174. Relativ: -0,1041.
M. Validierungstage mit positivem M4-Unterschied: 4 von 20.
N. 95-%-Day-Cluster-Intervall der Brier-Differenz M3 minus M4: -0,0331 bis -0,0060. Enthält null: False. Iterationen: 10000.
O. Gruppenunterschied HIGH minus LOW für ±0,25 %, M4: 0,458.
P. HIGH, M4: ±0,25 % 0,887, ±0,50 % 0,444, ±0,75 % 0,229, ±1,00 % 0,133. n=826.
Q. LOW, M4: ±0,25 % 0,430, ±0,50 % 0,073, ±0,75 % 0,016, ±1,00 % 0,009. n=426.
R. Unter HIGH, M4, Anteil zuerst oben 0,454, zuerst unten 0,433. Die beiden Richtungen bleiben getrennt ausgewiesen.
S. Validierungsfenster mit hoher M4-Wahrscheinlichkeit und ohne ±0,25 %-Bewegung: 93. Fenster mit niedriger Wahrscheinlichkeit und mit Bewegung: 183.
T. Sekundäre Richtung: FIT. Brier 0.2516. NEITHER-Anteil aller Validierungszeilen 0.2933. Bedingte Richtung ist keine unbedingte Trefferquote.
U. Der Orderbook-Zusatz ist mit `ORDERBOOK_INCREMENTAL_VALUE_NOT_OBSERVED` bewertet. Die 2-%-Grenze war vorher festgelegt und ist kein Profitnachweis.
V. Die einfacheren Quellen tragen die Bewegungsschätzung. Das Orderbook hat keinen belegten Zusatz geliefert.
W. Für eine spätere Poolfrage ist nur die beobachtete Häufigkeit von 0,25 %, 0,50 %, 0,75 % und 1,00 % innerhalb der eingefrorenen Aktivitätsgruppen verwendbar. Eine hohe Bewegungswahrscheinlichkeit ist keine Richtung und keine Take-Profit-Regel.
X. Zwanzig Validierungstage, gebündelt im Day-Cluster-Bootstrap. Auch nicht überlappende 15-Minuten-Fenster sind nicht unabhängig. Die beiden Entwicklungstage sind nicht Teil dieser Prüfung.
Y. Nicht zulässig: ein Handelsvorteil, eine Entry-Regel, eine Poolzuordnung, eine Behauptung über Live-Latenz und eine Aussage, die nur auf den zwei alten Entwicklungstagen beruht.
Z. Die Orderbook-Zusatzsuche wird eingestellt. Eine spätere Prüfung darf nur die einfacheren Quellen verwenden und braucht einen neuen Auftrag.

```text
NO_PRODUCTION_CHANGES
NO_LIVE_ORDERS
NO_EXISTING_STRATEGY_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DASHBOARD_CHANGES
NO_DATABASE_WRITES
NO_VALIDATION_DATA_IN_CALIBRATION
NO_VALIDATION_PARAMETER_OPTIMIZATION
NO_FUTURE_INFORMATION_IN_FEATURES
NO_PROFIT_OPTIMIZATION
NO_EXISTING_WORKER_INTERRUPTION
NO_DUPLICATE_DLR_REPLAY_WORKERS
NO_GIT_COMMIT
NO_GIT_PUSH
```
