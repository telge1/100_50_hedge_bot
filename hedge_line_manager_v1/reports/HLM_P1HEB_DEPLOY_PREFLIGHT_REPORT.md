# P1HE-B — Deploy Preflight (read-only)

**Commit:** `9d25928e`  
**Time (UTC):** `2026-12-04` deploy window  
**Production MainPID (pre-restart):** `2429138`

---

## 1. Regression — `test_start_returns_execution_plan_without_writes`

| Checkout | Result |
|----------|--------|
| `2b87d29d` (pre P1HE-B) | **FAILED** — `execution_plan` → `{}`, `plan_only` is `None` |
| `9d25928e` (P1HE-B) | **FAILED** — identical assertion |

**Root cause (not P1HE-B):** `live_start({"symbol": "DOGEUSDT"})` runs **without** workspace session (`_workspace_session_or_none()` → `None`), so preview finalize/start readiness leaves `ready_for_start: False` (`reason: preview_not_ready_for_start`). `HlmLiveRealBridge.plan_start()` is never called → `plan=None` → blocked payload has no `plan_only`. The test still passes `HlmLiveRealBridge(...).plan_start()` directly (plan-only path works).

**Action:** No test weakening; failure predates P1HE-B. Track as separate P6/live_start fixture gap.

---

## 2. Write safety (outside pytest)

Process env: `HLM_AUDIT_READ_ONLY=1` + `HLM_FORBID_LIVE_EXCHANGE_WRITES=1`, `HLM_LIVE_*_ARMED=1`, **no** `PYTEST_CURRENT_TEST`.

| Call | OM `_post` count | `actual_exchange_writes` |
|------|------------------|----------------------------|
| `submit_entry_limit_amend` (audit) | **0** | **0** (`exchange_write_guard`) |
| `submit_entry_limit_amend` (forbid only) | **0** | **0** |

Isolated pytest: `test_hlm_p1heb_*` + `test_hlm_p1h_entry_amend_*` → **13 passed**.

---

## 3. Exchange state (GET only)

| Check | Observation |
|-------|-------------|
| Long position (idx 1) | **size 0** |
| Short position (idx 2) | **size 0** |
| Open / conditional orders | **0** |
| Disk REAL session | `ORDER_CONFIRMED`, `real_session_active: true`, `pending_entry_session_active: false`, `entry_amend_inflight: false`, limit **0.055** (session may lag flat book) |
| Symbol guard | `DOGEUSDT` → `hlm-dogeusdt-baee881d`, `live_armed: true` |

**Note:** Session JSON still reflects post-fill mapping; exchange book is **flat** at preflight time. No Cursor writes during this audit.

---

## 4. Restart clearance

- No open entry order on exchange; no amend inflight.
- **Operator-approved** production restart for code deploy.
- **No** strategy/pool/order actions by Cursor.

---

## 5. Production runtime (pre-restart snapshot)

| Item | Value |
|------|--------|
| `HLM_LIVE_REAL_WRITES` | `1` |
| `HLM_LIVE_USER_REAL_ARMED` | `1` |
| `HLM_DEV_MODE` | unset |
| `PYTHONPATH` | includes `spread_recovery_hedge_short_dev` |
| Port 3000 | health **200**, single listener PID **2429138** |
| Ports 3002 / 3003 | separate PIDs (not restarted) |