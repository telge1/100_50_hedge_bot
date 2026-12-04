# HLM P1HFK — deployed, hedge execution disabled

**Tag:** `HLM_P1HFK_HEDGE_DEPLOYED_EXECUTION_DISABLED_READY`  
**Prior:** `HLM_P1HFJ_ORDER_LAB_EVIDENCE_CONSOLIDATED_AND_HEDGE_INTEGRATION_READY` @ `15dd0f20`  
**Order Lab:** `054dda2` · local tag `ORDER_LAB_P1HFK_REAL_VERIFICATION_MATRIX_054dda2` · bundle in this folder  

## Regression

**118 passed** (2026-12-04) — see `HLM_P1HFK_HEDGE_DEPLOYED_EXECUTION_DISABLED_READY.md`

## Deploy

`systemctl --user restart dashboard.service` after HLM push.

## Post-check (2026-12-04 deploy)

| Check | Value |
|-------|-------|
| HLM commit | `8c851b42` |
| Tag | `HLM_P1HFK_HEDGE_DEPLOYED_EXECUTION_DISABLED_READY` |
| `/api/health` | **200** · `status: healthy` |
| MainPID | **2540884** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** (drop-in) |
| `HLM_AUTONOMOUS_WORKER_ENABLED` | **1** |
| `HLM_HEDGE_EXECUTION_ENABLED` | **unset** (off) |
| `HLM_LIVE_USER_REAL_ARMED` | **1** (entry arming unchanged) |
| Ports 3001/3002/3003 | listen **127.0.0.1** (PIDs 1554351, 1629228, 2320855) |
| Order Lab GitHub | **pending** `gh auth login` → create `telge1/bybit_order_execution_lab` (user confirmed) |