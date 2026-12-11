# HLM V1 — Native order amend latency (read-only RCA)

**Status:** `HLM_V1_NATIVE_ORDER_AMEND_LATENCY_ROOT_CAUSE_IDENTIFIED`  
**Protected baseline:** functional code `0bc512921e5fec1934159dabde467fc3e5766864` / tag `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` — unchanged.  
**Evidence:** DOGEUSDT `hlm-dogeusdt-baee881d-live`, trade window **2026-12-10 ~19:23–19:33 UTC** (hedge link `…:g15`).

**Preservation note (2026-12-11):** This file records the read-only RCA. Section 3’s sentence that periodic ticks “always block” is inverted relative to `lock_blocking = priority_ws`. The correction, and the proof that Option A does not fix an amend that arrives after the worker already holds the lock, are in [HLM_V1_NATIVE_AMEND_LATENCY_SAFE_CORRECTION_DESIGN_20261211.md](HLM_V1_NATIVE_AMEND_LATENCY_SAFE_CORRECTION_DESIGN_20261211.md). The measurements below are unchanged.

---

## Executive summary

The operator-visible “drag line → slow Bybit amend” behavior is **primarily type B (amend execution delay)**, not a missing order binding. Native amend HTTP handlers and the autonomous worker share one **per-setup `serialized_setup` lock** (`hlm_live_worker_queue_v1.py`). **`reconcile_owned_session`** (`hlm_autonomous_worker_v1.py`) holds that lock for **~3.9–11.4 s** on every **~15 s periodic** tick, including **`executor.reconcile_positions`**, **`process_real_worker_tick`** (open orders, P1HFG, **`trading_stop_sync`**), with **`rest_calls_inside_setup_lock: 2`** routinely. Amend requests **block** until the tick finishes. When the lock is free, hedge/re-hedge amends complete in **~1.3–1.4 s** end-to-end with **~650 ms** after lock acquisition for coordinator + Bybit amend + confirm.

Type **A (readiness)** is **secondary**: hedge conditional was **exchange-confirmed and order-bound at 19:23:58Z**; amends are not blocked by missing `order_id` in this session. Dragging **during** `live_start` or the **6 s priority worker tick** (same second as hedge create) would still block amends — **overlay_draggable_ms** is not logged for hedge lines.

**Instrumentation:** `serialized_setup_lock_wait_ms` is stored in **milliseconds** in `marks` but `HttpRequestTiming.to_dict()` multiplies all marks by 1000 as if they were **seconds**, producing bogus values like `2_820_880 ms`. Use **`http_request_timing.wall_ms`**, **`span_serialized_setup_lock_acquired_ms`**, and **worker `wall_utc` lock windows** for contention, not raw `span_setup_lock_wait_ms_ms` when `frontend_dispatch_client_ms` is mixed in (`EntryAmendTiming`).

---

## 1. Measured amendment latency table (tg15 window)

Sources: `execution_timing` + `entry_drag_release` in  
[`DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl`](../../dashboard/research_charts/user_data/hlm_live_real_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl) and  
[`DOGEUSDT_hlm-dogeusdt-baee881d-live_entry_drag_audit.jsonl`](../../dashboard/research_charts/user_data/hlm_entry_drag_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_entry_drag_audit.jsonl).

| UTC (release ≈ audit `ts`) | Function | Lock wait (est.) | Time to lock + pre-amend (ms) | Post-lock amend work (ms) | **Total HTTP wall (ms)** | Exchange write | Confirmed price |
|----------------------------|----------|------------------|-------------------------------|---------------------------|--------------------------|----------------|-----------------|
| 19:24:32 | Hedge Open amend | **0** (no overlap) | 673 | **661** (1334−673) | **1334** | 1 | 0.0479 |
| 19:24:53 | Hedge Open amend | **~3300–3900** (worker lock 19:24:49→19:24:53, hold **3902 ms**) | **3912** | **654** (4566−3912) | **4566** | 1 | 0.04792 |
| 19:25:25 | Hedge Open amend | **0** | 610 | **737** | **1347** | 1 | 0.04798 |
| 19:26:30 | Re-Hedge amend | **0** | 337 | *no `execution_timing`* | *not logged* | 1 | 0.04751 |
| 19:26:50 | Re-Hedge amend | **0** | 298 | *not logged* | *not logged* | 1 | 0.04755 |
| 19:27:12 | Re-Hedge amend | **~2500–2800** (worker 19:27:05→19:27:11, hold **5957 ms**) | **2839** (`lock_acquired` span) | *wall not logged* | **insufficient** | 1 | 0.04762 |

**Not in window:** Partial TP, Close Rest, Initial Long TP drag-amends; no `real_partial_tp_amend_drag` / `real_close_rest_*` in 19:20–19:33.

**Missing timestamps (not invented):** drag start, frontend release monotonic tied to backend, coordinator authorize instant, discrete Bybit RTT, overlay publish after amend (all `ack_latency_ms` / `price_confirm_latency_ms` null).

---

## 2. Order creation → amend-readiness

| Leg | Create / bind (UTC) | First REST confirm | First draggable overlay | First successful native amend |
|-----|---------------------|--------------------|-------------------------|-----------------------------|
| **Long entry** | 19:23:52 `main_long_open` filled | same event | N/A (market) | N/A (not conditional amend) |
| **Hedge Open** (`ee27d982…`, trigger 0.04783) | **`line_submit` 19:23:58** `create_confirmed` + `conditional_confirmed` | same `line_submit` | **not logged** | **19:24:32** (34 s later; not an immediate post-create test) |
| **Initial Long TP** | — | **`trading_stop_sync` 19:24:08** (`takeProfit` 0.0481) | not drag-native | worker path, not chart amend |
| **Dynamic Long TP / Short SL** | — | **19:25:45–46** `trading_stop_sync` (BE ~0.04810852) | overlays elsewhere | worker `trading_stop_sync` inside lock, not operator drag |
| **Re-Hedge** (`db4b01ef…`) | *no `line_submit` in 19:20–33 audit* | `order_id` present by first drag 19:26:30 | not logged | 19:26:30 (fast path) |

**Readiness conclusion (A):** Hedge binding and preflight (`preflight_result: ok`, amend succeeded with `order_id` null in drag audit but mapped server-side) show **amend eligibility at backend** once confirm landed (**same second as create**). **No evidence** that chart draggable precedes binding; **no evidence** of `no_mapped_hedge_order` or coordinator denial in tg15 amends. **Possible A scenario:** drag during **`live_start`** (wall **12 023 ms**, lock held through hedge placement) or **priority worker** hold **19:23:52–58** (**6026 ms** `setup_lock_hold_ms`) — would feel like “line exists but amend stuck.”

---

## 3. Lock contention evidence

| Mechanism | Detail |
|-----------|--------|
| **Lock** | `threading.RLock` per `symbol:live_setup_id` — `serialized_setup()` in `hlm_live_worker_queue_v1.py` |
| **Amend acquirers** | `execute_hedge_native_trigger_amend` / sibling native amend modules — **blocking** `with serialized_setup(...)` |
| **Holder** | `reconcile_owned_session()` — `with serialized_setup(..., blocking=lock_blocking)` where **`lock_blocking = priority_ws` only** |
| **Critical section** | From `setup_lock_acquired` through `process_real_worker_tick`, `trading_stop_sync`, persistence — until `lock_released` |
| **REST inside lock** | `rest_calls_inside_setup_lock: 2` on virtually every periodic tick; priority fill tick had **0** REST but **6025 ms** `worker_tick_done` |
| **Worker deferral** | Non-blocking path exists (`setup_lock_busy` → `reconcile_deferred`) |
| **live_start** | Same lock for REAL start — **~8.8 s** to first lock segment in `live_start` timing at 19:23:58 |

The original RCA text said `lock_blocking = priority_ws` means periodic ticks always use `blocking=True`. That reading is wrong. `priority_ws` is false on a periodic tick, so `blocking` is false. Periodic ticks still **hold** the lock for the whole reconcile once they acquire it. See the solution review.

**Overlap example (19:24:53 amend):** worker `lock_acquired` **19:24:49** → `lock_released` **19:24:53** (`setup_lock_hold_ms` **3901.59**); amend `execution_timing` **19:24:53**, **3912 ms** to lock acquisition, **4566 ms** total wall.

---

## 4. Longest observed critical section (tg15)

| UTC hold | Mode | `setup_lock_hold_ms` | Dominant span |
|----------|------|----------------------|---------------|
| 19:23:52–58 | `priority_ws_fill` | **6026** | `worker_tick_done` **6025 ms** (hedge dispatch) |
| 19:25:34–46 | `background_periodic` | **11403** | full tick + **2×** `trading_stop_sync` in same tick |
| 19:24:49–53 | `background_periodic` | **3902** | overlaps slow hedge amend |

---

## 5. Root cause

**Demonstrated:** Native amend drag paths are **serialized behind autonomous worker reconciliation** on the **same setup lock**. Periodic reconcile runs **~every 15 s**, holds the lock **~4–11 s**, performs **REST + full worker tick + trading-stop work** inside the lock. Operator drags that coincide with a tick see **multi-second delay before Bybit amend**; uncontested amends are **~1.3 s**. This matches the known observation of `real_hedge_stop_amend_drag` with long setup-lock waits (true wait **~3–4 s**, not multi-million-ms telemetry).

**Not evidenced in tg15:** queued/rejected drags, coordinator blocks, stale price overwrite, `PREVIEW_SIM_SYNC_STALE` / `action_line_count_mismatch` on amend path, amend competition beyond lock ordering.

---

## 6. Affected order functions (shared vs specific)

| Function | Amend path in tg15 | Shared delay mechanism |
|----------|-------------------|-------------------------|
| **Hedge Open** | 3 drags measured | **Yes** — `serialized_setup` + periodic worker |
| **Re-Hedge** | 3 drags; 1 contended | **Yes** — same lock/modules pattern |
| **Partial TP** | none in window | **Same code pattern** (historical partial_tp amends show identical lock-wait / wall pattern on other days) |
| **Close Rest** | none in window | same native amend + lock (code) |
| **Initial Long TP** | `trading_stop_sync` only | **Contends as worker work inside lock**, not operator native conditional amend |
| **Dynamic Long TP / Short SL** | worker-only | **Same periodic tick** lengthens lock holds; not chart drag |

Entry limit amends (`live_real_entry_amend`) historically show the **same lock-wait vs wall** pattern in audit (Dec 4–5), confirming a **shared** mechanism, not hedge-specific logic.

---

## 7. Stale / repeat requests

- All six tg15 drag releases: **`success: true`**, **`actual_exchange_writes: 1`**, **`preflight_result: ok`**.
- No `setup_lock_busy` deferral on amend side (amends **wait**, not skip).
- No failed amend in this window; no evidence of silent skip except idempotent `trading_stop_sync` with `actual_exchange_writes: 0` on worker path (unrelated to drag).

---

## 8. Smallest safe correction proposal (not implemented)

Recorded here as proposed on 2026-12-10. The 2026-12-11 review rejects Option A as the fix for the demonstrated ordering.

**Option A (as proposed):** For `reconcile_mode == background_periodic`, call `serialized_setup(..., blocking=False)` and keep existing **`setup_lock_busy` → deferred reconcile** path. The proposal said a periodic tick would skip when an operator amend holds the lock, and that the amend would stay under 2 seconds.

**Option B (telemetry-only, no latency fix):** Store lock wait via `http_timing.mark()` (seconds) or a separate field, not raw ms in `marks`; stop mixing `performance.now()` into `EntryAmendTiming.marks` for span sorting.

**Option C (larger):** Shorten the worker critical section (move `reconcile_positions` / the heavy tick outside the lock). Higher regression risk. Not an existing mode.

---

## 9. Regression risks (Option A, as originally listed)

- Deferred periodic reconcile may **delay** `trading_stop_sync`, P1HFG hedge dispatch, or position authority updates by one interval.
- Must not starve periodic reconcile under continuous drag (cap retries / wake after amend).
- Priority WS fill path must stay **blocking** as today.
- Pool / coordinator / order identities untouched; still one writer per setup.

These risks apply only to the ordering Option A actually changes (amend already holds the lock). They do not describe an amend that arrives while the worker already holds the lock.

---

## 10. Focused validation before any implementation

Superseded by the validation plan in the solution review. The original list assumed Option A would make a contended amend match the free-lock wall time. That assumption is not true for the production ordering.

---

## Diagram (contention)

```mermaid
sequenceDiagram
    participant UI as Chart drag release
    participant HTTP as POST drawings/event
    participant Lock as serialized_setup RLock
    participant Worker as reconcile_owned_session
    participant Bybit as Bybit amend

    Worker->>Lock: acquire periodic
    Note over Worker: 4-11s REST plus worker tick plus trading_stop_sync
    UI->>HTTP: amend request
    HTTP->>Lock: acquire blocking amend
    Note over HTTP,Lock: waits until worker releases
    Worker->>Lock: release
    Lock->>HTTP: acquired
    HTTP->>Bybit: native trigger amend
    Bybit-->>HTTP: confirm
```

---

**Baseline preserved at RCA time:** no functional code, deploy, restart, flags, or exchange writes. This persistence commit is documentation only.
