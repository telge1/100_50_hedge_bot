# Known legacy regression baseline (V2 worktree @ functional reference)

Tracked failures that are **not** introduced by modular calculator extractions. New V2 work must not add failures beyond this inventory without updating evidence.

**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Last verified V2 HEAD:** `d48f951a` (Phase 1b.3 functional `71a6a552`)

## Summary

| Count | Suite | Pass | Fail | Same on `599d08ef`? |
|-------|-------|------|------|---------------------|
| 8 | See rows below | — | 8 | **Yes** (all eight) |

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

## Passing gates within failing modules (calculator / F2 not implicated)

| Test | Status |
|------|--------|
| `test_hlm_live_p3_v1.py::test_initial_hedge_qty_long100_short0` | PASS |
| `test_hlm_partial_tp_reuse_v1.py::test_initial_partial_tp_qty_unchanged_requires_half_hedge` | PASS (F2 qty) |

## Reproduce

```bash
export POOLS_OB_DELTA_BOT_ROOT=/path/to/pools+ob+delta_bot
export PYTHONPATH="$ROOT/dashboard:$ROOT/src:$ROOT:$POOLS_OB_DELTA_BOT_ROOT"
cd dashboard && python -m pytest research_charts/tests/test_hlm_live_p3_v1.py -q
python -m pytest research_charts/tests/test_hlm_partial_tp_reuse_v1.py -q
```

Do **not** treat these as PASS for release gating until unified-direction parity or test expectation updates are operator-approved.