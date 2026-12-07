# HLM_STATE_MACHINE_PRODUCTION_DEPLOYED_REAL_TEST_READY

**Status:** Production deploy **complete** — operator may initiate first REAL test manually.  
**Deploy time:** 2026-12-07 ~17:56 CET  
**No automated REAL orders** were placed during deploy.

---

## Deployment summary

| Item | Value |
|------|--------|
| **Previous MainPID** | **3285076** (started 08:45 CET, pre-trace runtime) |
| **New MainPID** | **3415377** |
| **Deployed commit** | **`a5e2507f50d131c2b7ae95bbd656482fd4c85727`** |
| **Recovery tag (candidate)** | `stable-hlm-state-machine-full-trace-ready-20261207` → `a5e2507f` |
| **Production rollback baseline** | **`8b932585`** — tag `stable-hlm-hedge-price-isolation-deployed-ready-20261207` (**preserved**) |
| **E2E tag (not prod baseline)** | `stable-hlm-state-machine-e2e-verified-20261207` → `6d9a3b0c` |

---

## Pre-deploy safety (repeated immediately before restart)

| Check | Result |
|-------|--------|
| Long / short | **0 / 0** |
| Open + conditional orders | **0** |
| Active REAL session | **false** |
| Pending entry / `pending_intent` | **none** |
| UNKNOWN reconcile | **none** |
| Backup checksums | **54** files — `HLM_PRODUCTION_DEPLOY_PREFLIGHT_20261207/files/sha/backup_sha256.json` |
| `preflight_ok` | **true** |

---

## Activated environment (new drop-in)

File: `~/.config/systemd/user/dashboard.service.d/hlm-state-machine-p6-trace-enforcement.conf`

| Variable | Value |
|----------|--------|
| `HLM_EXECUTION_TRACE_MODE` | **FULL** |
| `HLM_TRADE_COORDINATOR_ENFORCEMENT` | **1** |
| `HLM_TRADE_COORDINATOR_SHADOW` | **1** |
| `HLM_EXECUTION_TRACE_MAX_MB` | **256** |
| `HLM_EXECUTION_TRACE_RETENTION_FILES` | **12** |
| `HLM_EXECUTION_TRACE_QUEUE_MAX` | **8000** |

**Preserved** on MainPID: `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`, hedge / partial TP / close-rest / rehedge execution flags, `HLM_PRIVATE_READ_ENABLED`, pool stack (`POOLS_OB_DELTA_BOT_ROOT`, `HISTORICAL_LMV2_BATCH_READER`, Phase-5S, `OB_V3_ON_DEMAND_ENABLE`, `RESEARCH_PANE_GZIP_ENABLED`), `HLM_CANONICAL_POOLS_ROOT`, sim dirs.

**Not touched:** `:3001` / `:3002` listeners (Order Lab / dev).

---

## Post-deployment verification

| Check | Result |
|-------|--------|
| `systemctl --user is-active dashboard.service` | **active** |
| `:3000` listener PID | **3415377** (= MainPID) |
| `/api/health` | **200** (`status: healthy`) |
| Git tree at deploy commit | **`a5e2507f`** |
| Worker online + private WS | **connected, authenticated** |
| Autonomous worker | **running** (`active_sessions: 0`) |
| Position Authority | **operational** — `CONFIRMED_FLAT` / `CONFIRMED_FLAT`, `freshness: fresh` (REST reconcile ingest) |
| Coordinator enforcement / shadow | **ON** / **ON** (env + runtime helpers) |
| Execution trace | **FULL**; dir **writable**; queue **0/8000**, no drops at boot |
| Exchange post-restart | **0/0**, **0** orders; `preflight_ok: **true**`; `actual_exchange_writes: **0**` |

### FULL trace location

```
/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/user_data/hlm_execution_trace_v1/
```

Pattern: `{SYMBOL}_{live_setup_id}_e2e_execution_trace.jsonl`  
Metrics: `trace_metrics_snapshot()` — `mode: FULL`, `max_queue: 8000`.

Post-deploy snapshot: `recovery_checkpoints/HLM_STATE_MACHINE_P6_PRODUCTION_DEPLOY_20261207/files/exchange_readonly_snapshot_post.json`

---

## Rollback instructions

1. Remove trace/enforcement drop-in:
   ```bash
   rm ~/.config/systemd/user/dashboard.service.d/hlm-state-machine-p6-trace-enforcement.conf
   systemctl --user daemon-reload
   ```
2. Restore **production** code (not E2E-only tag):
   ```bash
   cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
   git checkout stable-hlm-hedge-price-isolation-deployed-ready-20261207   # 8b932585
   ```
3. Restart:
   ```bash
   systemctl --user restart dashboard.service
   ```
4. Re-verify flat / no orders via `hedge_line_manager_v1/tools/hlm_deploy_flat_preflight_snapshot_v1.py`.
5. Session/drawing restore (only if needed):  
   `recovery_checkpoints/HLM_PRODUCTION_DEPLOY_PREFLIGHT_20261207/files/state_backup/`

---

## Operator note

First REAL test is **operator-initiated only**. Monitor JSONL for `coordinator_write_gate`, `pending_intent_transition`, and order confirmation events under FULL trace.