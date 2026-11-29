# DLR-P5A Final Report — Candle vs Orderbook-Mid M1

**Abschluss:** `DLR_P5A_CANDLE_COMPARISON_COMPLETE_WITH_LIMITATIONS`  
**Pilot-Bewertung:** `CANDLE_MODEL_MATERIALLY_WORSE` (relative Brier +6,34 % vs M1-MID, über 5-%-Forschungstoleranz)  
**Komplexität:** `SIMPLE_VOLATILITY_BASELINE_SUFFICIENT` (M1-SIMPLE-RV15 Brier 0,1783 vs M1-CANDLE-CALIBRATED 0,1756 — marginal)

## Kernergebnisse (n=1759, gemeinsame P4-Validierungsstichprobe)

| Modell | Brier | Log Loss | ROC-AUC | PR-AUC |
|---|---:|---:|---:|---:|
| M0 | 0,2457 | 0,6845 | 0,50 | 0,707 |
| M0-ROLLING-24H | 0,1957 | 0,5874 | 0,63 | 0,796 |
| **M1-MID** | **0,1651** | **0,4938** | **0,786** | **0,899** |
| M1-CANDLE-DIRECT | — | — | — | — (`DIRECT_TRANSFER_NOT_COMPARABLE`) |
| M1-CANDLE-CALIBRATED | 0,1756 | 0,5208 | 0,773 | 0,890 |
| M1-SIMPLE-RV5 | 0,2036 | 0,5871 | 0,691 | 0,849 |
| M1-SIMPLE-RV15 | 0,1783 | 0,5294 | 0,768 | 0,886 |
| M1-SIMPLE-RANGE15 | 0,1864 | 0,5462 | 0,758 | 0,881 |

Bootstrap (10 000, tagesweise): Brier(M1-MID) − Brier(CANDLE-CAL) mean ≈ **+0,0104** (95 %-KI schließt 0 aus → Candle schlechter).

## Phase A — M1-Verifikation

- Reproduktion eingefrorener M1-Prognosen: **PASS** (max |Δ| ≈ 1,1×10⁻¹⁶, n=1759).
- **Audit A:** `gain_survives_best_day` bezieht sich auf **M3−M4**, nicht M1−M0.
- **Audit B:** Richtungsmodell kalibriert auf n=454 bedingte Fälle (frozen).
- **Audit C:** Leakage in P4 = synthetische Unit-Tests, kein Vollarchiv-Mutate-Lauf archiviert.
- **Audit D:** Features + Koeffizienten + gespeicherte Prognosen: **konsistent**.

M1-Features: `src/dlr_p4/features.py` (`_range_vol` auf 1s-Mid; Span in %; RV = Std der Sekunden-Log-Returns, ddof=1).

## Phase B — Kerzen (Read-Only CH)

- Quelle: `signal_generator.candles_1m` (Bybit, `is_closed=1`, FINAL).
- DOGEUSDT 2026-10-27 … 2026-11-25: **30×1440** geschlossene 1m-Bars, keine Interior-Lücken in Audit.
- Semantik: Feature nutzt nur Bars mit `open_time + 60 ≤ T` (T = P4-Entscheidungssekunde).

## Phase C — Feature-Vergleich

- Preisspanne & |Return|: Pearson **>0,99** (5m/15m).
- Realisierte Volatilität: **nicht** skalenidentisch (Median-|rel| ~670 % für 5m-RV); Candle-RV aus 1m-Closes, Mid-RV aus ~301 Sekundenpunkten.
- Daher: **M1-CANDLE-DIRECT** = `DIRECT_TRANSFER_NOT_COMPARABLE`.

## Phase D–E — Modell & Aktivität

- Candle-6-Feature-Modell neu auf 10 Kalibrierungstagen fit, dann eingefroren (`configs/dlr_p5a_frozen_config.json`).
- Aktivitäts-LOW/NORMAL/HIGH (×100-Skala wie P4): MID↔Candle **74,6 %** Zustandsübereinstimmung; direkte LOW↔HIGH-Wechsel: **8**.

## Phase F — Candle-only Outcomes (sekundär)

- `results/dlr_p5a/outcome_mid_vs_candle.csv`: Vergleich Mid-Labels vs OHLC-Touch (AMBIGUOUS bei Doppel-Touch innerhalb einer Kerze dokumentiert).

## Antworten auf Schlussfragen (Kurz)

| Frage | Ergebnis |
|---|---|
| G Candle-Modell vergleichbar? | **Nein** innerhalb 5 %-Toleranz; Brier ca. 6,3 % schlechter, CI robust. |
| J Reicht RV15? | Nahe am 6-Feature-Candle-Modell; zusätzlicher Mehrwert der sechs Merkmale **unklar**. |
| L vs Rolling-Baseline? | M1-CANDLE-CAL und M1-MID schlagen M0-ROLLING-24H deutlich. |
| O Labels nur aus Kerzen? | Teilweise möglich; First-Passage und 5s-Delay **eingeschränkt** (siehe CSV/Report). |
| Q Forschung ohne OB-Archive? | **Vorläufig ja** mit Candle-RV/Range und eigener Kalibrierung; **nicht** 1:1 Mid-Äquivalenz. |
| S Nicht zulässig | Keine unabhängige Holdout-Bestätigung; keine Handelsregel; keine statistische Äquivalenz nur wegen Punktwert. |

## Artefakte

- Export: `/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten/audits/DLR_P5A_RESEARCH_EXPORT.zip`
- Log (NOHUP): `/home/telgenbuescher/projects/pools+ob+delta_bot/ob_forschungsarbeiten/logs/dlr_p5a/pipeline.log`
- Status: `src/dlr_p5a/status.sh`

## Sicherheit

```
NO_PRODUCTION_CHANGES
NO_DASHBOARD_CHANGES
NO_LIVE_ORDERS
NO_DATABASE_WRITES
NO_NEW_HISTORICAL_DOWNLOADS
NO_GIT_COMMIT
NO_GIT_PUSH
```