# HLM Modular V2 — Phase 1b.7 Emergency Hedge G1

**Status:** Development verified (not personally REAL verified)  
**Pre-change base:** `82a3135d` (Entry `7b0aeaa0`)  
**Pre-tag:** `recovery-pre-hlm-modular-v2-phase1b7-g1-emergency-20261213T231500Z`  
**Phase 1b.7 commit:** _(after commit)_

## G1 formula

`emergency_hedge_qty(long, short, step)` → `max(0, long − short)` then `round_qty`.

## Regression

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **93 passed** |
| `test_emergency_hedge_gap_only` | **PASS** |
| P5 same-tick isolated | **PASS** |
| Known legacy inventory | **11 tracked** (+ P1HC-01/02) |

## `hlm_hedge_targets_v1.py` remaining

`hedge_ratio_pct`, `is_hedge_locked_100`, `targets_snapshot`, re-exports only.