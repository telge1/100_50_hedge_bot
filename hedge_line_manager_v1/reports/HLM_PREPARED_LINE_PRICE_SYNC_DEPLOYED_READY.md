# HLM — Prepared line price sync deployed

**Status:** `HLM_PREPARED_LINE_PRICE_SYNC_DEPLOYED_READY`  
**Deploy commit:** `74acc17f` (includes UI HTML nesting fix + prepared open/TP/limit sync)  
**Feature stack:** `0e96d1d0` simple panel · `bcbffd34` market/hedge fixes  
**Prior production MainPID:** `2737240` (simple trading panel deploy `089d533f`)  
**Post-restart MainPID:** `2744106`  
**Branch:** `feature/ema-touch-structure-v2`

## 1. Read-only preflight — PASS

Checkpoint: `recovery_checkpoints/HLM_PREPARED_LINE_PRICE_SYNC_DEPLOY_20261205T083509Z/`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short (exchange) | **0 / 0** |
| Open orders | **0** |
| Active REAL / pending entry sessions (disk) | **none** |
| Worker execution fault | **none** |
| Private WS | **connected** + **authenticated** |
| UNKNOWN / blockers | **[]** (`flat_ok: true`) |
| State + drawings backup | `state_backup/`, `sha/backup_sha256.json` |

Snapshot: `files/exchange_readonly_snapshot.json`  
**Actual exchange writes during preflight/deploy:** **0**

## 2. Regression (mandatory)

Full H1 bundle + COLS + simple panel + prepared line sync + panel UI guard:

**Result:** **159 passed**, 5 deselected (2026-12-05 UTC).  
Env: `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, `HLM_HEDGE_EXECUTION_ENABLED` unset, venv `python3` on `PATH`.

## 3. Deployment actions

| Step | Result |
|------|--------|
| Code on disk | `74acc17f` (no further code edits) |
| Drop-ins | **Unchanged** — native amend + existing pool/HLM production stack |
| Restart | `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` |

## 4. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** · `healthy` |
| MainPID / :3000 | **2744106** (was **2737240**) |
| Private WS / worker | `worker_online: true`, WS **connected/authenticated**, `last_execution_fault: null` |
| `HLM_HEDGE_STOP_NATIVE_AMEND` | **1** |
| Pool / batch ENV | **unchanged** (`HISTORICAL_LMV2_BATCH_READER`, `HLM_CANONICAL_POOLS_ROOT`, …) |
| Cache buster | **`hlm-prepared-line-price-sync-v1`** — served `hlm_hedge_manager_v1.js`, `research_charts.js`; template `research_charts.html` |
| Prepared open path | `hasRealHedgeOrderBound` gated on `__HLM_REAL_SESSION_ACTIVE` in served JS |
| HTML nesting | invalid `</motion.div>` **removed** (panel UI regression fix) |

## 5. Live monitor (new baseline)

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh`  
**Post-restart capture:** `reports/live_audit_runtime_cols_v1/monitor_post_prepared_line_price_sync_20261205T0836Z.log`

### Operator — prepared cycle (personal browser)

1. **Red hedge open** — 3 drags: chart = box = preview after sync chip green.  
2. **Orange hedge TP** — same.  
3. **Green limit** — entry field shows prepared limit; no false **REPLACING** when flat.  
4. **Reload** — prices persist.

**No Cursor exchange writes.**

## 6. Boundaries (unchanged)

- Partial TP amend **BLOCKED**
- Close Rest / Re-Hedge / Combined BE **disabled**
- Pools / indicators **unchanged**

## 7. References

- `HLM_PREPARED_LINE_PRICE_SYNC_BROWSER_VERIFIED.md`
- `HLM_SIMPLE_TRADING_PANEL_PRODUCTION_UI_REGRESSION_FIXED.md`
- Tag (verification): `HLM_PREPARED_LINE_PRICE_SYNC_BROWSER_VERIFIED`  
- Tag (production): `HLM_PREPARED_LINE_PRICE_SYNC_DEPLOYED_READY`