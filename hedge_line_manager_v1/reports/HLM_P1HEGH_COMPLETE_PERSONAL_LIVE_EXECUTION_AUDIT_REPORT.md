# HLM P1HE-GH — Complete Personal Live Execution & Latency Audit

**Status:** `HLM_P1HEGH_COMPLETE_PERSONAL_LIVE_EXECUTION_AUDIT`  
**Production commit:** `ef0031a9`  
**Dashboard MainPID:** `2485278`  
**Symbol / setup:** `DOGEUSDT` · `hlm-dogeusdt-baee881d` · `hlm-dogeusdt-baee881d-live`  
**Operator (journal):** `197.186.6.76`  
**Audit mode:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` (no writes, no restart, no reproduction)

**Monitor (pre-started):** JSONL tail PID `2486352`, journal PID `2486353`, log  
`hedge_line_manager_v1/reports/live_audit_runtime_p1hegg/monitor_20261204T112654Z.log`

**Audit JSONL deltas (monitor baseline → post-session):**

| Stream | Baseline | After session |
|--------|----------|---------------|
| `entry_drag_audit.jsonl` | 7 | **10** (+3 prepared drags g7-prep, +1 REAL amend g7) |
| `entry_drag_frontend_audit.jsonl` | 1 | **1** (no new REAL drag frontend rows this session) |
| `real_audit.jsonl` | 36 | **42** (+start, +open, +amend×2, +cancel×2) |

---

## Executive summary

Personal REAL session **generation 7** (`9493746c-ac75-4f4e-b245-3e279b27ea10`, link `h:bb600d70:af5e6ed2:g7`) executed **exactly one** exchange create, **one** amend, and **one** cancel. Cancel **terminated correctly** on Bybit and in session (`released: true`, `ENTRY_TERMINAL_CANCELLED`, gen **8**). There is **no log evidence of a missing cancel RPC**; the dominant failure mode is **multi-second end-to-end latency** and **client/server overlay synchronization lag**.

**Critical UI finding:** After terminal cancel, the **backend no longer emits** `long_limit_real`. Any remaining chart line is **client-side stale overlay state**, compounded by **5–12 s** `live/real/state` storms and overlay reload races — not an active REAL session on the server.

---

## 1. Personal action timeline (UTC, evidence-backed)

Server journal timestamps are **CET (UTC+1)**; audit JSONL uses **Z**. Below, **Z** is canonical.

| Phase (UTC) | CET (approx.) | Evidence | Notes |
|-------------|---------------|----------|-------|
| SIM prepare / estimate | 11:30:48–11:30:56Z | journal `sim/entry/prepare`, `sim/entry/estimate` | Prep before REAL |
| Prepared limit drags ×3 | 11:31:07, 11:31:09, 11:31:21Z | `entry_drag_audit` L8–9, journal `drawings/event` | `long_limit_prepared`, **0** exchange writes |
| SIM prepared cancel | 11:31:25Z | journal `sim/entry/cancel` | Cleared prepared before REAL |
| SIM prepare again | 11:31:41Z | journal `sim/entry/prepare` | |
| **`real_start_begin`** | **11:32:12Z** | `real_audit` L37 | Guard OK, symbol armed |
| **Exchange create (REAL)** | **11:32:22Z** | `real_audit` L38 `main_long_open` | Limit **0.05445**, qty **150**, **1** write |
| **HTTP `live/start` complete** | **~11:32:24Z** | journal 12:32:24 warning **14.16 s** | Wall clock overlaps readiness pre-start |
| First heavy `live/real/state` polls | 11:32:30Z+ | journal slow warnings **5.35–11.27 s** | Often **paired** concurrent requests |
| **REAL amend begin → ok** | **11:33:45–11:33:46Z** | `real_audit` L39–40 | Price **0.05404**, **1** write |
| **REAL drag release (amend)** | **11:33:46Z** | `entry_drag_audit` L10 | `entry_amend_timing` **~1802 ms** handler wall |
| **`drawings/event` (amend HTTP)** | **~11:33:51Z** | journal **8.52 s** (overlapped with `live/real/state` 8.52 s) | HTTP wall **>>** handler timing |
| `drawings/event` (other) | ~11:36:53Z | journal 12:36:53 | Not the cancel route |
| **Bybit order terminal (Cancelled)** | **11:36:58.896Z** | `line_delete_cancel` row.raw `updatedTime` | `CancelByUser`, price **0.05404** |
| **`entry_cancel_terminal_released` + `line_delete_cancel`** | **11:37:00Z** | `real_audit` L41–42 | `terminal_confirmed: true`, `released: true`, **1** cancel write |
| **HTTP `live/real/line/cancel`** | **~11:37:01Z** | journal 12:37:01 | No “slow request” warning (**< 5 s** wall) |
| Post-cancel `live/real/state` burst | 11:37:04Z+ | monitor tail ~1–3 s intervals | Polling after cancel |

**Exchange order lifetime (Bybit timestamps from cancel audit row):**

- `createdTime` → **11:32:14.407Z**
- `updatedTime` (cancel) → **11:36:58.896Z**
- **Lifetime ~284.5 s** (consistent with start → cancel span)

---

## 2. Current exchange & session state (read-only snapshot)

Taken after cancel, read-only tooling only.

| Check | Value |
|-------|--------|
| **Order ID g7** | `9493746c-ac75-4f4e-b245-3e279b27ea10` — **Cancelled** (audit + terminal row) |
| **Open orders** | `[]` (`fetch_open_orders`, writes disabled) |
| **`order_map`** | `{}` |
| **`entry_submit_status`** | `ENTRY_TERMINAL_CANCELLED` |
| **`pending_entry_session_active`** | `false` |
| **`real_session_active`** | `false` |
| **`entry_order_link_generation`** | **8** (bumped on release) |
| **`entry_coordination_revision`** | `g8|ENTRY_TERMINAL_CANCELLED|||0|2026-12-04T11:37:00Z` |
| **`entry_cancel_inflight` / `entry_amend_inflight`** | both `false` |
| **`disabled_line_refs`** | `["live-entry"]` |
| **`hlm_active_live_symbols.json` guard** | `{}` (no active guard) |
| **`live_real_state` overlays** | **0** HLM exit rows |
| **Server-side `append_hlm_exit_overlays` (sim path check)** | **No** `long_limit_real` / `long_limit_prepared` emitted |

Session file: `dashboard/research_charts/user_data/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json` (`updated_at` **11:37:00Z**, g7 archived in `terminal_entry_records`).

---

## 3. START latency

| Segment | Duration | Evidence |
|---------|----------|----------|
| `real_start_begin` → `main_long_open` | **~10 s** | Audit L37 → L38 |
| HTTP `POST /api/research/hlm/live/start` | **14.16 s** | journal 12:32:24 |
| Pre-start readiness (same request window) | **~1.85 s** `hlm.readiness`, **5** Bybit REST | `hlm.perf` 12:32:11 |
| Exchange create ACK in audit | `exchange_confirm.terminal_confirmed: false`, `timeout_no_terminal_proof` | `real_audit` L38 |
| **`entry_submit_status` after create** | **`UNKNOWN_RECONCILIATION_REQUIRED`** | Same row — order placed (**1 write**) but submit proof ambiguous |

**Why the line was not draggable immediately (code + logs, not speculation):**

`hlm_live_entry_overlay_v1.build_real_limit_entry_overlay` sets `metadata.draggable = false` unless **all** hold:

- `pending_entry_session_active(session)`
- matching **`open_row`** on exchange with open leaves qty
- not amend/cancel inflight  

Chart TRP blocks drag when `metadata.draggable === false` (`chart.js` pointer-down path).

After START, **`UNKNOWN_RECONCILIATION_REQUIRED`** still counts as pending (`hlm_live_pending_entry_v1`), but **binding** depends on `live/real/state` + `sync_pending_entry_order_binding` seeing the open order. Those polls logged **5–12 s** each and often ran **two at once**, so the UI could show a REAL line **locked** for a long interval before the first successful amend at **11:33:46Z** (~**84 s** after create log).

---

## 4. AMEND latency (generation 7 → 0.05404)

**Exchange / audit**

| Step | UTC | Writes |
|------|-----|--------|
| `entry_limit_amend_begin` | 11:33:45Z | — |
| `entry_limit_amend_ok` | 11:33:46Z | 1 |

**`entry_amend_timing` / drag audit L10** (handler monotonic marks, ms from handler entry):

| Phase | ms (cumulative mark) | Span ms |
|-------|----------------------|---------|
| Backend receive → lock | 0.03 | 0.02 |
| Pre-amend exchange read | 860.34 | **860.31** |
| Preflight | 1164.72 | **304.32** |
| Amend dispatch → ACK | 1473.15 | **308.03** |
| Exchange price confirmed | 1794.27 | **321.12** |
| Session + preview persist | 1802.30 | ~8 |
| **Handler wall (timing block)** | **~1802** | |
| REST reads / writes | **2** / **1** | |

**HTTP instrumentation (P1HE-GE):** journal records **`POST /api/research/drawings/event` 8.52 s** at **11:33:51Z**, overlapping **`live/real/state` 8.52 s**.  

**Gap ~6.7 s** between **~1.8 s** amend handler timing and **8.5 s** HTTP wall is **not** attributed inside `entry_amend_timing` marks (likely queue / lock wait before handler start, `workspace.snapshot`, and event-loop delay from concurrent slow requests). **`http_request_timing` was not persisted** to JSONL for this drag (only returned on HTTP body).

---

## 5. CANCEL latency

**Counts:** **1** `POST /api/research/hlm/live/real/line/cancel` (journal 12:37:01), **1** cancel exchange write (`actual_exchange_writes: 1` in audit).

| Step | Timestamp | Evidence |
|------|-----------|----------|
| User chart action (approx.) | ≥11:36:53Z | journal `drawings/event` (not cancel API) — **cancel click time not logged** |
| **Bybit cancel reflected** | **11:36:58.896Z** | `updatedTime` in terminal row |
| Backend terminal + release | **11:37:00Z** | `entry_cancel_terminal_released`, `line_delete_cancel`, `released: true` |
| HTTP response complete | **~11:37:01Z** | journal access log |

**Durations derivable from evidence:**

- **Exchange cancel processing (Bybit `updatedTime` vs backend audit):** ~**1.1 s** between exchange cancel timestamp and `11:37:00Z` backend terminal (includes history poll / terminal wait).
- **HTTP cancel route wall:** **< 5 s** (no slow-request warning; exact `http_request_timing` / `entry_cancel_timing` **not** in audit JSONL — only on HTTP response; not captured in monitor log).

**Cancel path (backend, from code + audit):** `cancel_line_order` → `serialized_setup` lock → `cancel_setup_order` → terminal via **`order_history`** → `apply_entry_cancel_terminal_outcome` → `atomic_release_mapped_entry` (confirmed by `released: true`, empty `order_map`, gen 8).

**Pre-cancel contention (correlation, not isolated causality):** 12:36:44 CET journal shows **two** concurrent `live/real/state` at **10.81 s** plus other 5.4 s requests immediately before cancel HTTP.

---

## 6. Why the REAL limit line can remain visible after successful cancel

### Confirmed facts (log proof)

1. **Not an active REAL overlay on server:** `live_real_state` returns **zero** exit overlays; coordination shows **`ENTRY_TERMINAL_CANCELLED`**, gen **8**, empty live entry IDs.
2. **Cancel lifecycle completed:** `line_delete_cancel` with `terminal_confirmed: true`, `released: true`; terminal archive for g7 at **11:37:00Z**.
3. **Line role when it was REAL:** drag/amend audit uses overlay id `hlm-exit:hlm-dogeusdt-baee881d:long_limit_real`, handler `live_real_entry_amend` — **not** `long_limit_prepared` for the post-start entry (prepared drags were earlier SIM-only).

### Root cause class (evidence-constrained)

The persistence users see is **inconsistent with backend overlay emission** and matches **frontend overlay lifecycle lag**:

- Cancel response sets `overlay_refresh: true` and bumps overlay fetch generation (`hlm_hedge_manager_v1.js` → `afterOverlayCoordinationRefresh` → `__researchRefreshOverlays`).
- Overlay reload uses `loadOverlays`; if `fetchGen !== hlmOverlayFetchGeneration(sym)` the handler **returns without** `syncOverlays` (`research_charts.js`), leaving the TRP **overlay registry** unchanged for that request.
- During this session, **`live/real/state`** repeatedly took **5–12 s**, with **duplicate in-flight** calls and a **429** rate limit at 12:35:41 CET — strong evidence of **HTTP / event-loop congestion** that delays or races overlay refresh **after** the server has already released the entry.

**Not supported by current server snapshot:** backend continuing to serve `long_limit_real` for g7; prepared-line resurrection from preview (session pending false, exclusivity strip on server build); uncleared `order_map` (empty).

**Operator check:** Inspect in-browser whether the stale line id is `hlm-exit:…:long_limit_real` vs a user `USER_DRAWING` hline; server state says HLM REAL should be gone.

---

## 7. Shared performance bottlenecks (ranked by measured impact)

Only items with **direct measurements** in this session are ranked as primary; others are **correlated** load, not proven single root cause.

| Rank | Bottleneck | Measured / observed | Source |
|------|------------|---------------------|--------|
| **1** | **Full `live/real/state` reconcile on hot UI path** | **5.35–12.27 s** per poll; **paired** duplicates; **429** at 12:35:41 | journal slow warnings + monitor |
| **2** | **Synchronous Bybit REST stacks** | Amend: **860 ms** pre-read + **304 ms** preflight + **~629 ms** write/confirm; START: **~10 s** begin→open; state polls bundle positions + open orders | `entry_drag_audit` L10; `real_audit`; `hlm_live_service_v1.live_real_state` |
| **3** | **HTTP wall vs handler wall mismatch** | Amend HTTP **8.52 s** vs handler **~1.8 s**; START HTTP **14.16 s** vs create span **~10 s** | journal vs audit timings |

**Correlated factors (not individually quantified as % of delay here):** `serialized_setup` lock for start/amend/cancel (amend shows `setup_lock_wait_ms: 0` on successful drag, but cancel/amend may wait behind other holders); `workspace.snapshot()` on `drawings/event`; overlapping **`live-charts/viewer/api/window` 11–22 s**; executor / single-worker event-loop blocking.

---

## 8. Exchange request counts (personal g7 session)

| Operation | Count | Order ref |
|-----------|-------|-----------|
| Create | **1** | `9493746c-…`, g7 @ 0.05445 |
| Amend | **1** | → 0.05404 |
| Cancel | **1** | terminal **Cancelled** |

---

## 9. Minimal shared correction proposal (read-only recommendation)

1. **Split “state poll” from “overlay truth”:** default chart polling to `light_amend_refresh` / coordination-only payloads; run full `reconcile_entry_lifecycle_session` on a throttled worker tick, not on every UI poll (addresses rank #1).
2. **Persist `entry_cancel_timing` + `http_request_timing` to `real_audit` / drag audit** for cancel and amend (gap prevented post-mortem of cancel marks this audit).
3. **Client hard purge on successful REAL cancel:** remove `hlm-exit:*:long_limit_real` from all pane registries immediately when `body.ok && released`, then async refresh (addresses §6 without waiting for contested overlay GET).

---

## Artifacts

| Artifact | Path |
|----------|------|
| REAL audit tail | `…/hlm_live_real_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl` (L37–42) |
| Drag audit tail | `…/hlm_entry_drag_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_entry_drag_audit.jsonl` (L8–10) |
| Session | `…/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json` |
| Monitor log | `hedge_line_manager_v1/reports/live_audit_runtime_p1hegg/monitor_20261204T112654Z.log` |

---

**Target status achieved:** `HLM_P1HEGH_COMPLETE_PERSONAL_LIVE_EXECUTION_AUDIT`