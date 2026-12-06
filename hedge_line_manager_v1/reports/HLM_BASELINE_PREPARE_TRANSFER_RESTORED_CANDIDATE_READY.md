# HLM_BASELINE_PREPARE_TRANSFER_RESTORED_CANDIDATE_READY

**Status:** `HLM_BASELINE_PREPARE_TRANSFER_RESTORED_CANDIDATE_READY`  
**Date (UTC):** 2026-12-06  
**Baseline:** tag `stable-hlm-real-execution-lifecycle-20261205` · commit `1c16683a`  
**Regression introduced:** `d8ab3c6f` (scalar patch short-circuit without structural transfer)  
**Prior work on branch:** `824b79c9` (empty-setup PREPARE LONG SIM path) · deploy checkpoint `7b73b027`  
**Production (unchanged):** MainPID **3123776** — **no deploy, no restart, no exchange writes**

## Summary

Minimal recovery restores the **canonical `prepare_live_preview` transfer** whenever setup structure changes, while keeping the **`d8ab3c6f` scalar patch path** for qty, limit price, and close-rest offset only.

| Concern | Fix |
|--------|-----|
| Structural assigns / entry-only → full hedge | `live_prepare_requires_full_transfer()` → `prepare_live_preview` with `force_refresh: true` |
| Entry-only rebind wiping hedge lines | Promote `preparation_mode` when chart has hedge hlines; do not clear `action_lines` |
| Fake SYNCED with chart hedges unbound | `assess_preview_sync`: `entry_only_chart_hedge_lines_not_bound` → **STALE** |
| Operator PREPARE LONG (structural) | `buildLivePreparePayload(sym, { structural: true })` → `force_refresh: true` |
| Debounced box sync (scalar) | Default `force_refresh: false` unchanged |

## Code touchpoints

- `dashboard/research_charts/hlm_live_preview_sync_v1.py` — `chart_hedge_action_line_count`, `live_prepare_requires_full_transfer`, `_promote_entry_only_when_chart_has_hedge_lines`, rebind + sync assess changes
- `dashboard/research_charts/hlm_live_service_v1.py` — `live_prepare` branches on `force_full`; sets `transfer_body["force_refresh"] = True` before transfer
- `dashboard/static/js/research/hlm_hedge_manager_v1.js` — `buildLivePreparePayload`, structural PREPARE LONG
- Cache buster: `hlm-baseline-prepare-transfer-v1` (`research_charts.html`, E2E shell)

## Baseline diff (recovery slice vs `1c16683a`)

Recovery-specific additions on top of post-baseline work (initial long TP, close rest, scalar sync, etc.):

```text
hlm_live_preview_sync_v1.py   +live_prepare_requires_full_transfer, rebind promotion, STALE reason
hlm_live_service_v1.py          +force_full gate before prepare_live_preview
hlm_hedge_manager_v1.js       +buildLivePreparePayload structural flag
```

Full file diff vs baseline for the three modules:

```bash
git diff 1c16683a..HEAD -- \
  dashboard/research_charts/hlm_live_preview_sync_v1.py \
  dashboard/research_charts/hlm_live_service_v1.py \
  dashboard/static/js/research/hlm_hedge_manager_v1.js
```

## Tests

| Suite | Result |
|-------|--------|
| `test_hlm_baseline_prepare_transfer_restoration_v1.py` | pass — entry-only + chart assigns → full transfer, 3 action lines, `initial_long_tp_price`, SYNCED |
| `test_hlm_prepare_entry_qty_sync_v1.py` | pass (in bundle) — qty patch does not clobber entry type |
| `test_hlm_baseline_prepare_transfer_browser_v1.py` | pass — full Playwright + harness workflow |

**Regression bundle:** `245 passed`, `13 deselected`  
Log: `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_BASELINE_PREPARE_TRANSFER_RESTORED_CANDIDATE_20261206/regression_bundle.txt`

Command:

```bash
bash hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh \
  "$(pwd)" baseline_prepare_transfer_restore /tmp/hlm_regression.txt
```

## Browser workflow evidence

Harness: `hlm_cols_v1_simple_browser_harness_v1.py` + production template shell (`hlm-baseline-prepare-transfer-v1`).

Script: `hedge_line_manager_v1/tools/hlm_baseline_prepare_transfer_workflow_browser_e2e.mjs`

**Tag:** `HLM_BASELINE_PREPARE_TRANSFER_BROWSER_VERIFIED`  
**Artifact:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_BASELINE_PREPARE_TRANSFER_RESTORED_CANDIDATE_20261206/browser_e2e.json`

Workflow covered: RESET → empty draft → Limit 500 @ 0.04847 → PREPARE LONG → prepared line → initial long TP + hedge open + partial TP + re-hedge → structural prepare → `full_hedge` / 3 action lines / `initial_long_tp` → drags → qty + close-rest scalar patch → reload → SYNCED, no duplicate lines.

## Acceptance mapping

- No preview line not found / stale revision / ghost refs / duplicate action lines — browser + unit asserts
- No unintended entry-only with chart hedges — promotion + full transfer
- No phantom positions / exchange writes — audit env `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`
- Scalar limit/qty/offset alignment preserved — existing `test_hlm_prepare_entry_qty_sync_v1` + E2E patch step
- Later fixes retained — no changes to pools, indicators, worker gates, or production state

## Deploy

**Not deployed.** Candidate only; production remains at checkpoint `7b73b027` / PID **3123776** until explicitly requested.