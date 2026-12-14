# LONG/SHORT strategy calculator parity verification

**Checkpoint:** direction parity slice on `feature/hlm-modular-v2-v1`  
**Direction profile:** `src/hlm/core/direction/` @ `d4efadaa`  
**Reference scenario:** Q0=500, hedge=250, partial/re-hedge/close-rest=125

**Checkpoint commit:** `f830affb8f828c2cc689c9e6af2339ac2b975c89`  
**Recovery tag:** `recovery-hlm-modular-v2-long-short-strategy-parity-20261214T073234Z`

## Verdict

`HLM_MODULAR_V2_LONG_SHORT_STRATEGY_PARITY_DEV_VERIFIED`

## Calculator summary

| Calculator | Shared implementation | LONG | SHORT | Notes |
|------------|----------------------|------|-------|-------|
| Entry F0 | `resolve_main_open_qty` + leg-specific paths | ✓ | ✓ | Explicit `primary_side` on dispatch |
| Hedge F1 | `primary_hedge_open_qty` / `initial_hedge_qty` | ✓ | ✓ | 50% primary Q0 |
| Partial TP F2 | `partial_close_primary_q0_qty` | ✓ | ✓ | 25% primary Q0 |
| Re-hedge F4 | `re_hedge_target_qty` + `compute_initial_rehedge_qty` | ✓ | ✓ | `primary_side` branches |
| Emergency G1 | `emergency_hedge_qty(long, short)` | ✓ | partial | Physical long−short only; short-primary gap **unresolved** |
| Close Rest | `CloseRestQtyInput.for_primary_side` | ✓ | ✓ | Offset signed v2 not inverted per direction |
| Break-even | `compute_combined_break_even` | ✓ | ✓ | Physical legs; mirrored avgs tested |

## Unresolved (no new rules invented)

- **G1 emergency** for SHORT primary when imbalance is excess short not expressible as `max(0, long−short)` — product/legacy uses physical legs; coordinator may block REAL short paths.
- **Close Rest trigger exchange enum** in `compute_close_rest_trigger` still uses placeholder `trigger_direction_exchange: 1` — profile trigger strings live in `core/direction`.
- **Entry strategy validation** still `planned_long_qty` field name (legacy bridge).

## Tests

- `tests/hlm_v2/test_strategy_direction_parity.py` — mirrored reference scenario
- Existing baseline oracles unchanged (`test_independent_baseline_equivalence`, close rest 599d08ef fixtures)

## Gates

- Full `tests/hlm_v2/` + mandatory legacy bundles at checkpoint commit.