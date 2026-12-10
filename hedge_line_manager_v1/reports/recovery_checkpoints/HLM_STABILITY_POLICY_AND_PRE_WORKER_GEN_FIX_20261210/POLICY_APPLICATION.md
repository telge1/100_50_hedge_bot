# HLM stability policy application + pre worker-gen-fix baseline

**UTC:** 2026-12-10T19:05Z  
**Task:** Mandatory stability/git backup policy + ongoing clean-start worker `trade_generation` sync fix (no deploy).

## Deployed production (unchanged)

| Field | Value |
|-------|-------|
| Commit | `d8bd80c50da5d7de9f51916e4008fcf3aa53a99c` |
| MainPID audit | `261612` (:3000) |
| Rollback for clean-start deploy | `7be44cb59e3bcb74ec0cad897fcf9981a4c2c982` |

## Last personally verified baseline (reference)

- Pool: tag `stable-pool-runtime-browser-verified-20261202`
- Clean-start + order identity deploy: **personal REAL test pending** — see `HLM_REAL_CLEAN_START_AND_ORDER_IDENTITY_FIX_DEPLOY_20261210T183408Z`
- RCA for tg14 regression: `research/hlm_real/HLM_REAL_POST_CLEAN_START_MULTIPLE_REGRESSION_ROOT_CAUSE_20261210.md`

## Recovery tags (this session)

| Tag | Points to | Purpose |
|-----|-----------|---------|
| `recovery-pre-hlm-clean-start-worker-gen-sync-20261210T1905Z` | `d8bd80c5` | Production HEAD immediately before worker-gen sync fix lands |

## Authorized remote

- `origin` → `git@github.com:telge1/100_50_hedge_bot.git`

## In-flight correction (local, not deployed)

- Sync worker `recorded_trade_generation` on automatic clean start (`synchronize_worker_trade_generation_for_new_entry`).
- Backend lifecycle tests: `test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py`
- Target milestone: `HLM_CLEAN_START_WORKER_GENERATION_FIX_FULL_BACKEND_LIFECYCLE_VERIFIED`

## Recovery procedure

1. Code: `git checkout recovery-pre-hlm-clean-start-worker-gen-sync-20261210T1905Z` (or `d8bd80c5`).
2. Production: `systemctl --user restart dashboard.service` only after operator authorization; verify per `DASHBOARD_RESTART.md`.
3. Exchange: reconcile positions/orders before any rollback-driven REAL activity.

## Remote verification

Recorded after push in agent report (commit SHAs + `git ls-remote` for tags).