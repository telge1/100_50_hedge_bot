# HLM-LIVE-P7E-A — Clean Reset & Duplicate Action Lines Fix

## Root cause (verified)

1. **P7E introduced `_rearm_sim_filled_lines`** on Reset Simulation. That path **did not create new drawing IDs** (`dc_replace` is `dataclasses.replace` on the drawing record — ID unchanged).  
2. **Re-arm was the wrong semantics:** every `SIM_FILLED` hedge hline stayed on the chart and returned to **DRAFT**, so the Hedge Manager **re-listed all historical SIM action lines** (including many at the same price, e.g. **0.11000** / Close Rest).  
3. **Duplicates** are **separate persisted hlines** from earlier SIM/LIVE-prep sessions (each `assign_hedge_action` adds one drawing). Re-arm **preserved** them; stacked **axis price labels** and far-from-market lines **distorted autoscale**.  
4. SIM ledger / exit state were cleared in P7E; **drawings were not** — hence DRAFT panel but cluttered chart.

**Not the cause:** dev scenario fixture reload after reset (tombstone + idle DRAFT from P7E blocks that).

## Fix

- Removed re-arm on reset.  
- Added **`purge_sim_hedge_hlines_for_reset`**: deletes persisted **SIM** hedge-action hlines for the symbol/setup via `remove_drawing` (no new IDs).  
- **Keeps:** plain hlines, MLB/MSB boxes, REAL/LIVE-protected lines (`owner` / `not_live_filled is False` / live ref keys).  
- Reset response: `removed_sim_hedge_lines`, `removed_drawing_ids`.

## Tests

| Check | Result |
|--------|--------|
| `test_hlm_f0c_state_isolation_v1.py` (incl. purge + 10× idempotent) | pass |
| `test_hlm_*.py` regression (excl. known dev-only / live collection) | **265 passed**, 3 known unrelated fails |

## Checkpoint

`hedge_line_manager_v1/reports/recovery_checkpoints/hlm_live_p7e_a_predeploy_20261201T161904Z/`

## Commit / runtime

See git log on `feature/ema-touch-structure-v2` after push.

| Item | Value |
|------|--------|
| Exchange writes | 0 |
| Ports 3001/3002 | unchanged |

**User action once:** one **Reset Simulation** removes accumulated SIM hedge hlines (count returned in API); optional browser hard-refresh for JS cache.