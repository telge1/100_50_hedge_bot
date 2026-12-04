# HLM P1HFL — REAL initial hedge execution armed

**Tag:** `HLM_P1HFL_REAL_INITIAL_HEDGE_EXECUTION_ARMED_READY`  
**Prior:** `HLM_P1HFK_HEDGE_DEPLOYED_EXECUTION_DISABLED_READY`

## Preflight (read-only)

- Positions flat · open orders 0 · no active/pending session · guard `{}`
- State backup in `state_backup/`

## Runtime (post-restart)

| Variable | Value |
|----------|-------|
| MainPID | 2542172 |
| `HLM_HEDGE_EXECUTION_ENABLED` | 1 |
| `HLM_HEDGE_EXECUTION_SCOPE` | initial_p1hfg |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | 0 |
| `HLM_LIVE_USER_REAL_ARMED` | 1 |
| `/api/health` | 200 |

## Drop-in

`~/.config/systemd/user/dashboard.service.d/hlm-p1hfl-real-initial-hedge-execution.conf`

## Operator

Personal REAL START only — monitor: `hedge_line_manager_v1/tools/hlm_p1hfl_live_hedge_audit_monitor.sh`

## Tests

`test_hlm_p1hfl_hedge_execution_scope_v1.py` + hedge bundle 31 passed (scope change set).