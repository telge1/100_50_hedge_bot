# HLM P1HF-D — WS-first live fill verification (generation 15)

**Status:** `WS_FIRST_LIVE_FILL_VERIFIED` (read-only audit)  
**Recovery tag:** `stable-hlm-autonomous-ws-first-live-fill-verified-20261204`  
**Entry freeze (unchanged):** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204` @ `757911fd`  
**Production deploy at verification:** `cf5374fb` / MainPID **2521671** (P1HF-D autonomous observe-only)  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` · no production restart by Cursor

---

## 1. Verified claims (generation 15)

| Check | Evidence |
|-------|----------|
| Generation **15** entry | `main_long_open` **13:19:02Z** · link `h:bb600d70:1de5c1b1:g15` · order `13109a71-f0fe-4f55-9aad-01ea2c4d83c5` · qty **150** |
| Fast execution event | WS `execution.fast.linear` · `execId` **`51fc402e-8a35-504b-a9a8-1ab056452ebe`** |
| Execution-ID present in audit | `autonomous_fill_timing` **13:21:21Z** · `meta.exec_id` + `meta.exec_time=1796390476391` |
| Correct generation matching | Link suffix `:g15` · session `entry_order_link_generation` **15** at fill |
| WS-triggered pending promotion | `meta.ws_hint: true` · telemetry `promotion_via:ws_hint: 1` · `matched_hlm_entries: 1` |
| REAL session activation | `promoted: true` on g15 timing row · pending cleared in session doc |
| No browser state in fill window | Post–last-amend window: no `hlm/live/real/state` / `drawings/event` on hot path during fill processing (audit + monitor) |
| External position close | `entry_position_flat_reconciled` · `terminal_entry_records` g15 `position_flat_externally` **13:21:52Z** |
| Session released | `real_session_active: false` · `order_map: {}` · gen **16** |
| Symbol guard empty | `hlm_worker_guard` / active symbols **{}** at flat reconcile |
| Autonomous exchange writes | All `autonomous_fill_timing` since P1HF-B baseline **`actual_exchange_writes: 0`** |

---

## 2. Generation 14 cancel (normal cycle)

| Item | Value |
|------|--------|
| Open | **13:17:03Z** `main_long_open` g14 `a3275f30-…` |
| Cancel | **13:17:38Z** `line_delete_cancel` · terminal **Cancelled** · `cum_exec_qty: 0` |
| Outcome | `entry_cancel_terminal_released` **`cancelled_no_fill`** |
| Session archive | `terminal_entry_records` g14 **`cancelled_no_fill`** @ **13:17:38Z** |

P1HF-D cancel outcome semantics apply on deployed code; g14 is a **clean personal cancel**, not a filled-during-cancel class.

---

## 3. Corrected g15 timing axis (no double-counting)

### Clock domains

| Domain | Use |
|--------|-----|
| **Exchange wall (UTC)** | `execTime` from fast execution payload |
| **Audit wall (UTC)** | JSONL `ts` on each event |
| **Worker monotonic** | `marks_ms` / `spans_ms` — relative to reconcile **start** (`worker_wake`), not exchange time |

### Anchors (UTC)

| Anchor | Timestamp | Notes |
|--------|-----------|--------|
| **T_exchange_exec** | **2026-12-04T13:21:16.391Z** | `execTime=1796390476391` |
| **T_audit_reconcile_end** | **2026-12-04T13:21:21Z** | `autonomous_fill_timing.ts` — **end** of reconcile (after `setup_lock_released`), not start |
| **T_flat_release** | **2026-12-04T13:21:52Z** | External flat · gen **16** |

**`audit_ts_marks_end_of_reconcile`:** Audit row timestamp aligns with lock release + persistence, **not** reconcile entry.

### NOT_OBSERVABLE in production JSONL (g15 row)

| Segment | Status |
|---------|--------|
| WS receive wall clock | **NOT_OBSERVABLE** — not persisted on g15 audit row (telemetry counters only) |
| Queue enqueue / dequeue | **NOT_OBSERVABLE** — pre–P1HF-E code path |
| Reconcile start wall clock | **NOT_OBSERVABLE** — infer ≈ `T_audit_end − setup_lock_hold_ms` |

### Measurable spans (single reconcile — correlation `hlm-auto-fill:DOGEUSDT:d4fba28f6a3d`)

Monotonic **inside** the g15 reconcile (sum of spans ≈ **`setup_lock_hold_ms` = 4573.51 ms**):

| Span | ms |
|------|-----|
| `pending_reconcile_done` (incl. position read + slow/terminal path) | **1757.79** |
| `flat_reconcile_done` | **1151.88** |
| `position_confirmation` (2nd position read) | **462.48** |
| `worker_tick_done` | **1200.98** |
| hedge + persistence | negligible |

### Wall-clock latency (exchange → audit end)

**~4.6 s** = `T_audit_reconcile_end − T_exchange_exec` (≈ **4573 ms** reconcile hold + small queue/schedule gap).

**Do not add** a separate “WS→wake ~4.6s” **and** “worker internal ~4.57s” — the ~4.6s wall gap is dominated by the **same** in-lock reconcile duration (`setup_lock_hold_ms`), not an independent WS propagation metric.

### Bottleneck (pre–P1HF-E)

1. **Periodic reconcile** often held `serialized_setup` **5–6 s** via `resolve_order_terminal(timeout=4.0)` on pending sessions.  
2. WS wake used **`blocking=False`** — could **defer** behind an in-flight periodic pass.  
3. **Duplicate** `reconcile_positions` (pending + worker tail).  
4. g15 promotion still ran **flat reconcile + worker_tick** inside the same lock after WS promotion.

P1HF-E targets: **priority queue**, **fast pending path** when position confirms fill, **shorter background terminal poll**, **skip duplicate position read**, **defer periodic** when wake pending.

---

## 4. WS telemetry snapshot (worker `status.json`)

| Counter | Value (at verification) |
|---------|-------------------------|
| `execution_fast_messages_received` | 2 |
| `matched_hlm_entries` | 1 |
| `worker_wake_ws_hint` | 1 |
| `promotion_via:ws_hint` | 1 |
| `duplicate_executions` | 8 (dedup active) |
| `reconcile_deferred:setup_lock_busy` | 1 |

---

## 5. Safety boundaries preserved

- Entry freeze tag **not** moved  
- Observe-only autonomous path  
- No Cursor exchange writes  
- No production restart for this verification artifact