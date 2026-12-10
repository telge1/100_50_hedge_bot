# Production configuration reference (read-only snapshot)

**MainPID at freeze:** `275824`  
**Source revision:** `0bc51292`  
**Branch:** `hlm-real-chart-sync-long-exit-cleanup`

## HLM runtime flags (present on :3000)

- `HLM_LIVE_REAL_WRITES=1`
- `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_LIVE_PREVIEW_ENABLED=1`, `HLM_LIVE_V1_POLICY=1`
- `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`, `HLM_TRADE_COORDINATOR_SHADOW=1`
- `HLM_EXECUTION_TRACE_MODE=FULL`
- `HLM_AUTONOMOUS_WORKER_ENABLED=1`, `HLM_AUTONOMOUS_OBSERVE_ONLY=0`
- `HLM_HEDGE_EXECUTION_ENABLED=1`, scope `initial_p1hfg`
- Native amend: `HLM_HEDGE_STOP_NATIVE_AMEND`, `HLM_PARTIAL_TP_NATIVE_AMEND`, `HLM_REHEDGE_NATIVE_AMEND`, `HLM_CLOSE_REST_NATIVE_AMEND`
- Execution: `HLM_CLOSE_REST_EXECUTION_ENABLED=1`, `HLM_REHEDGE_EXECUTION_ENABLED=1`
- Data: `HLM_SIM_USER_DATA_DIR=.../hlm_sim_prod_v1`, `HLM_CANONICAL_POOLS_ROOT=/home/telgenbuescher/projects/orders_hlm_dev`

**Unset (required):** `HLM_DEV_MODE`, `HLM_LIVE_MOCK_EXECUTION`

## Pool (unchanged)

See [DASHBOARD_RESTART.md](../../../../DASHBOARD_RESTART.md) and pool freeze tag `stable-pool-runtime-browser-verified-20261202`.