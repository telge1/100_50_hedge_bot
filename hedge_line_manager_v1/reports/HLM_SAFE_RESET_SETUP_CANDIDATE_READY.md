# HLM_SAFE_RESET_SETUP_CANDIDATE_READY

**Target status:** `HLM_SAFE_RESET_SETUP_CANDIDATE_READY`  
**Base:** Canonical setup isolation deployed (`75e7bd44`); fix logic `13f10de1`  
**Production:** No restart, no operator reset — first productive use is operator-driven after deploy.

## Reused building blocks

| Existing | Role in SAFE RESET |
|----------|-------------------|
| `sim_reset` → `purge_sim_hedge_hlines_for_reset` | Remove SIM-owned hedge hlines (non-REAL-protected only) |
| `live_discard` / `delete_preview` | Drop LIVE preview JSON |
| `reset_bundle` + `purge_sim_lab_artifacts_for_symbol` | Idle SIM lab; clear stale setup orphans |
| `clear_initial_long_tp_exit_state` | Exit-phase field cleanup (no audit JSONL delete) |
| `assert_live_execution_locked` | No exchange writes |

## New surface

| Item | Description |
|------|-------------|
| `hlm_safe_reset_setup_v1.py` | Flat gate + backup archive + orchestration |
| `POST /api/research/hlm/live/preview/safe-reset-setup` | Server API (`confirm: true`) |
| Trading box **RESET SETUP** | Under START REAL; `confirm` dialog |
| Cache buster (pending deploy) | `hlm-safe-reset-setup-v1` |

## Safety gate (server)

Reset allowed only when `assess_safe_reset_flat_gate` reports `ok: true`:

- Exchange long/short **0** (fresh private read)
- **0** open orders
- No REAL / pending-entry session on disk
- No UNKNOWN flat reconcile
- Worker online, WS authenticated, no execution fault
- No in-flight preview `action_lines` (`REPLACING` / `ACTIVE` / …)

Otherwise **400** `hlm_safe_reset_blocked`.

## Operator preservation

From preview/body before discard: `planned_long_qty`, `entry_type`, `close_rest_offset_pct` — **not** hedge trigger prices or `limit_price` auto-restore.

## Tests

| Asset | Coverage |
|-------|----------|
| `test_hlm_safe_reset_setup_v1.py` | Polluted fixture, reset, gate block, browser subprocess |
| `hlm_safe_reset_setup_browser_e2e.mjs` | Dual setup → reset → single fresh line → prepare |

## Regression

**241 passed**, **10 deselected** — `recovery_checkpoints/HLM_SAFE_RESET_SETUP_CANDIDATE_20261206/regression_bundle.txt`

Additional deselect vs 237/9 bundle: `test_safe_reset_setup_browser_e2e` (Playwright).

## Verify locally

```bash
cd dashboard
PYTHONPATH=research_charts:.. HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  ../.venv/bin/python -m pytest research_charts/tests/test_hlm_safe_reset_setup_v1.py -q

node hedge_line_manager_v1/tools/hlm_safe_reset_setup_browser_e2e.mjs
```

## Operator deploy (when approved)

1. Pull candidate commit; hard refresh `hlm-safe-reset-setup-v1`.
2. Confirm exchange flat in UI/worker.
3. Press **RESET SETUP**, confirm dialog.
4. Draw new hlines, assign actions, prepare/sync — START remains locked until valid synchronized setup.