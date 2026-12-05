# HLM — Simple Trading Panel + automatic LIVE sync deployed

**Status:** `HLM_SIMPLE_TRADING_PANEL_AUTOMATIC_LIVE_SYNC_DEPLOYED_READY`  
**Deploy commit:** `0e96d1d0` (includes `bcbffd34` — market-fill hedge dispatch, preview/drag import, REAL hedge-open overlay gating)  
**Prior production MainPID:** `2726355` (REAL hedge line routing + price sync)  
**Post-restart MainPID:** `2737240`  
**Branch:** `feature/ema-touch-structure-v2`

## 1. Read-only preflight — PASS

Checkpoint: `recovery_checkpoints/HLM_SIMPLE_TRADING_PANEL_DEPLOY_20261205T081107Z/`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short (exchange) | **0 / 0** |
| Open orders | **0** |
| Active REAL / pending entry sessions (disk) | **none** |
| Worker execution fault | **none** |
| Private WS | **connected** + **authenticated** |
| UNKNOWN / blockers | **[]** (`flat_ok: true`) |
| State + drawings backup | `state_backup/`, `sha/backup_sha256.json` |

Snapshot: re-read at deploy time via `hlm_bybit_readonly_v1` (`order_writes_disabled: true`).  
**Actual exchange writes during preflight/deploy:** **0**

## 2. Regression (mandatory)

Full H1 bundle + COLS simple verification + simple trading panel pytest:

```bash
cd dashboard
PATH="$PWD/.venv_test/bin:$PATH"
env -u HLM_HEDGE_EXECUTION_ENABLED \
  HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 \
  PYTHONPATH=research_charts:.. python3 -m pytest \
  … # see HLM_P1HLFH1_FULL_HEDGE_LIFECYCLE_REGRESSION_PASS.md module list \
  research_charts/tests/test_hlm_cols_v1_simple_verification_v1.py \
  research_charts/tests/test_hlm_simple_trading_panel_v1.py \
  -k "not test_selected_pytest_modules" -q
```

**Result:** **150 passed**, 5 deselected (2026-12-05 UTC).  
**Note:** Prior **2** failures were **environment-only** (inherited `HLM_HEDGE_EXECUTION_ENABLED=1`; P1HEGF harness `python3` without `clickhouse_connect`). Not product regressions.

## 3. Deployment actions

| Step | Result |
|------|--------|
| Code on disk | `0e96d1d0` (no further code edits) |
| Drop-ins | **Unchanged** — `hlm-cols-v1-native-hedge-amend.conf` (`HLM_HEDGE_STOP_NATIVE_AMEND=1`) + existing pool/HLM production stack |
| Restart | `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` |

## 4. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** · `healthy` |
| MainPID / :3000 | **2737240** (listener PID = MainPID; was **2726355**) |
| Private WS / worker | `worker_online: true`, WS **connected/authenticated**, `last_execution_fault: null` |
| `HLM_HEDGE_STOP_NATIVE_AMEND` | **1** in MainPID environ |
| Pool / batch ENV | `HISTORICAL_LMV2_BATCH_READER`, `PHASE5S_*`, `RESEARCH_PANE_GZIP_ENABLED`, `OB_V3_ON_DEMAND_ENABLE`, `HLM_CANONICAL_POOLS_ROOT` **present** (unchanged) |
| `HLM_DEV_MODE` / `HLM_LIVE_MOCK_EXECUTION` | **unset** |
| JS cache buster | `hlm-simple-trading-panel-automatic-live-sync-v1` — `research_charts.html`, `hlm_hedge_manager_v1.js`, `pane.html` (served `/static/...`) |
| Simple panel LIVE sync | `scheduleCanonicalLiveSync` in served `hlm_hedge_manager_v1.js` |
| Long Limit / Pools / Indicators | **unchanged** |

Production REAL tuple (`HLM_LIVE_USER_REAL_ARMED`, `HLM_LIVE_REAL_WRITES`, `HLM_HEDGE_EXECUTION_ENABLED`) unchanged from prior stack.

## 5. Live monitor (new baseline)

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh`  
**Post-restart capture:** `reports/live_audit_runtime_cols_v1/monitor_post_simple_trading_panel_automatic_live_sync_20261205T0817Z.log`

### Operator — next personal REAL cycle (capture)

1. **Simple panel** — LONG/SHORT/HEDGE controls; automatic `preview/prepare` + `preview/sync` after edits.  
2. **Long fill → hedge create** — WS fill / audit `hedge_dispatch` timing.  
3. **Hedge drag** — `overlay_role: hedge_open_real`, native `triggerPrice` amend, stable order id/qty.  
4. **Chart vs exchange** — trigger parity after `bcbffd34` routing/sync fixes.

**No Cursor exchange writes.**

## 6. Boundaries (unchanged)

- Partial TP amend **BLOCKED**
- Close Rest / Re-Hedge / Combined BE **disabled**
- No pool / indicator changes

## 7. References

- PASS report: `HLM_SIMPLE_TRADING_PANEL_AUTOMATIC_LIVE_SYNC_PASS.md`
- Prior deploy: `HLM_REAL_HEDGE_LINE_ROUTING_PRICE_SYNC_AND_FILL_PRIORITY_DEPLOYED_READY.md`
- Tag (code): `HLM_SIMPLE_TRADING_PANEL_AUTOMATIC_LIVE_SYNC_PASS`  
- Tag (production): `HLM_SIMPLE_TRADING_PANEL_AUTOMATIC_LIVE_SYNC_DEPLOYED_READY`