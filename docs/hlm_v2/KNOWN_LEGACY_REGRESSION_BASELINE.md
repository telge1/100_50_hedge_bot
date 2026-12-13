# Known legacy regression baseline (V2 worktree @ functional reference)

Tracked failures that are **not** introduced by modular calculator extractions. New V2 work must not add failures beyond this inventory without updating evidence.

**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Last verified V2 HEAD:** Phase 1g.1 P1HC correction (see git log on `feature/hlm-modular-v2-v1`)  
**Prior baseline HEAD:** `85666c7f` (Phase 1b.7 G1)

## Summary

| Count | Suite | Pass | Fail | Same on `599d08ef`? |
|-------|-------|------|------|---------------------|
| 8 | P3 + PTP (see rows below) | — | 8 | **Yes** (all eight) |
| 1 | P5 enforcement full module (LEG-REG-P5-01) | 6 | 1 | **Yes** (pre-1b.4; isolated PASS) |
## Resolved (Phase 1g.1)

| ID | Resolution |
|----|------------|
| LEG-REG-P1HC-01 / LEG-REG-P1HC-02 | **Fixed** — explicit test-boundary stubs for `private_read_status` + deterministic validate-time exchange bundle; fail-closed production path unchanged. See `LEGACY_REGRESSION_READINESS_ANALYSIS.md` § Phase 1g.1. |

**Open failure count:** **9** (was 11 before P1HC correction).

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

### P1HC entry-only (resolved @ Phase 1g.1)

```bash
cd dashboard
PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT" python -m pytest \
  research_charts/tests/test_hlm_p1hc_entry_only_preparation_v1.py::test_entry_only_without_hedge_lines_ready \
  research_charts/tests/test_hlm_p1hc_entry_only_preparation_v1.py::test_readiness_mock_flag_does_not_bypass_private_auth \
  research_charts/tests/test_hlm_p1hc_entry_only_preparation_v1.py::test_explicit_private_read_failure_blocks_start -q
# PASS — positive scenarios use explicit private-read stub; negative scenarios assert PRIVATE_READ_BLOCKED
```

**Note:** `test_full_hedge_with_lines_still_requires_hedge` still fails on pre-1g.1 HEAD (setup lane / chart filter; **not** part of LEG-REG-P1HC-01/02).

## Reproduce (P3 / partial TP reuse)

```bash
export POOLS_OB_DELTA_BOT_ROOT=/path/to/pools+ob+delta_bot
export PYTHONPATH="$ROOT/dashboard:$ROOT/src:$ROOT:$POOLS_OB_DELTA_BOT_ROOT"
cd dashboard && python -m pytest research_charts/tests/test_hlm_live_p3_v1.py -q
python -m pytest research_charts/tests/test_hlm_partial_tp_reuse_v1.py -q
```

Do **not** treat these as PASS for release gating until unified-direction parity or test expectation updates are operator-approved.