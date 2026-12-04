# P1HE-F — REAL Entry Amend End-to-End Latency Audit (read-only)

**Status:** `HLM_P1HEF_REAL_ENTRY_AMEND_LATENCY_AUDIT_COMPLETE`  
**Production:** commit `2f3d4398` · MainPID `2445505` (user test window logged on prior PID `2429138` @ 09:17–09:20 UTC+3 server local)  
**Symbol / setup:** `DOGEUSDT` · `hlm-dogeusdt-baee881d-live` · entry gen **g4**  
**Mode:** read-only · `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` · no reproduction writes  

---

## Executive summary

The personal session (**g4**, order `ca92d3bf-8c01-48e5-acf2-16558d604be1`) shows **one** audited `POST /v5/order/amend` (0.05403 → **0.05378**), exchange `retCode=0`, **~301 ms** transport in `central_ops.latency_ms`. The HTTP drag handler nonetheless held the browser request for **~8 s** (audit `entry_limit_amend_begin` → `entry_limit_amend_fail` @ second resolution) because **`submit_entry_limit_amend` runs `_wait_for_order_terminal` (8.0 s timeout)** after a successful amend — inappropriate for a still-open limit order.

**Before** that REAL amend, the chart emitted **three** `prepared_entry_drag` FULL validation cycles (**328–812 ms** each in `hlm.perf`), which add perceived latency but **zero** exchange writes.

**Two exchange price states** the user may have observed: **CREATE** @ 0.05403 + **one AMEND** @ 0.05378 — not two separate amend POSTs in production audit for g4.

---

## 1. Identified personal operations (g4 session)

### 1.1 Order placement (context)

| Field | Value |
|--------|--------|
| Event | `main_long_open` @ `2026-12-04T09:17:16Z` |
| Order ID | `ca92d3bf-8c01-48e5-acf2-16558d604be1` (stable across amends) |
| OrderLinkID | `h:bb600d70:b559e354:g4` |
| Qty | **200** |
| Initial limit | **0.05403** |
| API | `POST /v5/order/create` (limit GTC, idx 1) |
| Amend / Cancel | **0** at placement |
| `actual_exchange_writes` | **1** |

### 1.2 “Drag 1” — REAL audit trace (best match: **prepared-overlay** path, not exchange)

| Field | Value |
|--------|--------|
| Drag audit | `entry_drag_release` @ `2026-12-04T09:17:19Z` |
| Handler | `prepared_entry_limit_drag` · overlay `long_limit_prepared` |
| Requested price | ~0.05379 |
| Exchange writes | **0** |
| Outcome | `stale_prepared_overlay_after_real_start` → chart rollback |
| REAL amend | **not invoked** |

**Additional prepared-path cycles (journal, no amend audit):**

| Wall time (local) | `hlm.preview_synced` ms | `bybit_rest_calls` | `preview_revision` |
|-------------------|-------------------------|--------------------|--------------------|
| 09:18:54 | 371.68 | 0 | 18 |
| 09:19:30 | 328.85 | 0 | 19 |
| 09:19:45 | 811.68 | 1 | 20 |

These align with `reason: prepared_entry_drag` and `schedule_full_validate` (0.45 s debounce + FULL finalize).

### 1.3 “Drag 2” — REAL limit amend (only **logged** exchange amend for g4)

| Field | Value |
|--------|--------|
| Drag audit | `entry_drag_release` @ `2026-12-04T09:19:57Z` (same second as amend end) |
| Handler | `live_real_entry_amend` · overlay `long_limit_real` |
| Old confirmed (session) | **0.05403** |
| Requested | ~0.053781 → rounded **0.05378** |
| Audit begin / end | `entry_limit_amend_begin` **09:19:49Z** → `entry_limit_amend_fail` **09:19:57Z** |
| Order ID | unchanged `ca92d3bf-…` |
| Mechanism | **`POST /v5/order/amend`** (not cancel/replace) |
| `retCode` / `retMsg` | **0** / **OK** |
| `central_ops.endpoint` | `/v5/order/amend` |
| `central_ops.latency_ms` | **300.72** |
| Create / cancel requests | **0** |
| `actual_exchange_writes` | **1** |
| HLM session outcome | `UNKNOWN_RECONCILIATION_REQUIRED` (post-amend terminal poll failed) |
| Exchange book (read-only GET realtime, post-audit) | `price: 0.05378`, `updatedTime: 1796375989619` (matches amend ACK ms) |

### 1.4 Second REAL drag?

Production logs contain **no** second `entry_limit_amend_begin` and **no** second `long_limit_real` `entry_drag_release` for g4. A second REAL drag during `entry_amend_inflight` would be blocked (`hlm_live_real_session_v1.py` ~507–508). **If** the user moved the line twice on the REAL overlay, only **one** amend POST is attributable in audit; the other may have been prepared-overlay attempts or the initial **create** price change vs **one** amend.

Reference (earlier gen **g3**, not g4): amend **08:24:20Z–08:24:24Z** (`entry_limit_amend_ok`, 0.05415→0.055, 4 s audit span).

---

## 2. End-to-end latency tables

**Evidence resolution:** Production audit `ts` fields are **UTC seconds only**. Sub-second breakdown comes from `central_ops.latency_ms`, Bybit `time` fields, and `hlm.perf` journal lines where noted.

### 2.1 REAL amend drag (g4, 09:19:49–09:19:57Z)

| Stage | Drag 1 (prepared 09:17:19 / sync 09:19:30) | Drag 2 (REAL amend 09:19:49–57) | Evidence |
|-------|--------------------------------------------|----------------------------------|----------|
| T0 Browser mouse release | NOT_OBSERVABLE | NOT_OBSERVABLE | No client perf log |
| T1 Frontend dispatch | NOT_OBSERVABLE | NOT_OBSERVABLE | — |
| T2 Backend received | NOT_OBSERVABLE | NOT_OBSERVABLE | — |
| T3 Preflight start | N/A (blocked prepared) | NOT_OBSERVABLE | — |
| T4 Exchange snapshot start | ~09:19:29 (`hlm.reprepare` sync) | Inside `reconcile_pending_entry_session` before begin | Journal + code path |
| T5 Snapshot complete | **~329 ms** (`preview_synced` 09:19:30) | NOT_OBSERVABLE (sub-second) | `hlm.perf` |
| T6 Bid/ask validation | NOT_OBSERVABLE | NOT_OBSERVABLE (drag audit `best_bid/ask: null`) | drag audit JSONL |
| T7 `CentralOrderOperations.amend_order` start | **0 writes** | NOT_OBSERVABLE | — |
| T8 `POST /v5/order/amend` dispatch | — | **~301 ms** | `result.central_ops.latency_ms` |
| T9 Exchange ACK | — | **~301 ms** (same) | `retCode 0`, Bybit `time` 1796375989618 |
| T10 Price change on book | — | **Confirmed** @ 0.05378 | GET `/v5/order/realtime` read-only |
| T11 Backend HTTP response | ~329 ms (prepared sync path) | **~8000 ms** (audit Δ 49→57 s) | Audit + blocking `sendJson` |
| T12 Overlay refresh | `refreshOverlaysVisible` after response | **+ post-response**: `refreshOverlaysVisible` + `refreshRealState` | `research_charts.js` ~10266–10268; journal **09:20:00** `hlm.readiness` **2406 ms**, 5 Bybit calls |

### 2.2 Observed totals (honest)

| Path | Observable backend-bound time | User-perceived (includes UI refresh) |
|------|------------------------------|--------------------------------------|
| Prepared drag FULL sync (09:19:30) | **~329 ms** perf span | Higher if debounce 0.45 s + overlay refresh |
| REAL amend (g4) | **~8 s** HTTP hold + **~301 ms** exchange | Plus **~2.4 s** readiness on follow-up poll (09:20:00 journal) |

---

## 3. REST / exchange reads (REAL amend path — reconstructed from code + logs)

Per `execute_main_entry_limit_amend` (`hlm_live_real_session_v1.py` ~503–645) and `submit_entry_limit_amend` (`hlm_live_real_execution_v1.py` ~233–292):

| Phase | Private GET / POST | Notes |
|-------|-------------------|--------|
| `reconcile_pending_entry_session` | `fetch_open_orders`, **terminal poll up to 4.0 s** (`resolve_order_terminal`), `reconcile_positions` | **Sequential**; runs **before every amend** |
| Preflight | `fetch_open_orders` again, `/v5/market/tickers` (bid/ask) | `entry_amend_preflight` + `fetch_limit_amend_quote_snapshot` |
| Write | **1×** `POST /v5/order/amend` | **~301 ms** measured |
| Post-amend confirm | **Poll loop up to 8.0 s**: `find_limit_order` (2.0 s inner timeout), `fetch_order_history`, sleep **0.35 s** | Expects **terminal** state; open limit stays **New** → **full timeout** |

**Public GET:** ticker for bid/ask (may use OM `_get`).

**Duplicates:** open orders fetched **≥2×** per amend; terminal resolution **twice** (4 s pre + 8 s post).

**Cache:** `schedule_full_validate` may use `use_exchange_cache=True`; amend path does **not** use cache for reconcile/preflight.

**Concurrency:** `serialized_setup` lock (`hlm_live_worker_queue_v1.py` ~25–32) serializes amend vs other worker ops on same setup — wait **NOT_OBSERVABLE**.

**Post-drag frontend:** `refreshRealState` triggers FULL readiness (**2406 ms**, 5 REST calls @ 09:20:00).

---

## 4. Frontend & worker

| Mechanism | Finding |
|-----------|---------|
| Debounce | `schedule_full_validate` **0.45 s** (`hlm_live_sync_coordinator_v1.py` ~17) for prepared drags |
| Mouse release | `chart.js` `emitDrawing` → `research_charts.js` `sendJson(/api/research/drawings/event)` — **awaits full backend** |
| Drawing persist | Exit drag goes through `handle_exit_chart_event` — not separate `persist_drawings` before amend |
| Blocking UI | `await sendJson` holds until amend returns (~8 s) |
| Overlay refresh | `refreshOverlaysVisible()` + `HlmHedgeManager.refreshRealState` after REAL amend even on failure |
| Worker tick | Not on critical amend path; `live_real_state` polling can run in parallel (5-call readiness @ 09:20) |
| Pool refresh | Not implicated in amend handler |
| Prepared vs REAL | User hit **stale prepared overlay** first; REAL path used only on `long_limit_real` overlay |

---

## 5. Comparison with Order Execution Lab

| Layer | Lab / `order_engine` | HLM REAL entry amend (production) |
|-------|---------------------|-----------------------------------|
| Transport | `amend_order` → single `_post /v5/order/amend` (`order_engine/amend_v1.py` ~14–36) | Same via `CentralOrderOperations.amend_order` |
| Typical transport | Dry-run / isolated tests report **~sub-second** POST latency | **300.72 ms** (this amend) |
| Post-ACK | Lab does not attach **8 s terminal poll** for amend | HLM `submit_entry_limit_amend` lines **280–291** |
| Pre-REST | Minimal in lab | **4 s** pending reconcile + open orders + positions + ticker |

**Latency buckets (g4 REAL drag):**

| Bucket | Estimate |
|--------|----------|
| Pure exchange amend transport | **~301 ms** (observed) |
| HLM preflight + reconcile | **Up to ~4 s** (code timeout; not separately logged) |
| HLM post-amend “terminal” reconciliation | **~8 s** (audit wall Δ ≈ timeout) |
| UI follow-up `refreshRealState` | **~2.4 s** (journal 09:20:00) |
| **User-perceived drag** | **Dominantly backend HTTP ~8 s** + refresh |

---

## 6. Top three time consumers (g4 REAL amend)

1. **`_wait_for_order_terminal` after amend** — `hlm_live_real_execution_v1.py` **280–291** (`timeout=8.0`) — waits for terminal state though amend leaves order **New**.
2. **`reconcile_pending_entry_session` before amend** — `hlm_live_real_session_v1.py` **510–518** → `resolve_order_terminal` **4.0 s** — `hlm_live_pending_entry_v1.py` **272–278**.
3. **Post-response `refreshRealState` FULL readiness** — frontend `research_charts.js` **10267–10268** → journal `hlm.readiness` **2406 ms** @ 09:20:00.

Exchange POST itself is **not** the bottleneck.

---

## 7. Minimal optimization proposal (documentation only — no code in P1HE-F)

1. **Amend-specific confirm:** After `retCode=0`, confirm with **single** `GET /v5/order/realtime` (or open-order row) that `price` matches rounded target — **do not** call `resolve_order_terminal` (8 s) for limit amend.  
   - **Keep:** `assert_hlm_exchange_write_guard`, dual REAL env, `entry_amend_preflight` bid/ask immediate-execution check, `serialized_setup`, idempotent price-unchanged skip.
2. **Trim pre-amend reconcile:** For `pending_entry` amend only, skip the **4 s** `resolve_order_terminal` probe or cap at **≤500 ms** when `entry_submit_status` already `EXCHANGE_ACCEPTED` / order ID bound.  
   - **Keep:** open-order ownership match, inflight guard, fill detection before amend.
3. **Deduplicate GETs:** Reuse one `fetch_open_orders` snapshot for reconcile + preflight.  
4. **Frontend:** Return HTTP 202 after amend ACK + run confirm in background; or call **light** real state endpoint after amend instead of FULL readiness (2406 ms).  
5. **Prepared overlay:** After REAL start, hide/disable `long_limit_prepared` faster to avoid **328–812 ms** dead-end drags (09:17:19 / journal cycles).

---

## 8. Diagnostic instrumentation proposal (no production change in P1HE-F)

Add **structured span JSONL** (one line per drag) with **monotonic ms**:

- `client_release_ts`, `fetch_start`, `server_received_ts` (middleware)
- `reconcile_ms`, `preflight_ms`, `amend_post_ms`, `post_confirm_ms`
- `rest_call_inventory`: `[{endpoint, latency_ms, parallel_group}]`
- `outcome`, `order_id`, `price_before`, `price_after_exchange`

Correlate with existing `hlm.perf` `request_id` on amend path (currently missing on amend @ 09:19:58 preflight).

---

## 9. Code references

| File | Function / area | Lines (approx.) |
|------|-----------------|-----------------|
| `hlm_exit_service_v1.py` | `handle_exit_chart_event` → `live_real_entry_amend` | 328–383 |
| `hlm_live_real_session_v1.py` | `execute_main_entry_limit_amend` | 487–645 |
| `hlm_live_real_execution_v1.py` | `submit_entry_limit_amend`, `_wait_for_order_terminal` | 233–291, 97–111 |
| `hlm_live_pending_entry_v1.py` | `reconcile_pending_entry_session` + 4 s terminal | 230–336 |
| `hlm_live_entry_amend_v1.py` | `entry_amend_preflight` | 59–135 |
| `hlm_limit_amend_quotes_v1.py` | `fetch_limit_amend_quote_snapshot` | 63–80 |
| `hlm_live_order_terminal_v1.py` | `resolve_order_terminal` poll loop | 35–120 |
| `order_engine/amend_v1.py` | Lab transport | 14–36 |
| `static/js/research/research_charts.js` | HLM exit drag `await sendJson` | 10145–10268 |
| `hlm_entry_drag_audit_v1.py` | `entry_drag_release` audit | 24–68 |

---

## 10. Safety / scope

- **No exchange writes** performed during this audit.
- Session unchanged; no chart mutations.
- Findings are diagnosis-only; implementation is a follow-up phase.

**Verified:** 2026-12-04 (production logs + read-only Bybit GET).