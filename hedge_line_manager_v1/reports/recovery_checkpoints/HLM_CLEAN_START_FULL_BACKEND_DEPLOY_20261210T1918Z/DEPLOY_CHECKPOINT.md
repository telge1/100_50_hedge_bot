# HLM clean-start full backend — controlled deploy

**Target status:** `HLM_CLEAN_START_FULL_BACKEND_VERIFIED_DEPLOYED_PERSONAL_TEST_PENDING`  
**Rollback baseline (production before restart):** `d8bd80c5` (MainPID `261612` at preflight)  
**Candidate:** `0bc51292` (`hlm-real-chart-sync-long-exit-cleanup`)

## Tags

| Tag | SHA |
|-----|-----|
| `recovery-pre-hlm-clean-start-full-backend-deploy-20261210T1918Z` | `0bc51292` (pre-restart) |
| `recovery-hlm-clean-start-full-backend-deployed-20261210T1920Z` | post-restart (fill after verify) |

Prior validation: `recovery-hlm-clean-start-worker-gen-full-backend-lifecycle-verified-20261210T2015Z` → `0bc51292`

## Ambiguity resolution (narrow)

| Topic | Result |
|-------|--------|
| Re-Hedge transport | `test_hlm_exit_order_coordination_v1` + `test_hlm_dynamic_rehedge_v1` (19) — submit/amend paths when lifecycle eligible |
| Close Rest transport | coordination tests incl. `process_automatic_close_rest_v1` with mocked `submit_close_rest_fn` |
| Scenario B re-hedge row | P1HFG post-partial tick — create transport **when** coordinator/planner arms order; absence with shadow-only defer is strategy/state-dependent, not a regression |
| Terminal closure | `test_hlm_real_be_execution_authorization_trade_closure_v1` (9) — sequential long-exit / DL007 / cleanup vs simultaneous Scenario B shortcut |
| Bybit isolation in tests | Mock `_Tg14OM` + patched OM loaders; gate bundle 33 passed; network-guard logs only on unpatched canonical fetch in some ticks — no live writes |

## Preflight (read-only)

- DOGEUSDT positions: long **0**, short **0**
- Open orders: **0**
- `DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json`: `real_session_active: false`, `pending_entry_session_active: false`, `pending_intent: null`
- Code on disk: `0bc51292` (worker-gen sync + exit-state realign present)

## Deploy

- Command: `systemctl --user restart dashboard.service`
- Flags: **unchanged** (incl. `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`, coordinator enforcement/shadow, traces FULL)
- Ports 3001/3002: untouched

## Post-deploy

See `post_deploy_verification.txt` in this directory.