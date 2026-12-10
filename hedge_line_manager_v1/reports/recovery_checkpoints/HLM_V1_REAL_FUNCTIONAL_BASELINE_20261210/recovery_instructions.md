# Recovery instructions

## Functional code rollback

1. Reconcile **live** Bybit positions and open orders with operator (never blind rollback during an active hedge).
2. Checkout frozen baseline: `git checkout HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` (annotated tag → `0bc51292`).
3. Deploy only with explicit operator authorization: `systemctl --user restart dashboard.service` per [DASHBOARD_RESTART.md](../../../../DASHBOARD_RESTART.md).
4. Verify MainPID, `/api/health` 200, pool env, HLM flags unchanged unless operator directs.

## Do **not**

- Restore `hlm_live_real_exec_v1/*_real_exec.json` or session archives from checkpoint (stale trade state).
- Force-push or move tag `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210`.
- Commit credentials, API keys, or full sensitive audit exports to git.

## Configuration reference

Production HLM flags documented in [SANITIZED_EXECUTION_EVIDENCE.md](./SANITIZED_EXECUTION_EVIDENCE.md) parent deploy checkpoint and `DEPLOY_CHECKPOINT.md` under `HLM_CLEAN_START_FULL_BACKEND_DEPLOY_20261210T1918Z/`.

Systemd drop-ins: `~/.config/systemd/user/dashboard.service.d/` (HLM live production conf).