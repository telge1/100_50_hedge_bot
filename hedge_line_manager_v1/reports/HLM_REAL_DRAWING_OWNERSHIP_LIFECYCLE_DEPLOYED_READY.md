# HLM — REAL drawing ownership lifecycle deployed

**Status:** `HLM_REAL_DRAWING_OWNERSHIP_LIFECYCLE_DEPLOYED_READY`  
**Deploy commit:** `5d9492da` (tag `HLM_REAL_DRAWING_OWNERSHIP_LIFECYCLE_FIXED`)  
**Prior MainPID:** `2744106`  
**Post-restart MainPID:** `2756339`  
**Branch:** `feature/ema-touch-structure-v2`

## 1. Read-only preflight — PASS

Checkpoint: `recovery_checkpoints/HLM_REAL_DRAWING_OWNERSHIP_DEPLOY_20261205T092215Z/`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short (exchange) | **0 / 0** |
| Open orders | **0** |
| `real_session_active` / `order_map` | **false / {}** |
| Inflight entry/amend | **none** |
| Worker / Private WS | **online**, **connected + authenticated** |
| `last_execution_fault` | **null** |
| Pre-deploy `d-6b9d95c75afa` | `owner: HLM_REAL`, stale `hlm_exchange_order_id` |
| State backup | `state_backup/`, `sha/backup_sha256.json` |

**Exchange writes during preflight/deploy:** **0**

## 2. Regression (mandatory)

Ownership lifecycle + flat reconcile + prepared sync + panel UI + simple panel + COLS verification + overlay exclusivity:

**Result:** **29 passed** (2026-12-05 UTC).  
Env: `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`.

Browser E2E (pre-deploy): `hlm_real_drawing_ownership_browser_e2e.mjs` — `pass: true`.

## 3. Deployment

| Step | Result |
|------|--------|
| Code on disk | `5d9492da` (no further code edits) |
| Drop-ins | **Unchanged** |
| Restart | `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` |

## 4. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** · healthy |
| MainPID / :3000 | **2756339** (was **2744106**) |
| Private WS / worker | **connected/authenticated**, fault **null** |
| Cache buster | **`hlm-prepared-line-price-sync-v1`** (`research_charts.js` **200**) |
| Single `app.py` | PID **2756339** only |

### Automatic recovery `d-6b9d95c75afa` (no manual drawing edits)

Triggered via `live_real_state` (`stale_real_drawing_repair`):

| Field | Before | After |
|-------|--------|-------|
| `owner` | `HLM_REAL` | **`HLM_SIM`** |
| `execution_status` | `ACTIVE` | **`DRAFT`** |
| `hlm_exchange_order_id` | present | **removed** |
| `drawing_id` | `d-6b9d95c75afa` | **unchanged** |
| `price` | `0.04557` | **`0.04557`** |

Post-repair `live_drag` (read-only validation): **ok** — preview `hedge_open_50` accepts SIM source.

### Prepared limit

`live_get` → `strategy.limit_price`: **`0.04591`** (from SIM-lab `pending_entry`, not UI placeholder).

### `preview/drag` errors

Validation handler returns **HTTP 400** (not 500) for `HlmHedgeValidationError` — verified on deployed code path.

## 5. Live monitor

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh`  
**Log:** `reports/live_audit_runtime_cols_v1/monitor_post_real_drawing_ownership_20261205T0922Z.log`  
**Status file:** `reports/live_audit_runtime_cols_v1/LIVE_AUDIT_MONITOR_STATUS.md`

### Operator spot-check (personal browser)

1. Reload research charts (hard refresh once).  
2. **Red hedge open** drag — chart ↔ box ↔ preview.  
3. Confirm sync chip after drag.  
4. **Limit field** shows **0.04591** after preview load.

## 6. Boundaries (unchanged)

- Pools / indicators **unchanged**
- Execution gates **unchanged**
- No exchange writes during deploy verification

## 7. Tags

- Code: `HLM_REAL_DRAWING_OWNERSHIP_LIFECYCLE_FIXED`  
- Production: **`HLM_REAL_DRAWING_OWNERSHIP_LIFECYCLE_DEPLOYED_READY`**