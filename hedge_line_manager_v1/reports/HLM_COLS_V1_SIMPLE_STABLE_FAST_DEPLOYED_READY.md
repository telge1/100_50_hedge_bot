# COLS V1 — SIMPLE STABLE FAST deployed

**Status:** `HLM_COLS_V1_SIMPLE_STABLE_FAST_DEPLOYED_READY`  
**Candidate:** `09231668` (accepted)  
**Production branch:** `feature/ema-touch-structure-v2` @ `09231668` (fast-forward from `faafc009`)  
**Prior production code:** `66e6f552` (P1HFL-I)  
**Tag:** `HLM_COLS_V1_SIMPLE_STABLE_FAST_DEPLOYED_READY`

## 1. Read-only preflight — PASS

Checkpoint: `recovery_checkpoints/HLM_COLS_V1_DEPLOY_20261204/`

| Check | Result |
|-------|--------|
| DOGEUSDT long / short | **0 / 0** |
| Open orders / conditionals | **0 / 0** |
| `real_session_active` | **false** (all sessions) |
| Entry amend/cancel inflight | **none** |
| Worker execution fault | **none** |
| UNKNOWN setup status | **none** |
| State + drawings backup | `state_backup/`, `sha/backup_sha256.json` (43 files) |

## 2. Native amend safety gates (verified before flag=1)

| Gate | Evidence |
|------|----------|
| No auto CR after native failure | `hlm_live_hedge_native_trigger_amend_v1.py` → `no_cr_fallback: True`; native path does not call `run_hedge_line_cancel_replace_safe` |
| Flag routes native vs legacy only | `live_real_hedge_stop_amend` → `execute_hedge_line_native_trigger_amend` when `HLM_HEDGE_STOP_NATIVE_AMEND=1` |
| Partial TP amend | **BLOCKED** — `real_partial_tp_amend_blocked_no_safe_path` in `hlm_live_real_session_v1.py` |
| P1HFL-I ambiguous ACK / emergency | Unchanged on branch (still in tree from `c6e681e5` ancestry) |
| Scope | `HLM_HEDGE_EXECUTION_SCOPE=initial_p1hfg` (drop-in unchanged) |

If any of the above were missing, deploy would have **stopped** before restart.

## 3. Production integration

| Item | Value |
|------|--------|
| Integration | Fast-forward `feature/ema-touch-structure-v2` → `09231668` only (COLS candidate commits) |
| Native amend ENV | `~/.config/systemd/user/dashboard.service.d/hlm-cols-v1-native-hedge-amend.conf` → `HLM_HEDGE_STOP_NATIVE_AMEND=1` |
| Restart | `systemctl --user daemon-reload && systemctl --user restart dashboard.service` |

## 4. Post-deploy verification — PASS

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** · `healthy` |
| MainPID / :3000 | **2613343** (listener PID = MainPID) |
| Private WS | `connected` + `authenticated` (`status.json`) |
| Worker | `worker_online: true`, `last_execution_fault: null` |
| Native amend flag | `HLM_HEDGE_STOP_NATIVE_AMEND=1` in MainPID environ |
| `HLM_DEV_MODE` | **unset** |
| JS cache buster | `hlm-cols-v1-chart-order-lines-v1` on `research_charts.html`, `hlm_hedge_manager_v1.js`, `pane.html` |
| REAL Long Limit | `execute_main_entry_limit_amend` unchanged; no edits to entry create/cancel modules in COLS diff |
| Pools | No pool-module changes in COLS range; prior `POOLS_OB_DELTA_BOT_ROOT` / Phase-5S ENV **preserved** |

Auxiliary **:3001** remains a separate `app.py` (other tree) — not production :3000.

## 5. Live monitor

**Script:** `hedge_line_manager_v1/tools/hlm_cols_v1_live_monitor.sh` (read-only)  
**Runtime dir:** `hedge_line_manager_v1/reports/live_audit_runtime_cols_v1/`

Watch: drawing assignment · deferred assign · prepared drag · hedge placement · **native triggerPrice amend** · exchange confirm · **order_id** · timing marks / audit JSONL.

Operator REAL cycle only in personal browser — **no Cursor exchange writes**.

## 6. Boundaries (unchanged)

- Partial TP amend **BLOCKED**
- Close Rest / Re-Hedge / Combined BE **disabled**
- No new architecture components beyond accepted COLS candidate

## 7. Regression reference

Candidate verification: `HLM_COLS_V1_SIMPLE_STABLE_FAST_CANDIDATE_READY.md` (COLS E2E + H1 bundle **146 passed** pre-deploy).