# HLM Modular V2 — Phase 1b.4 Re-Hedge (F4) calculator

**Status:** Development verified (not personally REAL verified)  
**Branch:** `feature/hlm-modular-v2-v1`  
**Pre-change base:** `8ee84106` (Observability `a697fa15`)  
**Pre-tag:** `recovery-pre-hlm-modular-v2-phase1b4-rehedge-20261213T220000Z`  
**Phase 1b.4 commit:** _(after commit)_

## Formulas extracted

| ID | Function | Rule |
|----|----------|------|
| F4 | `re_hedge_target_qty(Q0, short, step)` | `max(0, 0.5*Q0 - short)`, `round_qty` |
| Dynamic open | `compute_initial_rehedge_qty` | `max(0, 0.5*primary - (hedge_leg - pending_partial_tp))` |
| Qty amend | `compute_required_rehedge_qty` | `max(0, 0.5*primary - hedge_leg - pending_other_open)` |

Rounding: `hlm.strategy.hedge.round_qty` only. Pending TP / open-order aggregation remains in `hlm_live_rehedge_qty_v1` bridge.

**Verified F4 example:** Q0=10000, short=2500 → **2500**; short=5000 → **0**.

## Architecture metrics

| Metric | Before (post 1c) | After (1b.4) |
|--------|------------------|--------------|
| `src/hlm` `.py` modules | 33 | 38 |
| `validate_src_hlm_dependencies` | 0 | 0 |
| Architecture metrics `mutual` | 42 | 42 |

## Regression evidence

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **62 passed** (52 prior + 10 rehedge) |
| `test_hlm_dynamic_rehedge_v1.py` | **11 passed** |
| `test_isolated_tick_partial_tp_then_rehedge_same_tick` (isolated) | **PASS** |
| `test_hlm_rehedge_after_tp_ack_staging_v1.py` | **3 passed** |
| `test_s4b_final_check_b_rehedge_qty_anticipates_outstanding_tp_only` | **PASS** |
| F4 matrix / manual sim targets | **PASS** |
| `test_hlm_p1hfg_initial_hedge_partial_tp_v1.py` | **11 passed** |
| Legacy compat without `src` on PYTHONPATH (dynamic qty) | **PASS** |

### Pre-existing (unchanged)

- Eight failures in [KNOWN_LEGACY_REGRESSION_BASELINE.md](../../../docs/hlm_v2/KNOWN_LEGACY_REGRESSION_BASELINE.md)
- Full-file `test_hlm_trade_coordinator_p5_enforcement_v1.py` may fail `test_isolated_tick_*` when run with entire module (also on pre-1b.4 `8ee84106`); **isolated** invocation is the regression gate (PASS).

## Observability

Calculator I/O-free; boundary events documented in `src/hlm/strategy/rehedge/README.md` (`ComponentId.STRATEGY_REHEDGE` at orchestration — not wired in 1b.4).