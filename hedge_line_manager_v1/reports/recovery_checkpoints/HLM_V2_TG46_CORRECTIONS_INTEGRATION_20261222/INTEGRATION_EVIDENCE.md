# HLM_V2_TG46_CORRECTIONS_INTEGRATION — evidence

**Status:** `HLM_V2_TG46_CORRECTIONS_INTEGRATION_QA_PENDING`  
**Mode:** CONTROLLED · DEV_ONLY · APPROVED_INTEGRATION  
**Worktree:** `/home/telgenbuescher/git_worktrees/hlm-v2-tg46-corrections-integration-dev`  
**Branch:** `feature/hlm-v2-tg46-corrections-integration`  
**Functional integration HEAD:** `79ac89bc01215c5a3575fdaddb244795a072e190`  
**Branch tip (evidence docs):** `ed73675ba9d6bf65ebefd337db34bd659639e793`  
**Shared baseline:** `8daafd485111e55d1edff2ce0b0400827e99d69f` (`8daafd48`)  
**Pre-integration tag:** `recovery-pre-hlm-v2-tg46-corrections-integration-20261222T1732Z` → `8daafd48`  
**Remote branch verified:** `origin/feature/hlm-v2-tg46-corrections-integration` → `79ac89bc`

No `DEV_VERIFIED` tag on integration (await independent integration QA).

## Source packages (remote DEV_VERIFIED tags verified)

| Package | DEV_VERIFIED tag | `^{commit}` | Cherry-pick on integration |
|---------|------------------|-------------|----------------------------|
| Hedge open order qty display | `HLM_V2_HEDGE_OPEN_ORDER_QUANTITY_DISPLAY_FIX_DEV_VERIFIED_20261222` | `4b973e07` | `72d97b81` |
| Symbol-based flat position release | `HLM_V2_SYMBOL_BASED_FLAT_POSITION_RELEASE_DEV_VERIFIED_20261222` | `08734878` | `6340a1f8` |
| Direct state push (entry in lineage) | `HLM_V2_DIRECT_STATE_PUSH_ENTRY_DEV_VERIFIED_20261222` | `9d08fea3` | `dc19e0f1` |
| Direct state push all confirmed events | `HLM_V2_DIRECT_STATE_PUSH_ALL_CONFIRMED_EVENTS_DEV_VERIFIED_20261222` | `2f44c9dc` | `79ac89bc` |

Docs-only follow-ups (`0d0ba665`, `18fc608c` on direct-state branch) **not** cherry-picked; functional payloads are complete in `2f44c9dc` / integrated tree.

## Integration method

Cherry-pick onto `8daafd48` in order: **qty → flat release → entry push → all-events**.  
**Merge conflicts:** none.

## Diff inventory (`8daafd48..79ac89bc`)

34 files, **+2038 / −200** (see `git diff --stat`). Touches:

- `hlm_dashboard_state_events_v1.py`, worker bridge, live service, chart JS, trading box authority
- `flat_position_lifecycle.py`, flat reconcile tests TG30/TG32/TG46
- Recovery checkpoint docs from each source package

## Regression results (2026-12-22)

| Area | Command / suite | Result |
|------|------------------|--------|
| Direct state + dedup | `test_hlm_dashboard_state_events_v1.py` (6) + trading box authority (9) | **17 passed** |
| Hedge qty display | `test_hlm_hedge_open_order_qty_display_v1.js` + trading box authority | **PASS** / included above |
| Flat release | TG46 + TG32 + TG30 flat reconcile modules | **15 passed** |
| Clean start / generation | `test_hlm_real_clean_start_three_trades_v1.py` | **8 passed** |
| TG44 lifecycle / amend-race | 9-module battery | **79 passed, 5 skipped** |
| Push client + chart P1–P4 | Node wiring suites | **all PASS** |
| Pool smoke | `dashboard/tests/test_pool_signals_research_charts.py` | **7 passed, 1 failed** (baseline-identical) |
| Pool kernel boundary | `test_lld_research_kernel.py::test_pool_known_at_equality_boundaries` | **PASS** |

### Known baseline skips (not integration regressions)

- **5 skips** — `test_hlm_composite_execution_identity_v1.py` (TG44 terminal exchange evidence absent in worktree).

### Known baseline failure (not integration regression)

- **`test_aps_load_clears_stoch_overlays`** — `HlmTestProductionWriteForbidden` for `drawings.json` when `HLM_TEST_ISOLATION_ROOT` unset. **Reproduces on `8daafd48`** (1 failed, 7 passed).

### Collection noise (not executed as suite)

- Broad `pytest -k hedge_open` under `research_charts/tests/` hit **5 unrelated import/collection errors** in other modules; targeted suites above are authoritative.

## Integration review: flat release vs dashboard push

`maybe_flat_reconcile_at_worker_tick` on successful `released` returns early from the worker tick (**`hlm_live_real_worker_bridge_v1.py`**) **without** calling `publish_confirmed_hlm_dashboard_state_after_persist`. Flat-release core (`flat_position_lifecycle.py`) also has no publisher import.

**Implication for integration QA:** terminal chart refresh on symbol-based flat may still depend on **poll/recovery** until a publish hook is operator-approved on the flat-release persist path. This is a **cross-package wiring gap to validate in browser QA**, not introduced by cherry-pick conflicts.

Verified on integration tree: generation increments on TG46 release tests; idempotent second pass does not re-release stale state (`test_hlm_tg46_symbol_based_flat_release_v1.py`).

## Explicit pending

- Independent **integration** QA sign-off (no `DEV_VERIFIED` tag yet)
- Browser / live performance acceptance
- Merge to `hlm-v2`, production deploy, TG46 recovery, restart, exchange writes

## Recovery references

| Ref | SHA |
|-----|-----|
| Pre-integration | `8daafd48` |
| Post-integration candidate | `79ac89bc` |