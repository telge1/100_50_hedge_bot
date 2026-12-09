# HLM final pre-deployment recovery inventory

**Recovery tag:** `HLM_SEPARATION_FINAL_PRE_DEPLOYMENT_RECOVERY_VERIFIED` (applied at scoped checkpoint commit after `42ead4d9`).

## Deployment candidate

- Git commit: see tag `^{commit}` (tests + evidence + reports only; **no production `.py` / static JS changes** after `42ead4d9`).

## Production rollback source

- **Running process baseline (pre-restart):** `adc55b7` — service `dashboard.service` started 2026-12-08 ~13:03 CET.
- **Rollback code:** `git checkout adc55b7` for deployed tree + `systemctl --user restart dashboard.service` only after operator decision.
- **State rollback:** tar backup of `user_data` HLM paths (see below); **after REAL exchange activity** reconcile against live exchange — do not blind-restore stale `position_authority` JSON.

## Canonical restart

```bash
systemctl --user daemon-reload   # only if unit/drop-ins changed
systemctl --user restart dashboard.service
```

Post-check: MainPID owns `:3000`, `/api/health` 200, pools browser spot-check. Do **not** stop **3001** / **3002**.

Refs: `DASHBOARD_RESTART.md`, `AGENTS.md`, `.cursor/rules/dashboard-production-restart.mdc`.

## systemd drop-ins (`~/.config/systemd/user/dashboard.service.d/`)

- `hlm-live-p7-production.conf` — HLM LIVE / REAL arm flags
- `hlm-state-machine-p6-trace-enforcement.conf` — coordinator + `HLM_EXECUTION_TRACE_MODE=FULL`
- `hlm-p1hfl-real-initial-hedge-execution.conf`
- `hlm-partial-tp-native-amend.conf`, `hlm-close-rest-native-amend.conf`, `hlm-cols-v1-native-hedge-amend.conf`, `hlm-dynamic-rehedge.conf`
- Pool/MC: `mc4l-c-compact-batch.conf`, `mc4o-2-pane-gzip.conf`, `mc4r-c2-prefill-reuse.conf`, `mc4s-c2-low-copy.conf`, `mc5j-direct-lookup.conf`, `ob-live-03-on-demand.conf`

## Runtime configuration (production :3000 sample)

- `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`, `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`, `HLM_EXECUTION_TRACE_MODE=FULL`
- `HLM_SIM_USER_DATA_DIR=.../dashboard/research_charts/user_data/hlm_sim_prod_v1`
- `HLM_CANONICAL_POOLS_ROOT=.../orders_hlm_dev`
- `POOLS_OB_DELTA_BOT_ROOT`, Phase-5S batch/prefill flags (see drop-ins)
- **Must not set on :3000:** `HLM_E2E_*`, `HLM_DEV_MODE`, `HLM_LIVE_MOCK_EXECUTION`

## Persistent HLM data (backup before deploy)

- `dashboard/research_charts/user_data/hlm_live_real_exec_v1/`
- `dashboard/research_charts/user_data/hlm_sim_prod_v1/`
- `dashboard/research_charts/user_data/drawings.json`
- `dashboard/research_charts/user_data/hlm_*.json`, `research_overlay_flags.json`
- `~/.config/systemd/user/dashboard.service` + `dashboard.service.d/`

## Pool / multicoin

- Frozen pool application baseline per `AGENTS.md` / tag `stable-pool-runtime-browser-verified-20261202` (`5af36a0c`); no pool load-path changes in this checkpoint.

## Frontend cache

- Template query: `research_charts.js?v=hlm-canonical-chart-lines-20261208` in `dashboard/templates/research_charts.html`
- TRP `chart.js` via static path under `dashboard/static/research_trp/` (no separate v= in template; restart + hard refresh after deploy)

## Harness isolation

- E2E harness/scripts not mounted on production `api.py`; `/api/research/e2e/*` returns 404 on :3000.