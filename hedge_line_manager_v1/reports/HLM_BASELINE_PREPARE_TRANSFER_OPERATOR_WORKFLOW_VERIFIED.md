# HLM_BASELINE_PREPARE_TRANSFER_OPERATOR_WORKFLOW_VERIFIED

**Status:** `HLM_BASELINE_PREPARE_TRANSFER_OPERATOR_WORKFLOW_VERIFIED`  
**Candidate:** `3606c161` (backend unchanged in this tranche)  
**Date (UTC):** 2026-12-06  

## Scope / limitation

Browser proof uses isolated shell **`/e2e/operator-workflow`**:

- Production **`hlm_hedge_manager_v1.js`** (compact trading panel markup + cache buster `hlm-baseline-prepare-transfer-v1`)
- Production **`research_trp/chart.js`** context menu (`hlm-assign`) and pointer drag simulation
- **Not** the full `research_charts.html` multi-pane dashboard (collector/CH/pool deps not spun in harness)

Mutations in the E2E driver: **UI only** (buttons, fields, chart tool, context menu, drags). Test harness uses **GET** for assertions.

## Operator flow exercised

1. **RESET SETUP** (`#hlmSafeResetSetupBtn` + confirm)
2. Entry fields: Limit · 500 · `0.048475`
3. **PREPARE LONG** → prepared overlay @ `0.04847`
4. H-line tool (`#e2eToolHline`) + parent bridge point persist (same path as chart click)
5. Context menu assign: `initial_long_tp`, `hedge_open_50`, `hedge_close_25` (↓), `re_hedge_50`
6. Debounced **canonical live sync** after assigns → `full_hedge`, 3 `action_lines`, **SYNCED** (read-only check)
7. UI scalar edit: qty **480**, limit **0.04847**, close rest **0.35**, then **PREPARE LONG** (operator apply — not test `fetch` repair)
8. Three **pointer drags** on hedge `sim_drawing_id:line` overlays
9. **Reload** → preview qty **480**, 3 lines, **SYNCED**

## Artifacts

- Shell: `hedge_line_manager_v1/tools/hlm_baseline_operator_workflow_e2e_shell.html`
- E2E: `hedge_line_manager_v1/tools/hlm_baseline_prepare_transfer_workflow_browser_e2e.mjs`
- Harness routes: `live/real/chart/assign`, `e2e/parent-handle-drawing-event`, `operator-workflow` page
- Tag: `HLM_BASELINE_PREPARE_TRANSFER_OPERATOR_WORKFLOW_VERIFIED`

## Tests

```bash
node hedge_line_manager_v1/tools/hlm_baseline_prepare_transfer_workflow_browser_e2e.mjs
pytest dashboard/research_charts/tests/test_hlm_baseline_prepare_transfer_browser_v1.py
```

Full bundle: **`hlm_run_regression_bundle.sh`** (245 tests) unchanged count target.

## Production

No deploy · no restart · no exchange writes.