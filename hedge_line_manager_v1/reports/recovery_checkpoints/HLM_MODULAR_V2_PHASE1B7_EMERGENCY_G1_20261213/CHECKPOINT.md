# HLM Modular V2 — Phase 1b.7 Emergency Hedge G1

**Status:** Development verified (not personally REAL verified)  
**Pre-change base:** `82a3135d` (Entry `7b0aeaa0`)  
**Pre-tag:** `recovery-pre-hlm-modular-v2-phase1b7-g1-emergency-20261213T231500Z` → `82a3135d`  
**Phase 1b.7 commit:** `85666c7f`  
**Dev-verified tag:** `recovery-hlm-modular-v2-phase1b7-g1-emergency-dev-verified-20261213T213000Z`

## G1 formula

`emergency_hedge_qty(long, short, step)` → `max(0, long − short)` then `round_qty`.

## Regression

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **93 passed** |
| `test_emergency_hedge_gap_only` | **PASS** |
| `test_prepare_main_long_open_link_short` | **PASS** |
| `test_hlm_f0_manual_sim_v1.py` | **PASS** (12) |
| `test_scenario_16_emergency_hedge_gap_only` | **PASS** |
| P5 same-tick isolated | **PASS** |
| P1HC `ready_for_start` | **FAIL** LEG-REG-P1HC-01/02 (pre-existing) |
| Known legacy inventory | **11 tracked** |

## Architecture

| Metric | Value |
|--------|-------|
| `src/hlm` `.py` modules | 44 |
| Mutual legacy↔v2 pairs (`architecture_metrics`) | 42 |

## `hlm_hedge_targets_v1.py` remaining

`hedge_ratio_pct`, `is_hedge_locked_100`, `targets_snapshot`, re-exports only.