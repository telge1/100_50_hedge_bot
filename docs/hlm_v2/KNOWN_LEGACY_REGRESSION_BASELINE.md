# Known legacy regression baseline (V2 worktree @ functional reference)

Tracked failures that are **not** introduced by modular calculator extractions. New V2 work must not add failures beyond this inventory without updating evidence.

**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Last verified V2 HEAD:** Phase 1g.1 P1HC correction (see git log on `feature/hlm-modular-v2-v1`)  
**Prior baseline HEAD:** `85666c7f` (Phase 1b.7 G1)

## Summary

| Count | Suite | Pass | Fail | Same on `599d08ef`? |
|-------|-------|------|------|---------------------|
| 8 | P3 + PTP (see rows below) | — | 8 | **Yes** (all eight) |
## Resolved

| ID | Phase | Resolution |
|----|-------|------------|
| LEG-REG-P1HC-01 / LEG-REG-P1HC-02 | 1g.1 | Explicit test-boundary stubs for `private_read_status` + deterministic validate-time exchange bundle. |
| LEG-REG-P5-01 | 1g.2 | `clear_position_authority_store()` / `clear_preview_read_cache()` in P5 `env` fixture; enforcement test patches contract import site for long probe. |

**Open failure count:** **9** (8 original P3/PTP + 1 newly inventoried P1HC module defect below).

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
| LEG-REG-P1HC-FH-01 | `test_hlm_p1hc_entry_only_preparation_v1.py::test_full_hedge_with_lines_still_requires_hedge` | `preparation_mode` is `entry_only` (expected `full_hedge`) after chart hedge line + `live_prepare` | **Pre-existing @ `6215b6a0`** (before Phase 1g.2); fails **in isolation**; chart/setup lane filter — **out of scope** for 1g.1/1g.2 |
## Passing gates within failing modules (calculator / F2 not implicated)

| Test | Status |
|------|--------|
| `test_hlm_live_p3_v1.py::test_initial_hedge_qty_long100_short0` | PASS |
| `test_hlm_partial_tp_reuse_v1.py::test_initial_partial_tp_qty_unchanged_requires_half_hedge` | PASS (F2 qty) |
| `test_isolated_tick_partial_tp_then_rehedge_same_tick` (isolated node id) | PASS — use as coordinator same-tick gate |

## Reproduce

### P5 coordinator module (resolved @ Phase 1g.2)

```bash
cd dashboard
PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT" python -m pytest \
  research_charts/tests/test_hlm_trade_coordinator_p5_enforcement_v1.py -q
# 7 passed — order-independent (enforcement then isolated, full module x2)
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

### P1HC full-hedge preparation mode (LEG-REG-P1HC-FH-01)

```bash
cd dashboard
PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT" python -m pytest \
  research_charts/tests/test_hlm_p1hc_entry_only_preparation_v1.py::test_full_hedge_with_lines_still_requires_hedge -q
# FAIL — preparation_mode entry_only despite hedge line on chart (setup lane / registry; not P1HC readiness)
```

## Reproduce (P3 / partial TP reuse)

```bash
export POOLS_OB_DELTA_BOT_ROOT=/path/to/pools+ob+delta_bot
export PYTHONPATH="$ROOT/dashboard:$ROOT/src:$ROOT:$POOLS_OB_DELTA_BOT_ROOT"
cd dashboard && python -m pytest research_charts/tests/test_hlm_live_p3_v1.py -q
python -m pytest research_charts/tests/test_hlm_partial_tp_reuse_v1.py -q
```

Do **not** treat these as PASS for release gating until unified-direction parity or test expectation updates are operator-approved.