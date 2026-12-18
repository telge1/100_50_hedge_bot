# Runtime configuration snapshot (sanitized — flag names only)

**Production root:** `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`  
**Service:** `dashboard.service` (user systemd)  
**MainPID at preservation:** `3755558`  
**WorkingDirectory:** `.../spread_recovery_hedge_short_dev/dashboard`  
**ExecStart:** `.../spread_recovery_hedge_short_dev/.venv/bin/python app.py`

Full unit and drop-ins copied **local-only** under backup `config/systemd/`. This document lists **effective environment flag names** observed via `systemctl --user show dashboard.service` (values omitted where sensitive).

## PYTHONPATH roots (non-secret paths)

- Production project `src`, project root, `dashboard`
- External pool backtester roots (`pools+ob+delta_bot`)

## HLM / execution flags (names observed)

`HLM_SIM_ENABLED`, `HLM_CANONICAL_POOLS_ROOT`, `HLM_SIM_USER_DATA_DIR`, `HLM_CLOSE_REST_EXECUTION_ENABLED`, `HLM_CLOSE_REST_NATIVE_AMEND`, `HLM_HEDGE_STOP_NATIVE_AMEND`, `HLM_REHEDGE_EXECUTION_ENABLED`, `HLM_REHEDGE_NATIVE_AMEND`, `HLM_LIVE_PREVIEW_ENABLED`, `HLM_LIVE_V1_POLICY`, `HLM_PRIVATE_READ_ENABLED`, `HLM_COOPERATIVE_YIELD_ENABLED`, `HLM_AUTONOMOUS_WORKER_ENABLED`, `HLM_AUTONOMOUS_OBSERVE_ONLY`, `HLM_HEDGE_EXECUTION_ENABLED`, `HLM_HEDGE_EXECUTION_SCOPE`, `HLM_PARTIAL_TP_NATIVE_AMEND`, `HLM_EXECUTION_TRACE_MODE`, `HLM_TRADE_COORDINATOR_ENFORCEMENT`, `HLM_TRADE_COORDINATOR_SHADOW`, `HLM_EXECUTION_TRACE_MAX_MB`, `HLM_EXECUTION_TRACE_RETENTION_FILES`, `HLM_EXECUTION_TRACE_QUEUE_MAX`, `HLM_OBSERVABILITY_LOG_ROOT`, `HLM_OBSERVABILITY_ENABLE_FILES`, `HLM_OBSERVABILITY_LEVEL`, `HLM_OBSERVABILITY_RETENTION_ENABLE`, `HLM_OBSERVABILITY_RETENTION_DAYS`, `HLM_V2_BYBIT_REST_PORT`, `HLM_LIVE_REAL_WRITES`, `HLM_LIVE_USER_REAL_ARMED`, `HLM_LIVE_REAL_EXEC_DATA_DIR`, `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION`

## Research / pool loader flags (names observed)

`HISTORICAL_LMV2_BATCH_READER`, `PHASE5S_COMPACT_BATCH_LOADER`, `RESEARCH_PANE_GZIP_ENABLED`, `PHASE5S_MEMBER_PREFILL_REUSE_ENABLED`, `PHASE5S_MEMBER_PREFILL_LOW_COPY_ENABLED`, `PHASE5S_BATCH_PREFILL_DIRECT_LOOKUP`, `OB_V3_ON_DEMAND_ENABLE`, `POOLS_OB_DELTA_BOT_ROOT`

## Recovery posture note

Functional recovery documentation assumes **DISARMED** REAL flags unless operator explicitly re-arms after independent exchange verification. Current preservation records **armed** production as observed — restoration must not blindly copy REAL arming without separate approval.