# Known legacy regression baseline (V2 worktree @ functional reference)

Tracked failures that are **not** introduced by modular calculator extractions. New V2 work must not add failures beyond this inventory without updating evidence.

**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Last verified V2 HEAD:** `85666c7f` (Phase 1b.7 G1; Phase 1b.6 functional `7b0aeaa0`)

## Summary

| Count | Suite | Pass | Fail | Same on `599d08ef`? |
|-------|-------|------|------|---------------------|
| 8 | See rows below | — | 8 | **Yes** (all eight) |
| 1 | P5 enforcement full module (LEG-REG-P5-01) | 6 | 1 | **Yes** (pre-1b.4; isolated PASS) |
| 2 | P1HC entry-only (LEG-REG-P1HC-01) | 0 | 2 | **Suspected pre-existing** — not calculator/test-order flake |

## Inventory

| ID | Test | Failure | Baseline evidence |
|----|------|---------|-------------------|
| LEG-REG-P3-01 | `test_hlm_live_p3_v1.py::test_conditional_prepare_parameters` | Order link / preview assertion | FAIL on V2 + `599d08ef` (full P3 run, `POOLS_OB_DELTA_BOT_ROOT` set) |
| LEG-REG-P3-02 | `test_hlm_live_p3_v1.py::test_full_preview_preparation_locked_start` | `prepared_orders` empty | Same |
| LEG-REG-P3-03 | `test_hlm_live_p3_v1.py::test_cr_prepare_not_amend` | IndexError (no prepared order) | Same |
| LEG-REG-P3-04 | `test_hlm_live_p3_v1.py::test_close_rest_ki003_blocked` | StopIteration | Same |
| LEG-REG-PTP-01 | `test_hlm_partial_tp_reuse_v1.py::test_reuse_caps_remaining_short_after_fill` | Rule string `remaining_hedge` vs `remaining_short` | Same on V2 and `599d08ef` |
| LEG-REG-PTP-02 | `test_hlm_partial_tp_reuse_v1.py::test_reuse_requires_down_trigger` | `mirrored_trigger` vs `down_trigger` | Same |
| LEG-REG-PTP-03 | `test_hlm_partial_tp_reuse_v1.py::test_reuse_rejects_no_short` | `no_remaining_hedge_leg` vs `no_remaining_short` | Same |
| LEG-REG-PTP-04 | `test_hlm_partial_tp_reuse_v1.py::test_manual_reuse_eligible_helper` | Eligibility false | Same |
| LEG-REG-P5-01 | `test_hlm_trade_coordinator_p5_enforcement_v1.py::test_isolated_tick_partial_tp_then_rehedge_same_tick` | `tp_submit.called` is False when entire module file is collected/run | **Repro on `8ee84106` with no 1b.4 file changes** (`git stash`); **PASS** when test is run in isolation |
| LEG-REG-P1HC-01 | `test_hlm_p1hc_entry_only_preparation_v1.py::test_entry_only_without_hedge_lines_ready[200]` | `validate_preview_doc(...)["ready_for_start"]` is False after `live_validate` | **Repro on `3da64da1` and `82a3135d`** before Phase 1b.6 file changes; fails **in isolation** (not P5-style collection order) |
| LEG-REG-P1HC-02 | `test_hlm_p1hc_entry_only_preparation_v1.py::test_entry_only_without_hedge_lines_ready[400]` | Same as P1HC-01 | Same evidence |

## Passing gates within failing modules (calculator / F2 not implicated)

| Test | Status |
|------|--------|
| `test_hlm_live_p3_v1.py::test_initial_hedge_qty_long100_short0` | PASS |
| `test_hlm_partial_tp_reuse_v1.py::test_initial_partial_tp_qty_unchanged_requires_half_hedge` | PASS (F2 qty) |
| `test_isolated_tick_partial_tp_then_rehedge_same_tick` (isolated node id) | PASS — use as coordinator same-tick gate |

## Reproduce

### P5 full-module flake (LEG-REG-P5-01)

```bash
cd dashboard
PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT" python -m pytest research_charts/tests/test_hlm_trade_coordinator_p5_enforcement_v1.py -q
# Often 1 failed: test_isolated_tick_partial_tp_then_rehedge_same_tick

PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT" python -m pytest \
  research_charts/tests/test_hlm_trade_coordinator_p5_enforcement_v1.py::test_isolated_tick_partial_tp_then_rehedge_same_tick -q
# PASS (binding gate)
```

### P1HC entry-only `ready_for_start` (LEG-REG-P1HC-01/02)

```bash
cd dashboard
PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT" python -m pytest \
  research_charts/tests/test_hlm_p1hc_entry_only_preparation_v1.py::test_entry_only_without_hedge_lines_ready -q
# 2 failed — assertion on ready_for_start; earlier assertions in test pass (entry_valid, sync)
```

**Classification:** Pre-existing on current V2 line before entry calculator extraction; **not** attributed to modular entry/G1 math. Distinct from LEG-REG-P5-01 (full-module collection only).

## Reproduce (P3 / partial TP reuse)

```bash
export POOLS_OB_DELTA_BOT_ROOT=/path/to/pools+ob+delta_bot
export PYTHONPATH="$ROOT/dashboard:$ROOT/src:$ROOT:$POOLS_OB_DELTA_BOT_ROOT"
cd dashboard && python -m pytest research_charts/tests/test_hlm_live_p3_v1.py -q
python -m pytest research_charts/tests/test_hlm_partial_tp_reuse_v1.py -q
```

Do **not** treat these as PASS for release gating until unified-direction parity or test expectation updates are operator-approved.