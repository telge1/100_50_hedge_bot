# HLM_PRODUCTION_DEPLOYMENT_PREFLIGHT_READY

**Status:** Preflight complete — **await explicit operator deployment authorization** (no deploy/restart/exchange writes performed).

| Item | Value |
|------|--------|
| **Deployment candidate** | Branch `feature/hlm-state-machine-p6`, commit **`a5e2507f`** |
| **Recovery tag (new)** | `stable-hlm-state-machine-full-trace-ready-20261207` → `a5e2507f` (pushed) |
| **Prior E2E tag (preserved)** | `stable-hlm-state-machine-e2e-verified-20261207` → `6d9a3b0c` |
| **Regression / E2E** | 394 passed; final E2E 13/13 PASS (`HLM_PRE_LIVE_FULL_TRACE_READY.md`) |

---

## 1. Current production status (read-only, 2026-12-07)

| Check | Result |
|-------|--------|
| **Service** | `dashboard.service` **active** (user systemd) |
| **MainPID** | **3285076** (owns **:3000**) |
| **Service start** | **2026-12-07 08:45:39 CET** (in-memory code from that boot) |
| **Git working tree (disk)** | **`a5e2507f`** on `feature/hlm-state-machine-p6` |
| **Effective runtime code** | **Not `a5e2507f` until restart** — trace/coordinator modules on disk modified **17:44**; commits `6d9a3b0c` / `a5e2507f` landed **after** 08:45. Last morning checkout likely **`8b932585`** lineage. |
| **Health** | `GET /api/health` → **200** |
| **Listener** | `:3000` PID **= MainPID** |
| **Orphan :3000** | **None** (second `app.py` is **:3001**, leave untouched) |
| **Exchange long/short** | **0 / 0** (authoritative REST via `hlm_deploy_flat_preflight_snapshot_v1.py`) |
| **Open + stop orders** | **0** (`Order` + `StopOrder` filters) |
| **REAL session on disk** | **`real_session_active` false** (`hlm-dogeusdt-baee881d-live` flat reconciled) |
| **Pending entry** | **false** |
| **`pending_intent`** | **Absent** on real_exec JSON files |
| **UNKNOWN reconcile** | **None** |
| **Private WS (worker status)** | **connected + authenticated**; subscriptions order/position/execution **online** |
| **`preflight_ok`** | **true** — snapshot: `recovery_checkpoints/HLM_PRODUCTION_DEPLOY_PREFLIGHT_20261207/files/exchange_readonly_snapshot.json` |

**Note:** Worker `last_event_at` / `last_ws_recv_at` **~07:59Z** while flat — acceptable with **fresh REST** flat confirmation; monitor WS after deploy.

**Session audit:** `files/hlm_session_audit.json` — preview only, no active real sessions, no pending intents.

---

## 2. E2E harness limitations vs production safety

Documented in `HLM_FINAL_E2E_FUNCTIONAL_ACCEPTANCE_PASS.md` — **mock transport**, not live exchange.

| Limitation | Masks production? |
|------------|-------------------|
| Seeded worker ledger / `inject_ws` for entry | **No** — test-only; prod uses live WS fills |
| Scenario B/A ledger vs OM mismatch | **No** — sequential scenarios in one test |
| Temporary `needs_flat_position_lifecycle_reconcile` patch | **Partial awareness** — prod uses real flat predicate; E2E does **not** prove live timing of flat release under delayed WS |
| `setup_completed` + S10 after flat release | **No logic mask** — same central snapshot rules in prod; E2E does not replace a live tear-down audit |
| 13 deselected regression tests | **No** — meta/browser tests excluded from bundle count |

**New deploy risk (not covered by E2E):** first production activation of **`HLM_TRADE_COORDINATOR_ENFORCEMENT=1`** while **`HLM_LIVE_REAL_WRITES=1`** / **`HLM_LIVE_USER_REAL_ARMED=1`** — authorized paths must match operator workflow; shadow mode logs divergences without substituting enforcement.

---

## 3. Backup verification

**Checkpoint root:**  
`hedge_line_manager_v1/reports/recovery_checkpoints/HLM_PRODUCTION_DEPLOY_PREFLIGHT_20261207/`

| Artifact | Path |
|----------|------|
| State backup (54 files) | `files/state_backup/` — drawings, HLM preview/real_exec/worker/sim, `hlm_symbol_setups.json`, systemd unit + drop-ins |
| SHA256 manifest | `files/sha/backup_sha256.json` |
| Code rollback pointer | Git tag `stable-hlm-state-machine-full-trace-ready-20261207` @ `a5e2507f` (remote); full-repo `git archive` omitted (repo size) — use `git checkout` for code restore |
| Pre-deploy MainPID env | `files/pre_deploy_mainpid_environ.txt` |
| Pool config inventory (shallow) | `files/state_backup/pool_config_inventory.txt` under `orders_hlm_dev` |

Unrelated pool runtime trees / indicators / CH pipelines were **not** bulk-copied (HLM-scoped backup only).

---

## 4. Deployment configuration (proposed delta)

**New drop-in (not installed):**  
`recovery_checkpoints/HLM_PRODUCTION_DEPLOY_PREFLIGHT_20261207/systemd_dropins_proposed/hlm-state-machine-p6-trace-enforcement.conf`

```ini
HLM_EXECUTION_TRACE_MODE=FULL
HLM_TRADE_COORDINATOR_ENFORCEMENT=1
HLM_TRADE_COORDINATOR_SHADOW=1
HLM_EXECUTION_TRACE_MAX_MB=256
HLM_EXECUTION_TRACE_RETENTION_FILES=12
HLM_EXECUTION_TRACE_QUEUE_MAX=8000
```

**Unchanged (must preserve)** — present on MainPID today:

- Pool: `POOLS_OB_DELTA_BOT_ROOT`, `HISTORICAL_LMV2_BATCH_READER`, Phase-5S / OB / gzip drop-ins
- HLM REAL arm: `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`
- Execution: `HLM_HEDGE_EXECUTION_ENABLED=1`, `HLM_PARTIAL_TP_NATIVE_AMEND=1`, `HLM_CLOSE_REST_*`, `HLM_REHEDGE_*`, `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`
- Preview/read: `HLM_LIVE_PREVIEW_ENABLED`, `HLM_PRIVATE_READ_ENABLED`, `HLM_SIM_*`, `HLM_CANONICAL_POOLS_ROOT`
- Worker: `HLM_AUTONOMOUS_WORKER_ENABLED=1`

**Disk / trace dir**

- Filesystem **73G free** on `/` (92% used) — adequate for rotated JSONL
- `user_data/hlm_execution_trace_v1/` exists, mode **0700**

---

## 5. Deployment plan (for authorized operator only)

Per `DASHBOARD_RESTART.md`, `AGENTS.md`, `dashboard-production-restart.mdc`.

### Deploy (when approved)

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
git fetch && git checkout feature/hlm-state-machine-p6 && git checkout a5e2507f

cp hedge_line_manager_v1/reports/recovery_checkpoints/HLM_PRODUCTION_DEPLOY_PREFLIGHT_20261207/systemd_dropins_proposed/hlm-state-machine-p6-trace-enforcement.conf \
  ~/.config/systemd/user/dashboard.service.d/

systemctl --user daemon-reload
systemctl --user restart dashboard.service
```

### Post-deploy verification

```bash
systemctl --user is-active dashboard.service
MAINPID=$(systemctl --user show dashboard.service -p MainPID --value)
ss -ltnp | rg ':3000'
curl -sS -o /dev/null -w 'health=%{http_code}\n' http://127.0.0.1:3000/api/health
tr '\0' '\n' < /proc/$MAINPID/environ | rg 'HLM_EXECUTION_TRACE|HLM_TRADE_COORDINATOR'
PYTHONPATH=dashboard/research_charts:dashboard ..dashboard/.venv/bin/python \
  hedge_line_manager_v1/tools/hlm_deploy_flat_preflight_snapshot_v1.py
```

- Browser: pools load on **:3000**; HLM panel spot-check
- Optional: confirm JSONL under `dashboard/research_charts/user_data/hlm_execution_trace_v1/` after a read-only action

### Rollback

```bash
rm ~/.config/systemd/user/dashboard.service.d/hlm-state-machine-p6-trace-enforcement.conf
systemctl --user daemon-reload
git checkout stable-hlm-state-machine-e2e-verified-20261207   # or last known-good prod tag
systemctl --user restart dashboard.service
# If session/drawing corruption suspected (unlikely for env-only rollback):
# restore files from recovery_checkpoints/HLM_PRODUCTION_DEPLOY_PREFLIGHT_20261207/files/state_backup/
```

**Do not** restart or alter **:3001** / **:3002** (Order Lab / dev).

---

## 6. Safety blockers / gates

| Gate | Status |
|------|--------|
| Exchange flat + no orders | **PASS** |
| No active REAL / pending / UNKNOWN | **PASS** |
| Backup + checksums | **PASS** |
| Candidate tests | **PASS** |
| Operator authorization | **PENDING** — required before deploy |
| Post-restart enforcement on armed REAL | **Acknowledge** — monitor `coordinator_write_gate` + shadow divergence in trace |

**No deployment, restart, or exchange writes were executed in this preflight.**