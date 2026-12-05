# HLM — REAL execution baseline & remaining tasks (read-only audit)

**Target status:** `HLM_REAL_EXECUTION_BASELINE_AND_REMAINING_TASKS_AUDITED`  
**Prior milestone:** `HLM_FIRST_COMPLETE_REAL_HEDGE_EXECUTION_CYCLE_AUDIT_COMPLETE`  
**Recovery tag (this baseline):** `stable-hlm-real-hedge-create-amend-partial-tp-create-verified-20261205`  
**UI freeze:** unchanged · **MainPID** 2756339 · **no restart** · **no code/exchange writes** in this audit

---

## 1. Secured REAL execution baseline

Personal and technical evidence (cycle `hlm-dogeusdt-baee881d-live`, 2026-12-05):

| Fact | Value | Status |
|------|--------|--------|
| Long limit | **400** DOGE | **PASS** |
| Auto hedge stop market | **200** DOGE | **PASS** |
| Hedge trigger at create | **0.04501** | **PASS** |
| Native hedge amends | **5** → final **0.0455** | **PASS** |
| Hedge order id | **9d60444f-140e-4b2b-9b64-74e09b0ba6a1** (stable) | **PASS** |
| Hedge fill | short **200** | **PASS** |
| Auto partial TP | **100** DOGE @ **0.04419** | **PASS** |

**Committed artifacts:** see git tag above.

- `HLM_FIRST_COMPLETE_REAL_HEDGE_EXECUTION_CYCLE_AUDIT.md`
- `HLM_REAL_EXECUTION_BASELINE_AND_REMAINING_TASKS_AUDITED.md` (this file)
- `live_audit_runtime_cols_v1/REAL_EXECUTION_CYCLE_EVIDENCE_REDACTED.json`
- `live_audit_runtime_cols_v1/cycle_raw_20261205T095437Z_audit_L281-L330.redacted.txt`
- `live_audit_runtime_cols_v1/monitor_post_real_execution_verification_20261205T1003Z.txt`

---

## 2. Hedge create latency (~6948 ms exchange)

**Ground truth:** Bybit `execTime` **1796464578902** → `createdTime` **1796464585850** = **6948 ms**.  
**Goal ~1–2 s:** **not achieved** (gap ~5–6 s vs target).

### 2.1 Available segments (single WS-fill worker tick, audit L303)

Marks are **worker monotonic ms from `worker_wake`** unless noted.

| Segment | ms | Notes |
|---------|-----|--------|
| Long fill (exchange) | — | **09:56:18.902 UTC** |
| → WS / queue `queue_enqueued` wall | **NOT_OBSERVABLE** (sub-second) | wall **09:56:19**; no dedicated “WS receive” stamp |
| Queue wait | **170.4** | `meta.queue_wait_ms` |
| Worker wake → setup lock | **~0** | immediate `priority_ws_fill` |
| `pending_reconcile_done` | **1151.3** | includes `reconcile_pending_entry_session` + **session promotion** |
| `flat_reconcile_done` (cumulative) | **2309.4** | **+~1158** after pending phase |
| `position_confirmation` (cumulative) | **2309.7** | **+0.3**; `position_probe_reused: true` |
| `worker_tick_done` (cumulative) | **7099.1** | **+~4789** = hedge dispatch + confirm + persist |
| Audit `setup_lock_hold_ms` | **7099.2** | end-to-end inside lock |
| Hedge on Bybit (exchange ms) | **6948** | slightly **less** than lock hold (exchange ACK inside tick) |

Wall clock anchors (same tick): `reconcile_started` / lock **09:56:19** · promotion **09:56:20** · `hedge_readiness` / audit persisted **09:56:26**.

### 2.2 Mapping to requested phases

| Requested phase | Available measurement |
|-----------------|---------------------|
| Long fill → WS receive | **NOT_OBSERVABLE** (only `ws_recv_ms` mono + `exec_time`; no fill→recv delta) |
| WS receive → worker wake | **~170 ms** queue wait (proxy) |
| Queue wait | **170 ms** | **PASS** |
| Setup lock wait (this tick) | **~0 ms** | acquired immediately |
| Position confirmation | **~0.3 ms** span after flat reconcile; probe reused | marginal |
| Hedge dispatch + exchange create + confirm | **~4789 ms** inside tick (dominant) |
| Exchange create (Bybit) | embedded in above; **6948 ms** fill→create total |

### 2.3 Critical-path work that is plausibly redundant (analysis only)

From `hlm_autonomous_worker_v1.py` + timing marks — **not** proposed fixes:

1. **`pending_reconcile_done` (~1151 ms)** — full pending-entry reconcile + promotion **on the same tick** as WS fill. Necessary for first promotion; still serializes before hedge.
2. **`flat_reconcile_done` (~1158 ms incremental)** — `reconcile_flat_position_lifecycle_session` runs when `needs_flat_position_lifecycle_reconcile(doc)` even on **`priority_ws_fill`** after promotion (`pending_entry_session_active` false). Likely **not** on the minimal path to “long filled → place hedge”.
3. **Two REST calls inside setup lock** (`rest_calls_inside_setup_lock: 2`) — flat/pending reconciliation paths; competes with hedge HTTP.
4. **Background periodic reconciles** (not this tick) hold the same `serialized_setup` lock **~4–6 s** every ~15 s — amplified **first hedge amend** wait (**6.84 s** journal) at 09:57:03.

**Conclusion:** Dominant cost is **~4.8 s worker hedge tick** plus **~2.3 s** of reconcile (pending + flat) before hedge dispatch starts. Shrinking toward **1–2 s** would require **narrowing** what runs inside `priority_ws_fill` before hedge submit (especially flat lifecycle reconcile) and reducing REST under lock — **no change made here**.

---

## 3. REAL hedge line draggability (~37 s to first amend)

User report “~2–3 min” vs server **first successful amend ~37 s** after hedge exchange ACK. Only **provable** points below.

### 3.1 Server-side binding (immediate at hedge create)

| Checkpoint | Time (UTC) | Evidence |
|------------|------------|----------|
| Exchange ACK Untriggered | **09:56:25.850** | `createdTime` in `line_submit` |
| `line_submit` + confirm | **09:56:26** | audit L301 |
| Order map / `hedge_binding` | **09:56:26** | `bound: true`, `order_id`, `trigger_price` |
| Drawing sync REAL | **09:56:26** | `drawing_sync.metadata_updated`, `drawings.json` `owner: HLM_REAL` |

**No server evidence** of delayed order-map binding or missing Untriggered confirm.

### 3.2 Client / overlay path (belegbar)

| Mechanism | Fact | Source |
|-----------|------|--------|
| Hedge drag routing | `hasRealHedgeOrderBound()` requires `window.__HLM_REAL_HEDGE_ORDER_ID` + `live_line_ref` | `research_charts.js` |
| Binding injection | Set in `applyRealSessionClientFlags` from `session.order_map` hedge row | `hlm_hedge_manager_v1.js` ~1590–1613 |
| Propagation to iframe | `__researchApplyHlmHedgeBinding()` copies globals to panes | same file |
| Poll after REAL start | `ensureRealPoll`: **5 s** light `refreshRealState`; full every **8×5 = 40 s**; worker poll **20 s** | ~1690–1709 |
| Coercion | SIM red line drags coerced to `hedge_open_real` overlay only when `hasRealHedgeOrderBound()` | `coerceRealHedgeDragToExitOverlay` |

**Journal:** `POST /api/research/hlm/live/real/state` at **09:56:44** (~18 s after hedge bind) — client **could** have refreshed binding before first amend at **09:57:03**.

### 3.3 First amend contention (belegbar)

- **09:57:03** first `live_real_hedge_stop_amend`: journal **6.84 s** request time; background worker locks **09:56:30 / 45 / 57:02** (`autonomous_fill_timing`).
- **09:56:46** `drawings/event` **200** with **no** `entry_drag_release` row — **NOT_OBSERVABLE** (failed pre-audit hook vs non-amend event).

### 3.4 Verdict

| Claim | Verdict |
|-------|---------|
| Server delayed binding until ~37 s | **FAIL** (binding at **09:56:26**) |
| Client binding only via `real/state` poll (5 s granularity) | **PASS** (code + 09:56:44 state call) |
| First successful exchange amend ~37 s after hedge ACK | **PASS** |
| User ~2–3 min lockout | **NOT_OBSERVABLE** on server (no failed hedge drag audit rows) |
| “Draggable released” timestamp | **NOT_OBSERVABLE** (no `overlay_draggable` frontend audit for hedge) |

**No repair performed** (per instructions).

---

## 4. Partial TP native amend — feasibility (BLOCKED)

**Observed state:** Short hedge **200** · partial TP **100** @ **0.04419** (exchange/plan) · chart orange **0.04538** (`HLM_SIM`) · Bybit unchanged after drag.

### 4.1 How HLM created partial TP

| Field | Value |
|-------|--------|
| Endpoint | **`POST /v5/position/trading-stop`** |
| Mode | `tpslMode: "Partial"`, `positionIdx: 2`, `tpOrderType: Market` |
| Body shape | `takeProfit`, `tpSize`, `tpTriggerBy` | `hlm_hedge_execution_v1._first_partial_tp_prep` |
| Canonical OM | `CentralOrderOperations.set_short_take_profit_partial` → `order_engine/operations_v1.py` |

This is **position-attached partial TP**, not the same artifact as the **conditional stop order** (`9d60444f…`, `stopOrderType: Stop`, open-order amend).

### 4.2 Reference: working hedge amend

| Hedge amend | Partial TP |
|-------------|------------|
| Open conditional **orderId** | No `order_id` in `order_map` / `hedge_lifecycle_p1hfg` for TP |
| `POST /v5/order/amend` **`triggerPrice`** | `submit_hedge_conditional_trigger_amend` | N/A for trading-stop partial |
| `adapter: native_trigger_amend` | HLM block: `real_partial_tp_amend_blocked_no_safe_path` |

### 4.3 Bybit V5 documentation (read-only review)

Sources: [Set Trading Stop](https://bybit-exchange.github.io/docs/v5/position/trading-stop), [Amend Order](https://bybit-exchange.github.io/docs/v5/order/amend-order).

| Topic | Finding |
|-------|---------|
| **Partial TP creation** | `trading-stop` with `tpslMode=Partial` **adds** partial TP/SL orders (system may create internal conditional orders). |
| **Partial TP modify price** | Docs: **“Partial position TP/SL orders: This API can only add partial position TP/SL orders.”** Modifying existing partial TP via the same API is **not** documented as a price amend (unlike **Full** position TP/SL). |
| **`/v5/order/amend` + `triggerPrice`** | Documented for **conditional / stop orders** with **`orderId`** — same path as hedge. |
| **Partial TP order id in HLM** | **Not stored** (`tp_ack`, `tp_submitted_qty` only). **Cannot** safely call native order amend without discovered exchange order id. |
| **Batch amend note** | Conditional orders supported on amend; partial position TP linkage **unclear** without live order-id proof. |

### 4.4 Safe alternatives (documentation only — **no** action)

1. **Discover** internal TP conditional `orderId`(s) via read-only open orders / order history after partial TP create — then assess whether `/v5/order/amend` applies (same shape as hedge). **Not done** (readonly OM `_get` failed in audit shell).
2. **Bybit-documented partial flow:** cancel existing partial TP (e.g. `takeProfit: "0"` / cancel API per docs) then **new** `trading-stop` Partial with updated `takeProfit` + same `tpSize` — **cancel/create**; only after explicit order discovery and policy sign-off.
3. **Full-mode `trading-stop` modify** — applies to **Full** TP/SL, not the active **Partial** leg.

### 4.5 UI / policy alignment

Until a verified amend path exists:

- **BLOCKED** remains correct (`hlm_live_real_session_v1.py` ~1038–1054).
- Chart/box must **not** imply exchange-confirmed TP price after drag — current audit shows preview exchange **0.04419** vs drawing **0.04538** (**PASS** for honest divergence).

---

## 5. Scope

- Read-only analysis and documentation commits only.
- Partial TP amend **BLOCKED**; Close Rest / Re-Hedge / Combined BE **deactivated**.
- No new worker architecture; no UI work.

**`HLM_REAL_EXECUTION_BASELINE_AND_REMAINING_TASKS_AUDITED`**