# HLM P1HFK — deployed, hedge execution disabled

**Tag:** `HLM_P1HFK_HEDGE_DEPLOYED_EXECUTION_DISABLED_READY`  
**Prior:** `HLM_P1HFJ_ORDER_LAB_EVIDENCE_CONSOLIDATED_AND_HEDGE_INTEGRATION_READY` @ `15dd0f20`  
**Order Lab:** `054dda2` · local tag `ORDER_LAB_P1HFK_REAL_VERIFICATION_MATRIX_054dda2` · bundle in this folder  

## Regression

**118 passed** (2026-12-04) — see `HLM_P1HFK_HEDGE_DEPLOYED_EXECUTION_DISABLED_READY.md`

## Deploy

`systemctl --user restart dashboard.service` after HLM push.

## Post-check template

Fill after restart:

| Check | Value |
|-------|-------|
| HLM commit | |
| `/api/health` | |
| MainPID | |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | 1 |
| `HLM_HEDGE_EXECUTION_ENABLED` | unset/0 |
| Ports 3001/3002/3003 | |