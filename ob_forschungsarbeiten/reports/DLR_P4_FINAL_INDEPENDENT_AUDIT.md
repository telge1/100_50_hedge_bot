# DLR-P4 – Unabhängiges Abschluss-Audit

Audit-Status: `DLR_P4_FINAL_AUDIT_PASS_WITH_LIMITATIONS`
Kausalitäts-Gate: `FINAL_CAUSALITY_AUDIT_PASS`
Bewegungsprognose: `MARKET_ACTIVITY_FORECAST_PRELIMINARY_SUPPORT`
Orderbook: `ORDERBOOK_INCREMENTAL_VALUE_NOT_OBSERVED`
Forschungsentscheidung: `CONTINUE_WITHOUT_ORDERBOOK`

## 1. Executive Summary

Die Pipeline hat alle 30 zusätzlichen Tage verarbeitet. Der Worker ist beendet. Die eingefrorene Validierungskonfiguration ist unverändert. Eine unabhängige Neuberechnung der Validierungskennzahlen aus `validation_predictions_primary_grid.csv` stimmt mit den gespeicherten Werten überein.

Die zentrale historische Validierung zeigt: Bewegungen von mindestens ±0,25 % innerhalb von 15 Minuten treten in der gemeinsamen Validierungsstichprobe in etwa 70,7 % der Fälle auf. Einfache Feature-Modelle M1 bis M3 verbessern die Brier-Metrik deutlich gegenüber der unbedingten Baseline M0. Das Orderbook-Modell M4 verschlechtert die Prognose gegenüber M3. Der festgelegte 2-%-Grenzwert für einen Orderbook-Zusatznutzen wird nicht erreicht.

Die Aktivitätsgruppen LOW, NORMAL und HIGH trennen beobachtete Bewegungshäufigkeiten sichtbar, besonders bei M4-Scores. Das ist diagnostisch nützlich, aber keine Handelsregel und keine Richtungsgarantie.

## 2. Technischer Abschluss und Datenqualität

- Worker läuft noch: `False`
- Pipeline-Status: `COMPLETE`
- Phase: `COMPLETE`
- `current_step=REPLAY_RUNNING` ist ein veraltetes Feld; alle 30 Tages-Checkpoints sind `DAY_COMPLETE`.
- Gesamtdownload: 1817705966 Bytes
- Peak-RAM: 342429696 Bytes
- Gültige Sekunden gesamt: 2591963
- Orderbook-Deltas gesamt: 22637461
- Public Trades gesamt: 7198439
- Orderbook-Tiefe: OB200, originale Bybit-Archive

## 3. Kausalitäts- und Freeze-Audit

Ergebnis: `FINAL_CAUSALITY_AUDIT_PASS`. Kalibrierung nur auf 2026-10-27 bis 2026-11-05. Validierung erst nach Freeze. SHA256 der Frozen Config unverändert.

## 4. Tatsächliche Marktbewegungen (Validierung, primäres 15-Minuten-Raster)

| Bewegung | Gesamt erreicht | Rate | gültige Fenster |
|---|---:|---:|---:|
| ±0.10% | 1714 | 97.4% | 1759 |
| ±0.20% | 1438 | 81.8% | 1759 |
| ±0.25% | 1243 | 70.7% | 1759 |
| ±0.50% | 485 | 27.6% | 1759 |
| ±0.75% | 222 | 12.6% | 1759 |
| ±1.00% | 126 | 7.2% | 1759 |

## 5. Modellvergleich M0–M4 (unabhängig nachgerechnet)

| Modell | n | Brier | Log Loss | ROC-AUC | PR-AUC |
|---|---:|---:|---:|---:|---:|
| M0 | 1759 | 0.2457 | 0.6845 | 0.5 | 0.7066515065378056 |
| M1 | 1759 | 0.1651 | 0.4938 | 0.7857786550418779 | 0.8989417894791004 |
| M2 | 1759 | 0.1674 | 0.4989 | 0.7812650065171161 | 0.8972237348507075 |
| M3 | 1759 | 0.1675 | 0.4992 | 0.7802640523364952 | 0.8970601577978623 |
| M4 | 1759 | 0.1849 | 0.5397 | 0.77786924607258 | 0.8965784505481479 |

## 6. Zusätzlicher Informationswert

| Vergleich | absolut | relativ | 95%-Intervall |
|---|---:|---:|---|
| M0 vs M1 | 0.0806 | 32.80% | [0.0627, 0.0988] |
| M1 vs M2 | -0.0023 | -1.41% | [-0.0044, -0.0004] |
| M2 vs M3 | -0.0000 | -0.03% | [-0.0012, 0.0010] |
| M3 vs M4 | -0.0174 | -10.41% | [-0.0331, -0.0060] |

## 7. Aktivitätsgruppen M4

| Gruppe | n | ±0,25 % | ±0,50 % | ±0,75 % | ±1,00 % |
|---|---:|---:|---:|---:|---:|
| LOW_ACTIVITY | 426 | 43.0% (183/426) | 7.3% | 1.6% | 0.9% |
| NORMAL_ACTIVITY | 507 | 64.5% (327/507) | 17.2% | 5.1% | 2.4% |
| HIGH_ACTIVITY | 826 | 88.7% (733/826) | 44.4% | 22.9% | 13.3% |

## 8. Orderbook-Urteil

M4 versus M3: relative Brier-Verbesserung liegt bei etwa -10,4 %. Das bedeutet eine Verschlechterung, nicht eine Verbesserung. Bootstrap-Intervall schließt Null nicht ein, aber der Effekt ist negativ. Nur 4 von 20 Validierungstagen zeigen eine positive M4-Tag-Brier-Differenz.

Status: `ORDERBOOK_INCREMENTAL_VALUE_NOT_OBSERVED`.

## 9. Negative Ergebnisse und Einschränkungen

- M4 ist schlechter als M3 in Brier und Log Loss.
- Der Gewinn gegenüber M0 überlebt nicht robust das Entfernen des besten einzelnen Tages (`gain_survives_best_day=false` im Originalsummary).
- Die Richtungs-Nebenstudie ist nur auf erreichte Ziele conditioniert.
- 20 Tage sind ein begrenzter retrospektiver Holdout.
- Hohe Bewegungswahrscheinlichkeit ist nicht gleich Richtung oder Pool-Erreichbarkeit.

## 10. Exportpfade

- Audit-Bericht: `/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten/reports/DLR_P4_FINAL_INDEPENDENT_AUDIT.md`
- Audit-Ergebnisse: `/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten/results/dlr_p4_final_audit`
- Audit-Export: `/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten/audits/DLR_P4_FINAL_AUDIT_EXPORT.zip`
- Ursprünglicher P4-Export (unverändert): `/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten/audits/DLR_P4_RESEARCH_EXPORT.zip`

```text
NO_PRODUCTION_CHANGES
NO_LIVE_ORDERS
NO_EXISTING_STRATEGY_CHANGES
NO_EXISTING_INDICATOR_CHANGES
NO_DASHBOARD_CHANGES
NO_DATABASE_WRITES
NO_NEW_HISTORICAL_DOWNLOADS
NO_MODEL_RETRAINING
NO_VALIDATION_PARAMETER_OPTIMIZATION
NO_ORIGINAL_P4_RESULT_MODIFICATIONS
NO_FROZEN_CONFIG_MODIFICATIONS
NO_EXISTING_WORKER_INTERRUPTION
NO_GIT_COMMIT
NO_GIT_PUSH
```
