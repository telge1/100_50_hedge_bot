# Production observability systemd proposal (not installed)

**Candidate lineage:** `91baf7c4`+ observability bootstrap (wired via `research_charts/api.build_router` + autonomous worker lifecycle; `dashboard/app.py` unchanged for repository hygiene).  
**Install:** Operator deployment approval only. Do **not** apply until byte-deploy and disarmed verification complete.

## Drop-in path (proposal)

`~/.config/systemd/user/dashboard.service.d/hlm-v2-observability-v1.conf`

```ini
[Service]
Environment=HLM_OBSERVABILITY_LOG_ROOT=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/user_data/hlm_observability_v1
Environment=HLM_OBSERVABILITY_ENABLE_FILES=1
Environment=HLM_OBSERVABILITY_LEVEL=INFO
Environment=HLM_OBSERVABILITY_RETENTION_ENABLE=1
Environment=HLM_OBSERVABILITY_RETENTION_DAYS=14
```

Rotation tiers remain code defaults (`hlm_app.log` 20 MiB×5 backups; component logs 10 MiB×3).

## Unchanged

- `HLM_EXECUTION_TRACE_MODE` / `hlm_execution_trace_v1` — canonical execution audit stays primary.

## Directory

Create `user_data/hlm_observability_v1/` mode `0750` before restart.

## Verification after install

1. `systemctl --user daemon-reload` (operator)
2. Disarmed restart per `DASHBOARD_RESTART.md`
3. Confirm `reconciliation.log` and `hlm_app.log` receive `dependent_position_writes_blocked` or reconcile events during mock tick.