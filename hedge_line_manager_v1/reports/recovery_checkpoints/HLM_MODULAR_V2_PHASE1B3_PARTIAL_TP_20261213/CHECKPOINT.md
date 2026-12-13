# HLM Modular V2 — Phase 1b.3 Partial TP (F2) calculator

**Status:** Phase 1b.3 development verified (not personally REAL verified)  
**Branch:** `feature/hlm-modular-v2-v1`  
**Pre-change base:** `2b4a8433` — tag `recovery-pre-hlm-modular-v2-phase1b3-partial-tp-20261213T211200Z`  
**Phase 1b.3 commit:** `aa76f7bd1ea1744d5f7de0ca155073cfd39a61c7`

## Formula extracted (F2)

`partial_close_25_qty(Q0, step)` → `round_qty(Q0 * 0.25, step)` — 25 **percentage points** of Q0 (not 25% of short). Rounding: `hlm.strategy.hedge.round_qty` (shared authority).

**Verified sizing:** Q0=500 → F2 qty **125**; F1 hedge on same Q0 is **250** (`initial_hedge_qty`).

## Out of scope (unchanged)

`first_hedge_partial_tp_qty` in `hlm_hedge_lifecycle_v1.py` (50% of cumulative hedge fill) — lifecycle, not F2.

## Architecture metrics

| Metric | Before (post 1b.2) | After (1b.3) |
|--------|-------------------|--------------|
| `src/hlm` Python modules | 21 | 24 |
| Legacy baseline JSON | unchanged | unchanged |
| `validate_src_hlm_dependencies` | 0 | 0 |

## Regression evidence

| Gate | V2 + src | V2 no src | `599d08ef` |
|------|----------|-----------|------------|
| `tests/hlm_v2/` | **41 passed** | — | — |
| Coordinator same-tick partial TP + re-hedge | PASS | PASS | PASS |
| Phase 1a mandatory gates | PASS | PASS | PASS |
| `test_hlm_auto_v2_matrix_v1.py` (incl. F2) | PASS | PASS | PASS |
| `test_hlm_f0_manual_sim_v1.py` | PASS | PASS | PASS |
| `test_hlm_p1hfg_initial_hedge_partial_tp_v1.py` | PASS | PASS | PASS |
| `test_hlm_verified_hedge_create_path_restored_v1.py` | PASS | PASS | PASS |

### `test_hlm_partial_tp_reuse_v1.py` (pre-existing, not F2 regression)

| Result | Detail |
|--------|--------|
| **6 passed** | Includes F2 qty via `partial_close_25_qty(Decimal("400"))` |
| **4 failed** | Lifecycle/reuse error **strings** (`remaining_hedge` vs `remaining_short`, mirrored trigger) — **identical on V2 and `599d08ef`**; not introduced by 1b.3 |

### `test_hlm_live_p3_v1.py` (pre-existing, documented in 1b.2)

**4 failed / 5 passed** on full file (order-link / preview setup); `test_initial_hedge_qty_long100_short0` passes. Unchanged vs pre-1b.3 baseline.

## Recovery tags

| Tag | Role |
|-----|------|
| `recovery-pre-hlm-modular-v2-phase1b3-partial-tp-20261213T211200Z` | Pre–1b.3 @ `2b4a8433` |
| `recovery-hlm-modular-v2-phase1b3-partial-tp-dev-verified-20261213T212000Z` | Post–1b.3 dev verification |