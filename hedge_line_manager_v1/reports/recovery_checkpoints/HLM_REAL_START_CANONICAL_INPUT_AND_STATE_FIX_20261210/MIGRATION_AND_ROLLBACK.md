# HLM REAL START — canonical input and stale state fix

**Status:** `HLM_REAL_START_CANONICAL_INPUT_AND_STATE_FIX_READY_FOR_PERSONAL_TEST`  
**Parent baseline:** `3cbefb77976345b33c8a6fd3ff15df97e404d4b4`  
**Fix commit:** `4f99f556` (this change set)  
**Prior audit:** `HLM_REAL_START_REGRESSION_ROOT_CAUSE_IDENTIFIED`

## What changed

1. **REAL operator form (client):** One-time hydration of `#hlmTradeQty` and related fields; distinguishes uninitialized vs operator-cleared quantity; stops canonical sync loop on missing qty; REAL prepare payload never falls back to SIM qty.
2. **Pre-start preview lifecycle (server):** `hlm_live_real_start_state_v1.py` archives obsolete FILLED/off-chart action lines, rebinds from chart during pre-start assess, surfaces explicit `REAL_*` drawing conflicts (no auto-pick), and resets preview bindings after both-flat trade completion.
3. **Sync gate:** Pre-start REAL uses `assess_pre_start_configuration_sync` instead of SIM fingerprint comparison when no active REAL session lock.
4. **F0F:** Repeat-pair rule applies only to chart-backed active Partial TP lines (historical off-chart duplicates excluded).

## Focused tests

```bash
cd dashboard
python -m pytest research_charts/tests/test_hlm_real_start_canonical_input_state_v1.py \
  research_charts/tests/test_hlm_real_operator_form_isolation_v1.py -q
```

## Rollback

```bash
git revert --no-edit <FIX_COMMIT_SHA>
# or hard reset only on a non-production branch:
git checkout 3cbefb77976345b33c8a6fd3ff15df97e404d4b4 -- \
  dashboard/research_charts/hlm_live_real_start_state_v1.py \
  dashboard/research_charts/hlm_live_preview_sync_v1.py \
  dashboard/research_charts/hlm_live_readiness_v1.py \
  dashboard/research_charts/hlm_live_full_trade_closure_v1.py \
  dashboard/research_charts/hlm_live_real_worker_bridge_v1.py \
  dashboard/static/js/research/hlm_hedge_manager_v1.js \
  dashboard/research_charts/tests/test_hlm_real_start_canonical_input_state_v1.py
```

Redeploy dashboard static + Python only after rollback; no exchange writes required.

## Production DOGE preview (non-destructive reconciliation)

**Yes — authorized operator reconciliation recommended before personal REAL START test** on the currently deployed candidate (`3cbefb77`), until this fix is deployed:

- Persisted preview still carries stale `action_lines`, `sync_state: STALE`, and duplicate hedge-open topology on chart.
- This fix **does not delete drawings**; duplicate `hedge_open_50` drafts remain blocked with `REAL_HEDGE_OPEN_MULTIPLE_DRAFT` until the operator removes or reassigns the extra line.
- After deploy: load DOGE LIVE panel once (canonical sync runs) to archive obsolete FILLED metadata and rebind preview lines; then resolve any remaining `REAL_*` conflict messages on chart.

No RESET SETUP, PREPARE LONG, or simulator startup required once fix is live and conflicts are resolved.