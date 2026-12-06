# HLM — Safe RESET SETUP — deployed ready

**Status:** `HLM_SAFE_RESET_SETUP_DEPLOYED_READY`  
**Date:** 2026-12-06 (UTC)  
**Deploy commit (code):** `115cf664` (already on branch; deploy adds checkpoint artifacts only)  
**Tag:** `stable-hlm-safe-reset-setup-deployed-ready-20261206`

## Regression — PASS (candidate bundle)

**241 passed**, **10 deselected** — `recovery_checkpoints/HLM_SAFE_RESET_SETUP_CANDIDATE_20261206/regression_bundle.txt`

Deploy-time bundle re-run: **240 passed**, 1 environmental failure (`test_assess_gate_fails_closed_in_isolated_test_env` while production flat). Documented in checkpoint; not a code regression.

Browser: `HLM_SAFE_RESET_SETUP_BROWSER_VERIFIED` — `recovery_checkpoints/HLM_SAFE_RESET_SETUP_CANDIDATE_20261206/browser_e2e.json`

## Preflight — PASS

`recovery_checkpoints/HLM_SAFE_RESET_SETUP_DEPLOY_20261206T1230Z/files/exchange_readonly_snapshot.json` — flat DOGEUSDT, **0** open orders, no REAL/pending sessions, no UNKNOWN reconcile, worker online, private WS authenticated, **0** exchange writes during preflight.

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` ([DASHBOARD_RESTART.md](../../DASHBOARD_RESTART.md)) |
| MainPID | **3082485 → 3086863** |
| Health | **200** |
| Gates | Unchanged — Partial TP, Close Rest (+ native), Re-Hedge (+ native), `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`, hedge cancel position confirmation |
| Cache busters | `hlm-safe-reset-setup-v1` (`research_charts.js`, `hlm_hedge_manager_v1.js`) |
| Monitor | `monitor_post_safe_reset_setup_deploy.txt` |

State backup pre-restart: checkpoint `files/state_backup/` + SHA256.

## Deployed surface (no new execution flags)

| Piece | Location |
|-------|----------|
| Core | `dashboard/research_charts/hlm_safe_reset_setup_v1.py` |
| API | `POST /api/research/hlm/live/preview/safe-reset-setup` |
| UI | `#hlmSafeResetSetupBtn` — **RESET SETUP** under START REAL |

Reset path: read-only flat gate → local backup/archive → purge SIM hedge hlines → delete preview → SIM lab idle; preserves qty / entry_type / close_rest_offset only. **No exchange writes.** START remains locked until a new valid synchronized setup.

## Safety (unchanged intent)

- Reset blocked unless `assess_safe_reset_flat_gate` is `ok: true` (fresh flat exchange + session disk checks).
- Historical REAL audit JSONL preserved.
- Other symbols / foreign drawings untouched.
- Pools and indicators untouched.

## Operator — required next step (manual)

1. Hard refresh (`hlm-safe-reset-setup-v1`).
2. Confirm flat in UI/worker (same checks as preflight).
3. Press **RESET SETUP**, confirm dialog — **operator only, not Cursor**.
4. Draw **new** hlines; assign actions; prepare/sync. **No** restore of old drawing IDs or trigger prices.
5. START only after full valid synchronized setup.

**No productive reset was run during deploy.**

## References

- Candidate: `HLM_SAFE_RESET_SETUP_CANDIDATE_READY.md`
- Prior isolation deploy: `HLM_CANONICAL_SETUP_ISOLATION_DEPLOYED_RECOVERY_PLAN_READY.md`
- Checkpoint: `recovery_checkpoints/HLM_SAFE_RESET_SETUP_DEPLOY_20261206T1230Z/CHECKPOINT.md`