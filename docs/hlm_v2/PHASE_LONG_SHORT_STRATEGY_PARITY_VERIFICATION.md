# LONG/SHORT strategy calculator parity verification

**Checkpoint:** direction parity slice on `feature/hlm-modular-v2-v1`  
**Direction profile:** `src/hlm/core/direction/` @ `d4efadaa`  
**Reference scenario:** Q0=500, hedge=250, partial/re-hedge/close-rest=125

**Parity implementation:** `f830affb8f828c2cc689c9e6af2339ac2b975c89`  
**Finalization commit:** `bc8d96335b7ba7b2f6ee6163f14d7ad0283c4f90`  
**Recovery tag:** `recovery-hlm-modular-v2-long-short-strategy-parity-final-20261214T073601Z`

## Verdict

`HLM_MODULAR_V2_LONG_SHORT_STRATEGY_PARITY_FINAL_ACCEPTED` (after finalization commit + green gates)

## Calculator summary

| Calculator | Shared implementation | LONG | SHORT | Notes |
|------------|----------------------|------|-------|-------|
| Entry F0 | `resolve_main_open_qty` + leg-specific paths | ✓ | ✓ | Explicit `primary_side` on dispatch |
| Hedge F1 | `primary_hedge_open_qty` / `initial_hedge_qty` | ✓ | ✓ | 50% primary Q0 |
| Partial TP F2 | `partial_close_primary_q0_qty` | ✓ | ✓ | 25% primary Q0 |
| Re-hedge F4 | `re_hedge_target_qty` + `compute_initial_rehedge_qty` | ✓ | ✓ | `primary_side` branches |
| Emergency G1 | `emergency_hedge_gap_qty(primary, hedge)` + LONG bridge | ✓ | ✓ | Shared `max(0, primary−hedge)`; `emergency_hedge_qty` = long-primary bridge |
| Close Rest | `CloseRestQtyInput.for_primary_side` | ✓ | ✓ | Offset signed v2 not inverted per direction |
| Break-even | `compute_combined_break_even` | ✓ | ✓ | Physical legs; mirrored avgs tested |

## Unresolved (no new rules invented)

- **Runtime G1 dispatch** still calls `emergency_hedge_qty(long, short)` (LONG-primary bridge) — SHORT REAL blocked; gap API ready for direction-aware callers.
- **Close Rest trigger exchange enum** in `compute_close_rest_trigger` still uses placeholder `trigger_direction_exchange: 1` — profile trigger strings live in `core/direction`.
- **Entry strategy validation** still `planned_long_qty` field name (legacy bridge).

## Finalization — legacy gate environment (root cause)

`bt_d12_latest_backtester.resolve_pools_ob_repo()` defaults to `\<worktree-parent\>/pools+ob+delta_bot`. The V2 worktree lives under `git_worktrees/`, so the sibling path does not exist unless `POOLS_OB_DELTA_BOT_ROOT` is set.

**Not an implementation regression.** Re-run mandatory gates from `dashboard/` with:

```bash
export POOLS_OB_DELTA_BOT_ROOT=/home/telgenbuescher/projects/pools+ob+delta_bot
export PYTHONPATH="$ROOT/src:$ROOT/dashboard:$ROOT:$POOLS_OB_DELTA_BOT_ROOT"   # 62 with src
# then PYTHONPATH="$ROOT/dashboard:$ROOT:$POOLS_OB_DELTA_BOT_ROOT"             # 62 without src
```

Production/dashboard systemd sets both variables (see `DASHBOARD_RESTART.md`).

## Finalization — G1 mirrored results

| Case | Result |
|------|--------|
| LONG primary 500 / SHORT hedge 250 (`emergency_hedge_qty`) | 250 |
| SHORT primary 500 / LONG hedge 250 (`emergency_hedge_gap_qty`) | 250 |
| Equal quantities | 0 |
| Hedge larger than primary | 0 |
| Step round 49.9 − 10 @ step 10 | 30 |
| `emergency_hedge_g1_baseline_599d08ef.json` | unchanged (LONG bridge) |

## Tests

- `tests/hlm_v2/test_strategy_direction_parity.py` — mirrored reference scenario
- Existing baseline oracles unchanged (`test_independent_baseline_equivalence`, close rest 599d08ef fixtures)

## Gates (finalization @ `bc8d9633`)

| Gate | Result |
|------|--------|
| `tests/hlm_v2/` | **305 passed** |
| Legacy mandatory 62 (+ `src` on `PYTHONPATH`) | **62 passed** |
| Legacy mandatory 62 (no `src`) | **62 passed** |
| Legacy P3+P1HC+P5+PTP+TG21+worker | **49 passed** |