# HLM P1HE-GA — REAL Amend Fast Path Regression Audit (read-only)

**Target status:** `HLM_P1HEGA_REAL_AMEND_FAST_PATH_REGRESSION_ROOT_CAUSE_VERIFIED`  
**Production runtime:** `2a7f6bcb` · MainPID `2452891`  
**Audit time (UTC):** `2026-12-04T~09:45Z` session file / logs through `10:45` server local (+3)  
**Constraints:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` · no execution API calls · no session/drawing writes

---

## 1. Exchange state (read-only)

| Field | Current active order (`g5`) | Prior order (`g4`, terminal) |
|--------|-----------------------------|------------------------------|
| Order-ID | `295974ba-5e0e-4f44-ae58-47b2978d9898` | `ca92d3bf-8c01-48e5-acf2-16558d604be1` |
| OrderLinkID | `h:bb600d70:284e9a63:g5` | `h:bb600d70:b559e354:g4` |
| Status | **New** (open book) | **Cancelled** (`CancelByUser`, archived `09:40:20Z`) |
| Qty / leaves | `200` / `200` | was `200` until cancel |
| Limit price | **Not exposed** in `hlm_bybit_readonly_v1.fetch_open_orders` normalize (`price` omitted) | terminal archive: **0.05338** after last amend |
| cumExecQty | `0` (open row) | `0` at cancel |
| updatedTime | **NOT_OBSERVABLE** (null in normalized open row) | `09:40:20Z` reconcile meta |
| Long / short position | **0** / **0** | flat |
| Conditional / other setup orders | **0** additional `bb600d70` rows on book | — |
| Order history (signed REST) | **NOT_OBSERVABLE** — `retCode 10004` sign error in audit subprocess | same |

**Session-confirmed exchange limit (local, post-success amends):** `entry_limit_price_exchange` = **`0.05402`** (`order_map.confirmed_limit_price` matches).

---

## 2. Last personal drag(s) — reconstructed from logs

Source: `dashboard/research_charts/user_data/hlm_entry_drag_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_entry_drag_audit.jsonl`  
Cross-check: `hlm_live_real_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl`  
HTTP: `journalctl` `POST /api/research/drawings/event` (server local +3 ≈ audit UTC +3h for same events).

### A) Pre–P1HE-G REAL amend (high latency, false UI failure)

| | |
|--|--|
| **Time (UTC)** | `2026-12-04T09:19:57Z` (journal slow request **32.89s** @ 10:20:09 local) |
| **Overlay** | `hlm-exit:…:long_limit_real` |
| **Old → requested** | `0.05403` → `0.053781…` → rounded **`0.05378`** |
| **Handler** | `live_real_entry_amend` |
| **POST /v5/order/amend** | **JA** — `entry_limit_amend_fail` shows `exchange_success: true`, `retCode: 0`, `latency_ms: ~301` |
| **Writes** | **1** |
| **HTTP / audit success** | **false** — error `UNKNOWN_RECONCILIATION_REQUIRED` |
| **Blocker** | Post-amend **`_wait_for_order_terminal` (8s)** → `timeout_no_terminal_proof` while ACK succeeded (`hlm_live_real_execution_v1` @ deploy `2f3d4398`) |

### B) First REAL amend after P1HE-G runtime (success)

| | |
|--|--|
| **Time (UTC)** | `2026-12-04T09:40:11Z` (journal **9.52s** @ 10:40:11 local, MainPID **2452891**) |
| **Order** | `ca92d3bf…` / **g4** |
| **Old → requested** | `0.05403` → `0.053385…` → **`0.05338`** |
| **Handler** | `live_real_entry_amend` |
| **POST /v5/order/amend** | **JA** — `entry_limit_amend_ok` |
| **Writes** | **1** |
| **Price confirm** | P1HE-G timing: ACK **~1095 ms**, price confirmed **~1418 ms**, backend **~3.3 s** |
| **Follow-up** | `09:40:20Z` **g4 cancelled** (`entry_terminal_cancel_reconciled`) — operator cancel / UI, not amend failure |

### C) Prepared overlay drag after P1HE-G (no exchange write) — **matches “line moved, order unchanged”**

| | |
|--|--|
| **Time (UTC)** | `2026-12-04T09:41:44Z` (journal 10:41:44 local) |
| **Overlay** | `hlm-exit:…:long_limit_prepared` (**not REAL**) |
| **Old → requested** | `0.0545` → `0.054127…` |
| **Handler** | `prepared_entry_limit_drag` |
| **POST /v5/order/amend** | **NEIN** |
| **Writes** | **0** |
| **Blocker** | `stale_prepared_overlay_after_real_start` / `use_real_entry_amend` |

### D) Second REAL amend after P1HE-G (success)

| | |
|--|--|
| **Time (UTC)** | `2026-12-04T09:43:29Z` (journal 10:43:29 local) |
| **Order** | `295974ba…` / **g5** |
| **Old → requested** | `0.0545` → `0.054022…` → **`0.05402`** |
| **Handler** | `live_real_entry_amend` |
| **POST /v5/order/amend** | **JA** — `entry_limit_amend_ok` |
| **Writes** | **1** |

### After `09:43:29Z`

- **No** further `entry_drag_audit` rows.
- **No** further `POST /api/research/drawings/event` in journal through **10:45** local.
- Any later browser-only movement without server event: **NOT_OBSERVABLE**.

**Mouse release → frontend dispatch:** NOT_OBSERVABLE (no client telemetry).  
**Preflight bid/ask in audit rows:** `best_bid` / `best_ask` **null** in JSONL (not persisted on success path).

---

## 3. Execution trace (post–P1HE-G failure case **C** — prepared drag)

| Step | Result | Evidence |
|------|--------|----------|
| Mouse release | NOT_OBSERVABLE | — |
| REAL overlay handler | **FAIL** | `overlay_role: long_limit_prepared` |
| `research_charts.js` → drawings/event | **PASS** | journal `200` @ 10:41:44 |
| Backend drag routing | **PASS** | `hlm_exit_service_v1.py` → `long_limit_prepared` branch |
| Pending pre-amend reconcile | **NOT_REACHED** | prepared path |
| Ownership / REAL amend | **NOT_REACHED** | |
| `submit_entry_limit_amend` | **NOT_REACHED** | |
| POST /v5/order/amend | **NOT_REACHED** | |
| `refreshRealStateLight` | NOT_OBSERVABLE | not logged |

**Post–P1HE-G REAL success (B, D):** all steps through **price confirmation** **PASS** per audit timing + `entry_limit_amend_ok`.

---

## 4. Legacy session state

| Question | Finding |
|----------|---------|
| Does `entry_amend_status=UNKNOWN_RECONCILIATION_REQUIRED` block new amends? | **No** — `entry_amend_preflight` does **not** read `entry_amend_status` (only `entry_amend_inflight`, ownership, open row, quotes). |
| Does `entry_submit_status=EXCHANGE_ACCEPTED` + legacy local price block? | **No** for amend dispatch; stale **`entry_limit_price_exchange`** affects **revert/display** via `_confirmed_entry_revert_price`, not write gate. |
| Did UNKNOWN prevent fast-path reconcile? | **No** on post-G REAL amends — `pending_entry_pre_amend_reconcile` ran (timing span `pre_amend_exchange_read`). |
| Was successful exchange price still UNKNOWN? | Pre-G session kept failure + stale **0.05403** while exchange likely **0.05378**; post-G successes cleared amend status and updated **`0.05402`**. |
| Read-only resolution without mutating UNKNOWN? | **Yes** — exchange open order + `order_map` + audit trail; no auto-heal executed (forbidden). |

At deploy, legacy fields were present; **current** session (post-operator activity) no longer contains `entry_amend_status`.

---

## 5. Regression vs `2f3d4398` → `2a7f6bcb`

| Change | Blocks REAL amend? |
|--------|---------------------|
| `confirm_entry_limit_amend` replaces 8s terminal wait | **No** — proven **two successful** REAL amends with price confirm after G |
| `pending_entry_pre_amend_reconcile` | **No** |
| Skip `awaitPendingToolSync` for `hlm-exit` drag | **No** — requests reached backend |
| `refreshRealStateLight` | **No** — amends completed server-side before UI refresh |
| Prepared/REAL overlay split | **Yes for wrong overlay** — **prepared** drag intentionally **zero writes** (`hlm_prepared_entry_drag_v1.py` **46–73**) |
| `entry_amend_inflight` | **No** — `false` in session |
| Write guard | **No** — production armed; writes occurred when handler was REAL |
| Bid/ask preflight | **No evidence of block** — failures show prepared stale, not `stale_or_missing_bid_ask` |

**Conclusion:** P1HE-G **did not remove** working **REAL** amend. The observable “no Bybit change” event after deploy is the **prepared-overlay** drag (**C**), not a failed REAL fast path.

---

## 6. Verdict

| Item | Value |
|------|--------|
| **Last ambiguous personal drag (server-proven)** | **2026-12-04T09:41:44Z** prepared overlay, **0 writes** |
| **Last REAL drag (server-proven)** | **2026-12-04T09:43:29Z** → **`0.05402`** on **g5**, **1 write** |
| **Current exchange order** | **g5** `295974ba…`, **New**, qty **200** (limit price confirm via session/audit; open-book price field omitted in readonly API) |
| **Desired price (last REAL drag)** | **`0.05402`** (achieved per audit) |
| **Exact blocker (no-amend perception)** | **`stale_prepared_overlay_after_real_start`** — user dragged **`long_limit_prepared`** while REAL pending active (`hlm_prepared_entry_drag_v1.py` **46–73**, called from `hlm_exit_service_v1.py` **273–291**) |
| **POST /v5/order/amend on that drag** | **NEIN** |
| **Exchange writes that drag** | **0** |
| **Root cause class** | **Wrong overlay role / stale prepared line still draggable in chart**, not P1HE-G fast-path regression for **`long_limit_real`**. Secondary: pre-G **`_wait_for_order_terminal`** caused **false failure** despite successful amend (**09:19:57Z**). |

### Minimal correction proposal (no architecture change)

1. **Chart/UI:** When `pending_entry_session_active` or `real_pending_entry.active`, do not emit drag events for `long_limit_prepared` (or force hit-test to **`long_limit_real`** only) — aligns with backend fail-closed in `hlm_prepared_entry_drag_v1.py` **46–73**.  
2. **Operator clarity:** After failed prepared drag, surface explicit copy: “Prepared line — use **REAL LIMIT** line” (frontend already sets rollback for `stale_prepared…` in `research_charts.js`).  
3. **Read-only observability:** Add `price` / `updatedTime` to `hlm_bybit_readonly_v1.fetch_open_orders` normalization so operator exchange checks match session (audit gap only).

---

## Tag

`HLM_P1HEGA_REAL_AMEND_FAST_PATH_REGRESSION_ROOT_CAUSE_VERIFIED`