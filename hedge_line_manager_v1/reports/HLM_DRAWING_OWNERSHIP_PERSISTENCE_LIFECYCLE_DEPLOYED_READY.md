# HLM — drawing ownership persistence lifecycle deployed

**Status:** `HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_DEPLOYED_READY`  
**Deploy commit:** `1929e31f` (tag `HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_FIXED`)  
**Prior MainPID:** `2802036`  
**Post-deploy MainPID:** `2813828` (deploy restart `2812786` + drawings reload restart)  
**Branch:** `feature/ema-touch-structure-v2`

## 1. Read-only preflight — PASS

Checkpoint: `recovery_checkpoints/HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_DEPLOY_20261205T1226Z/`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short (exchange) | **0 / 0** |
| Open orders | **0** |
| `real_session_active` / pending entry | **false** / **false** |
| `entry_submit_status` | **ENTRY_POSITION_FLAT_RECONCILED** |
| Inflight entry/amend | **none** |
| Worker / Private WS | **online**, connected + authenticated |
| `last_execution_fault` | **null** |
| Pre-deploy `d-6b9d95c75afa` | `owner: HLM_REAL`, stale exchange binding |
| State backup | `state_backup/`, `sha/backup_sha256.json` |

**Exchange writes during preflight/deploy:** **0**

Cached flat proof for release was not used without a fresh exchange read at preflight (still **0/0**, **0** orders).

## 2. Regression (code gate)

Ownership persistence lifecycle suite + mandatory H1 bundle on `1929e31f`: **185 passed**, 8 deselected (`HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`). See `HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_FIXED.md`.

## 3. Deployment

| Step | Result |
|------|--------|
| Code on disk | `1929e31f` (no further application code edits) |
| Drop-ins / runtime gates | **Unchanged** — `HLM_PARTIAL_TP_NATIVE_AMEND=1` preserved |
| Restart | `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` |

## 4. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| MainPID / :3000 | **2813828** (was **2802036**) |
| Extra `app.py` on :3000 | **none** (3001/3002 separate) |
| Private WS / worker | connected + authenticated, fault **null** |
| `HLM_PARTIAL_TP_NATIVE_AMEND` | **1** in MainPID environ |

### Automatic recovery `d-6b9d95c75afa` (no manual drawing edits, no Cursor test drags)

`maybe_repair_stale_real_hedge_drawings_light` after flat session + stale REAL metadata:

| Field | Before | After |
|-------|--------|-------|
| `owner` | `HLM_REAL` | **`HLM_SIM`** |
| `execution_status` | `ACTIVE` | **`DRAFT`** |
| `hlm_exchange_order_id` | present | **removed** |
| `drawing_id` | `d-6b9d95c75afa` | **unchanged** |
| `price` | `0.04501` | **`0.04501`** |

Hedge close `d-779b91ecd15c`: **HLM_SIM** @ **0.04327** — prepared mode valid.

Audit: `hlm_real_drawing_ownership_released` @ **2026-12-05T12:30:23Z**, `actual_exchange_writes: 0`.

Brief follow-up restart after disk repair so production workspace matches `drawings.json`.

## 5. Live monitor

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh`  
**Log:** `reports/live_audit_runtime_cols_v1/monitor_post_drawing_ownership_persistence_lifecycle_20261205T1228Z.log`

## 6. Boundaries (unchanged)

- Pools / indicators **unchanged**
- Execution gates **unchanged** (production `HLM_LIVE_REAL_WRITES` / arm flags as before deploy)
- No exchange writes during deploy verification

## 7. Tags

- Code: `HLM_DRAWING_OWNERSHIP_PERSISTENCE_LIFECYCLE_FIXED`
- Production: **`stable-hlm-drawing-ownership-persistence-lifecycle-deployed-ready-20261205`**

## 8. Operator spot-check

1. Hard refresh research charts once.  
2. Confirm red hedge open accepts SIM preview drag (no `invalid drawing ownership for SIM source`).  
3. Both hedge hlines draggable in prepared mode.