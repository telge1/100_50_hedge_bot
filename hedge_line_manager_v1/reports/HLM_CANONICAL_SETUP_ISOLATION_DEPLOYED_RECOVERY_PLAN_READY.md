# HLM — Canonical setup isolation — deployed, recovery plan ready

**Status:** `HLM_CANONICAL_SETUP_ISOLATION_DEPLOYED_RECOVERY_PLAN_READY`  
**Date:** 2026-12-06 (UTC)  
**Fix commit:** `13f10de1`  
**Tag:** `stable-hlm-canonical-setup-isolation-deployed-recovery-plan-ready-20261206`

## Regression — PASS

**237 passed**, **9 deselected** — `recovery_checkpoints/HLM_CANONICAL_SETUP_ISOLATION_DEPLOY_20261206T1215Z/files/regression_full_bundle.txt`

| vs prior deploy bundle (230 / 8) | Change |
|----------------------------------|--------|
| Passed | +7 unit tests from `test_hlm_canonical_setup_isolation_minimal_revert_v1.py` |
| Deselected | +1: `test_canonical_setup_isolation_browser_e2e` (Playwright subprocess; excluded by `-k "not browser_e2e"`) |

**All 9 deselected tests (explicit):**

1. `test_p1hegf_browser_e2e_cancel_lifecycle`
2. `test_hlm_prepared_line_price_sync_browser_e2e`
3. `test_cols_v1_simple_browser_e2e_bundle`
4. `test_canonical_setup_isolation_browser_e2e` **(new)**
5–9. Five parametrized `test_selected_pytest_modules_do_not_mutate_production_user_data[...]` (production path isolation; not in bundle by design)

Browser E2E evidence (run outside bundle): `files/browser_e2e.json` — `HLM_CANONICAL_SETUP_ISOLATION_BROWSER_VERIFIED`

## Preflight — PASS

`files/exchange_readonly_snapshot.json` — flat DOGEUSDT, **0** open orders, no REAL/pending sessions, no UNKNOWN reconcile, worker online, private WS authenticated, **0** exchange writes.

## Production runtime

| Item | Value |
|------|--------|
| Restart | `systemctl --user restart dashboard.service` ([DASHBOARD_RESTART.md](../../DASHBOARD_RESTART.md)) |
| MainPID | **3072276 → 3082485** |
| Health | **200** |
| Gates | Unchanged — Partial TP, Close Rest (+ native), Re-Hedge (+ native), `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`, hedge cancel position confirmation |
| Cache busters | `hlm-canonical-setup-isolation-v1` (`research_charts.js`, `hlm_hedge_manager_v1.js`) |
| Monitor | `monitor_post_canonical_setup_isolation_deploy.txt` |

State backup pre-restart: checkpoint `files/state_backup/` + SHA256.

## Deployed behaviour (no new flags)

- Chart hline collection filtered by registry setup (matches SIM panel).
- Prepared preview drag: synchronous rebind; no post-drag `schedule_full_validate`.
- Drag resolution prefers `sim_drawing_id`; rejects `hlm-doge-test` drawings against `baee881d` preview.
- Narrow chart rollback on rejected drag when `drawingId` is set.
- **Does not** auto-fix polluted preview/drawings on disk.

## Recovery — plan only (Phase 3)

**No productive drawing/preview/SIM recovery executed.**

Operator approval table (post-deploy inventory):  
[`HLM_CANONICAL_SETUP_ISOLATION_PRODUCTION_RECOVERY_PLAN.md`](HLM_CANONICAL_SETUP_ISOLATION_PRODUCTION_RECOVERY_PLAN.md)

Read-only inventory JSON:  
`recovery_checkpoints/HLM_CANONICAL_SETUP_ISOLATION_DEPLOY_20261206T1215Z/files/post_deploy_readonly/recovery_inventory.json`

**Operator:** hard refresh (`hlm-canonical-setup-isolation-v1`) before acceptance drags. **No** REAL START until recovery table is signed and state is reconciled.

## References

- Candidate: `HLM_CANONICAL_SETUP_ISOLATION_MINIMAL_REVERT_CANDIDATE_READY.md`
- Audit: `HLM_DUPLICATE_PREVIEW_ACTION_LINES_REGRESSION_AUDITED.md` (`931cc728`)