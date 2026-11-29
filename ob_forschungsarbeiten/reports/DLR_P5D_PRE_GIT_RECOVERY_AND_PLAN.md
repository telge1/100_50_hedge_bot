# DLR-P5D-PRE — Git Recovery Audit & Implementation Plan

**Status:** `DLR_P5D_PRE_COMPLETE`  
**Date:** 2026-11-29  

Read-only audit preceding **DLR-P5D-R1** full recovery checkpoint. No Market Activity implementation in this phase.

## Repositories

| Repo | Path | Role |
|------|------|------|
| Main | `pools+ob+delta_bot` | Dashboard, `ob_forschungsarbeiten`, tools |
| Collector | `orderbook_analyse` | `orderbook_v2_live`, OI collector |

Not in scope: `spread_recovery_hedge_short_dev` (parallel dashboard clone), `signal_generator_stoch_waves`.

## Key findings

- Branch `pools-ob-delta-bot` @ `6cf36153`, large dirty tree; ~87k untracked entries dominated by `results/` and CH import checkpoints under `live_micro_lld_v2_ch_test/`.
- P4 DOGE window 2026-10-27 … 2026-11-25: 30× raw OB zip + `pass_day.stream()` replay; **no persisted `mid[86400]` parquet** — P5D needs one-time batch materialization.
- ClickHouse: 0 OB rows in P4 window (see `DLR_P5C_HISTORICAL_FULL_OB_AUDIT.md`).
- Live collector: single WS + `FullBookState.mid()` (see `DLR_P5B_LIVE_INFRASTRUCTURE_AUDIT.md`).
- Feature branch `feature/market-activity-indicator-v1` did not exist at audit time.

## Recovery plan (executed in P5D-R1)

1. Commit A — dashboard + OB bridge (exclude `user_data`, CH import history trees).
2. Commit B — DLR P0–P5C source, reports, frozen config, small result JSON/CSV (no raw archives, no parquets).
3. Commit C — tools + reports backtest tooling.
4. Collector checkpoint commit (OI modules only; configs after secret scan).
5. Tag `recovery/pre-market-activity-20261129` on both repos.
6. Branch `feature/market-activity-indicator-v1` from tag (worktree recommended for implementation).

## P5D data SoT (DOGEUSDT)

- Raw: `ob_forschungsarbeiten/data/raw/dlr_p4/orderbook/DOGEUSDT_*_ob200.data.zip` (30 days).
- Frozen M1: `configs/dlr_p4_frozen_validation_config.json`, `results/dlr_p4/model_coefficients.json`.
- Canonical feature fn: `src/dlr_p4/features.py` → `_range_vol`.
- Planned caches: `ob_forschungsarbeiten/results/dlr_p5d/` (not created in PRE/R1).

## References

- `reports/DLR_P5A_FINAL_REPORT.md`
- `reports/DLR_P5B_LIVE_INFRASTRUCTURE_AUDIT.md`
- `reports/DLR_P5C_HISTORICAL_FULL_OB_AUDIT.md`