# Known legacy regression baseline (V2 worktree @ functional reference)

Tracked failures that are **not** introduced by modular calculator extractions. New V2 work must not add failures beyond this inventory without updating evidence.

**Functional reference:** `599d08ef8f1f3ced73caf3e1bbf532481d50c840`  
**Last verified V2 HEAD:** Phase 1g.5 Partial TP reuse correction (see git log on `feature/hlm-modular-v2-v1`)  
**Prior baseline HEAD:** `0fe5a4c0` (Phase 1g.4 doc follow-up; functional 1g.4 @ `710892f5`)

## Summary

| Count | Suite | Pass | Fail | Same on `599d08ef`? |
|-------|-------|------|------|---------------------|
| 0 | Open documented legacy regressions | — | 0 | N/A (inventory cleared @ 1g.5) |

## Resolved

| ID | Phase | Resolution |
|----|-------|------------|
| LEG-REG-P1HC-01 / LEG-REG-P1HC-02 | 1g.1 | Explicit test-boundary stubs for `private_read_status` + deterministic validate-time exchange bundle. |
| LEG-REG-P5-01 | 1g.2 | `clear_position_authority_store()` / `clear_preview_read_cache()` in P5 `env` fixture; enforcement test patches contract import site for long probe. |
| LEG-REG-P1HC-FH-01 | 1g.3 | LIVE-lane chart fixture (`drawing_lane="live"`) for REAL prepare hedge collect; SIM-lane regression test documents filter behavior. |
| LEG-REG-P3-01–04 | 1g.4 | LIVE-lane P3 fixture; compact `h:` orderLinkId contract assertions; `force_refresh` on prepare. |
| LEG-REG-PTP-01 | 1g.5 | Obsolete rule string — production uses `min(0.25*q0,remaining_hedge)` (`hlm_live_qty_state_v1.py`). |
| LEG-REG-PTP-02 | 1g.5 | Obsolete rejection reason — production uses `partial_tp_reuse_requires_mirrored_trigger` (LONG-primary reuse still requires down trigger). |
| LEG-REG-PTP-03 | 1g.5 | Obsolete rejection reason — production uses `no_remaining_hedge_leg`. |
| LEG-REG-PTP-04 | 1g.5 | Incomplete fixture — `partial_tp_fill_confirmed` requires `_hedge_cycle_established`; added hedge fill evidence + trade_generation alignment; negative tests for missing cycle and in-flight TP. |

**Open failure count:** **0**.

**Verdict (documented inventory only):** `HLM_MODULAR_V2_KNOWN_LEGACY_REGRESSIONS_RESOLVED` @ Phase 1g.5 when all gates in `LEGACY_REGRESSION_READINESS_ANALYSIS.md` pass at the commit SHA.

## Historical inventory (resolved)

| ID | Test (current name) | Was | Production contract |
|----|----------------------|-----|---------------------|
| LEG-REG-PTP-01 | `test_reuse_caps_remaining_hedge_leg_after_fill` | `remaining_short` rule string | `min(0.25*q0,remaining_hedge)` @ `599d08ef` and current |
| LEG-REG-PTP-02 | `test_reuse_requires_mirrored_trigger_for_long_primary` | `down_trigger` reason | `partial_tp_reuse_requires_mirrored_trigger` |
| LEG-REG-PTP-03 | `test_reuse_rejects_no_hedge_leg` | `no_remaining_short` | `no_remaining_hedge_leg` |
| LEG-REG-PTP-04 | `test_manual_reuse_eligible_helper` | Eligibility false without hedge cycle | `_hedge_cycle_established` via `hedge_state` / `hedge_cum_filled_qty` |

## Passing gates within Partial TP module (calculator / F2 not implicated)

| Test | Status |
|------|--------|
| `test_hlm_live_p3_v1.py::test_initial_hedge_qty_long100_short0` | PASS |
| `test_hlm_partial_tp_reuse_v1.py::test_initial_partial_tp_qty_unchanged_requires_half_hedge` | PASS (F2 qty) |
| `test_isolated_tick_partial_tp_then_rehedge_same_tick` (isolated node id) | PASS — use as coordinator same-tick gate |

## Reproduce

**V2 worktree note:** Run dashboard legacy gates with `POOLS_OB_DELTA_BOT_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot` on `PYTHONPATH`. The default `bt_d12_latest_backtester` sibling lookup resolves to `git_worktrees/pools+ob+delta_bot` (missing), not an implementation regression.

### Mandatory 62 + 62 + 49 (Phase 3a.4 invocation)

```bash
./hedge_line_manager_v1/tools/hlm_v2_mandatory_legacy_regression_gates_v1.sh
```

Expect **111** (62 MODS + 49 GATE49 with `src`), then **62** (MODS without `src`), then **49** explicit.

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

### P1HC full-hedge preparation mode (resolved @ Phase 1g.3)

```bash
cd dashboard
PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT" python -m pytest \
  research_charts/tests/test_hlm_p1hc_entry_only_preparation_v1.py -q
# 9 passed — LIVE-lane hedge lines required for full_hedge classification
```

### P3 (resolved @ Phase 1g.4)

```bash
cd dashboard
PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT" python -m pytest research_charts/tests/test_hlm_live_p3_v1.py -q
# 10 passed
```

### Partial TP reuse (resolved @ Phase 1g.5)

```bash
export POOLS_OB_DELTA_BOT_ROOT=/path/to/pools+ob+delta_bot
export PYTHONPATH="$ROOT/dashboard:$ROOT/src:$ROOT:$POOLS_OB_DELTA_BOT_ROOT"
cd dashboard && python -m pytest research_charts/tests/test_hlm_partial_tp_reuse_v1.py -q
# 12 passed
```

## Limitations

- Cleared inventory covers **documented** legacy regression rows only — not unconditional foundation acceptance, REAL runtime readiness, or Phase 2 approval.
- Partial TP negative paths (`test_manual_reuse_ineligible_*`) assert production gates without weakening error-string contracts.