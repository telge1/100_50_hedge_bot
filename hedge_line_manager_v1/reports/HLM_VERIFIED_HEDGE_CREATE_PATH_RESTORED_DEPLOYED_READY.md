# HLM — verified hedge create path restored (production)

**Status:** `HLM_VERIFIED_HEDGE_CREATE_PATH_RESTORED_DEPLOYED_READY`  
**Deploy commits:** `c3740788` (restore reconcile before hedge prep) + `6a09bf47` (no `limit_price` as Last/Mark substitute)  
**Prior MainPID:** `2775728` (`abf2f238`)  
**Post-restart MainPID:** `2790180`  
**Branch:** `feature/ema-touch-structure-v2`

## 1. Safety review — limit_price vs trigger guard — PASS (corrected)

**Finding:** Initial restore (`c3740788`) briefly copied `strategy.limit_price` into `exchange_snapshot_ref`, which `prepare_line_order` could treat as Last and bypass live ticker for trigger checks.

**Fix (`6a09bf47`):** `reconcile_exchange_snapshot` updates **position qty / variant only** — no `limit_price`, no stale ref Last/Mark injection.

**Proof (production path):**

| Step | Module | Behavior |
|------|--------|----------|
| Reconcile | `hlm_live_real_session_v1.reconcile_exchange_snapshot` | `_positions_to_snapshot_body` → long/short qty only |
| Hedge prep | `hlm_live_conditional_prepare_v1.prepare_line_order` | `fetch_live_price_snapshot` + `trigger_block_for_last_price` → `fresh_last_price()` with `REAL_CR_LAST_PRICE_MAX_AGE_SEC` (2s) when REAL armed |
| Entry limit | `strategy.limit_price` | Planning / entry lines only — not used as exchange Last for hedge trigger validation after reconcile |

**Tests:** `test_reconcile_snapshot_never_injects_strategy_limit_as_last_price`, `test_hedge_prepare_trigger_guard_uses_live_fetch_when_snap_has_no_last`.

## 2. Read-only preflight — PASS

Checkpoint: `recovery_checkpoints/HLM_VERIFIED_HEDGE_CREATE_PATH_DEPLOY_20261205T1109Z/`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short (exchange) | **0 / 0** |
| Open orders | **0** |
| `real_session_active` / pending entry | **false / false** |
| `entry_submit_status` | **ENTRY_POSITION_FLAT_RECONCILED** |
| Inflight entry/amend/cancel | **false** |
| Worker / Private WS | **online**, connected + authenticated |
| `execution_fault` | **null** |
| State + drawings backup | `state_backup/`, `sha/backup_sha256.json` |

**Exchange writes during preflight/deploy:** **0**

## 3. Regression

Full H1 hedge lifecycle bundle + verified path + partial TP candidate tests + panel/COLS/ownership:

**Result:** **160 passed**, 8 deselected (2026-12-05 UTC).  
Env: `HLM_AUDIT_READ_ONLY=1`, `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`.

Log: `recovery_checkpoints/HLM_VERIFIED_HEDGE_CREATE_PATH_DEPLOY_20261205T1109Z/files/regression_summary.txt`

## 4. Deployment

| Step | Result |
|------|--------|
| Code on disk | `6a09bf47` |
| systemd drop-ins | **Unchanged** |
| Restart | `systemctl --user restart dashboard.service` per `DASHBOARD_RESTART.md` |

## 5. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| MainPID / :3000 | **2790180** (was **2775728**) |
| Private WS | connected + authenticated |
| Autonomous worker | **running** |
| Extra `app.py` on :3000 | **none** (listener PID = MainPID) |
| HLM env | pre/post **identical** (`hlm_env_diff.txt` empty) |

### Runtime gates (preserved)

Production drop-ins unchanged: `HLM_HEDGE_EXECUTION_ENABLED=1`, `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg`, `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`, `HLM_AUTONOMOUS_WORKER_ENABLED=1`, `HLM_HEDGE_STOP_NATIVE_AMEND=1`.  
**Partial TP native amend:** remains **OFF** (flag unset). Close Rest / Re-Hedge / Combined BE off. `HLM_DEV_MODE` / `HLM_LIVE_MOCK_EXECUTION` unset.

## 6. Live monitor

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh`  
**Log:** `reports/live_audit_runtime_cols_v1/monitor_post_verified_hedge_create_path_deploy_20261205T1109Z.log`  
**Status:** `reports/live_audit_runtime_cols_v1/LIVE_AUDIT_MONITOR_STATUS.md`

On the **next personal REAL limit-fill cycle**, verify:

- `position_read_end` present, **no** `position_read_skipped`
- `line_submit` + **1** hedge conditional create
- `order_map` bind for hedge ref
- No `HEDGE_REJECTED` / `no_confirmed_long` with confirmed long on exchange

## 7. Tags

- Prior production (regression): `stable-hlm-fast-hedge-dispatch-immediate-order-binding-deployed-20261205`
- Baseline REAL hedge create: `stable-hlm-real-hedge-create-amend-partial-tp-create-verified-20261205`
- **This deploy:** `stable-hlm-verified-hedge-create-path-restored-deployed-20261205`