# HLM P1HE-GK — REAL Entry START Latency Root Cause Audit

**Status:** `HLM_P1HEGK_REAL_ENTRY_START_LATENCY_ROOT_CAUSE_VERIFIED`  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` — no code/deploy/session changes  
**Baseline preserved:** prod `76f65cdf` · tag `stable-hlm-real-entry-lifecycle-browser-verified-20261204` · verify doc `1fd1c06d`  
**Subject session:** generation **8** · order `7198b2a4-fdc8-4ff4-833d-1990df625727` · link `h:bb600d70:0eac0af7:g8`  
**Out of scope (unchanged):** amend / cancel paths — not modified or re-tested with new orders

---

## Executive summary

Personal REAL START latency is **not** dominated by Bybit `POST /v5/order/create` transport. For gen **8**, exchange **create ACK** occurs **~2.1 s** after `real_start_begin`; the handler then blocks **~8.0 s** in `resolve_order_terminal` waiting for a **terminal** outcome on a **New** limit order, producing `timeout_no_terminal_proof` and `UNKNOWN_RECONCILIATION_REQUIRED`. That **8 s post-ACK wait** plus **~1 s** pre-`real_start_begin` session work and **~2 s** create transport explains the measured **11.84 s** HTTP wall (**11800.98 ms** `execution_timing`). P1HE-GI already removed **~1.9 s** of duplicate FULL readiness on START (`FINALIZE_SYNC`, **0** Bybit REST in journal); the **~10 s** `real_start_begin` → `main_long_open` span is **unchanged across generations g2–g8** in `real_audit.jsonl`.

**Primary root cause (code + timestamp proof):** `_submit_out_from_central_result` → `_wait_for_order_terminal(..., timeout=8.0)` on limit create (`hlm_live_real_execution_v1.py` **36–41**, **97–110**).  
**Secondary (GH only):** FULL `hlm.readiness` pre-start (**~1.85 s**, 5 REST) when finalize was not SYNC-fast — mitigated in GI for synced previews.

Amend/cancel fast paths introduced in GI/GE **must not be regressed**; GL should add a **create-specific open-order confirm** (mirror `confirm_entry_limit_amend`) instead of reusing terminal polling for **New** limits.

---

## 1. Evidence sources (read-only)

| Source | Path / note |
|--------|-------------|
| REAL audit | `dashboard/research_charts/user_data/hlm_live_real_audit_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_audit.jsonl` L43–45 |
| HTTP / execution timing | L45 `operation: live_start`, journal slow warning |
| Journal | `journalctl --user -u dashboard.service` 2026-12-04 **13:01:22–13:01:34** CET |
| Monitor | `hedge_line_manager_v1/reports/live_audit_runtime_p1hegi/monitor_20261204T115900Z.log` L17–18 |
| Prior compare | `HLM_P1HEGH_COMPLETE_PERSONAL_LIVE_EXECUTION_AUDIT_REPORT.md` (gen 7) |
| GI finalize | `HLM_P1HEGI_EXECUTION_PRIORITY_AND_LIGHT_STATE_POLLING_REPORT.md` |
| Order Lab parity | `HLM_P1GB_EXECUTION_PARITY_MATRIX.md`, `bybit_order_execution_lab/docs/REAL_ORDER_VERIFICATION_MATRIX.md` |

---

## 2. Full START timeline (gen 8)

Clock: **UTC** for audit; **CET = UTC+1** for journal/monitor.

| Step | Label | Time (UTC) | CET (approx.) | Duration | Observability | Evidence |
|------|--------|------------|---------------|----------|---------------|----------|
| T0 | Personal START click | — | ~13:01:22 | — | **NOT_OBSERVABLE** | No client `performance.now` on start button |
| T1 | HTTP request receive | **~12:01:22.945Z** | 13:01:22.945 | 0 | **INFERRED** | Journal end 13:01:34.785 − **11.84 s** wall |
| T2 | Endpoint entry `live/start` | ~12:01:22.945Z | 13:01:22.945 | &lt;1 ms | **INFERRED** | Same as T1 |
| T3 | Serialized setup lock | +**1.97 ms** | — | **~0 ms wait** | **OBSERVED** | `execution_timing` `serialized_setup_lock_acquired` |
| T4 | `FINALIZE_SYNC` preview | 12:01:22.945Z | 13:01:22.945 | **0.17 ms** | **OBSERVED** | `hlm.perf` `finalize_mode: sync`, `bybit_rest_calls: 0` |
| T5 | Preview validation / bridge | 12:01:22.95 → 12:01:24Z | — | **~1.05 s** | **INFERRED** | Δ T1 → `real_start_begin` |
| T6 | `real_start_begin` (guard logged) | **12:01:24Z** | 13:01:24 | — | **OBSERVED** | `real_audit` L43 |
| T7 | Pre-create: dedup, snapshot, `rebuild_order_preparation` | 12:01:24 → 12:01:26.075Z | — | **~2.1 s** | **PARTIAL** | Δ to Bybit `createdTime` |
| T8 | `prepare_main_long_open` (local) | inside T7 | — | &lt;10 ms | **CODE** | No REST in `prepare_main_long_open` |
| T9 | `CentralOrderOperations` dispatch | inside T7 | — | included in **~2.1 s** | **CODE** | `dispatch_prepared_order` → Lab-equivalent create |
| T10 | `POST /v5/order/create` ACK | **12:01:26.075Z** | 13:01:26 | **~300–800 ms** transport (typical) | **OBSERVED** | Cancel row `createdTime` **1796385686075** |
| T11 | `_wait_for_order_terminal` (default **8.0 s**) | 12:01:26.075 → **~12:01:34Z** | — | **~7.9 s** | **INFERRED + CODE** | Δ ACK → `main_long_open`; matches timeout |
| T12 | `main_long_open` audit + session persist | **12:01:34Z** | 13:01:34 | — | **OBSERVED** | `real_audit` L44 |
| T13 | `sync_pending_entry_order_binding` | ≤12:01:34Z | — | included in tail | **CODE** | No extra terminal poll on START path |
| T14 | Entry coordination flags (client hints) | with HTTP body | — | — | **OBSERVED** | `pending_entry_session_active: true` in success payload |
| T15 | HTTP response complete | **~12:01:34.785Z** | 13:01:34.785 | **11800.98 ms** wall | **OBSERVED** | journal + `execution_timing` |
| T16 | REAL overlay visible | ~12:01:35Z | 13:01:35 | **NOT_OBSERVABLE** (paint) | **PARTIAL** | First `live/real/state` 200 @ 13:01:35 journal |
| T17 | REAL overlay **draggable** | **12:01:47Z** | 13:01:47 | **~13 s** after create log | **OBSERVED** | First `entry_drag_release` g8 @ 0.05434 |

**Cross-generation invariant:** every successful limit START in audit shows **`real_start_begin` → `main_long_open` ≈ 10 s** (g2–g8), independent of GI amend/cancel improvements.

---

## 3. START preflight — exchange reads (gen 8)

### 3.1 Observed on this START (journal + code path)

| Read / write | Endpoint (canonical) | Observed? | Purpose | Repeats | Cache | Seq/par | Safety |
|--------------|----------------------|-----------|---------|---------|-------|---------|--------|
| Preview finalize SYNC | — | **0 REST** | Revalidate preview without re-readiness | 1 | N/A | — | Blockers only |
| Open orders | GET open orders (via OM) | **YES** (code path) | Dedup / orphan assess | 1+ | Coalesce possible | Before create | Duplicate START / foreign order |
| Positions | GET positions | **LIKELY SKIPPED** | Variant A flat check | 0 if `exchange_snapshot_ref` | Preview ref | — | Adopt / variant |
| **Create** | **POST /v5/order/create** | **YES** | Place limit | **1 write** | — | After preflight | Core execution |
| Terminal poll loop | open + order history | **YES** (inferred) | Post-create “confirm” | Many until **8 s** | No | Sequential | Misapplied for **New** |
| Binding read | open orders | **OPTIONAL** | `sync_pending_entry_order_binding` | 0–1 | Reuses `open_rows` | After create | Draggable binding |

**Counts (gen 8, conservative):** REST **writes 1**; REST **reads ≥2** (minimum one open-order fetch + poll iterations) — **exact poll inventory NOT_OBSERVABLE** (no `rest_reads` on START today).

### 3.2 FULL readiness bundle (when not SYNC-fast — gen 7 / GH)

`fetch_exchange_bundle` (`hlm_live_exchange_bundle_v1.py` **13–44**): **5** logical reads — positions, open orders, wallet, instrument meta, public last/mark. GH journal: **`hlm.readiness` ~1850 ms**, **5** `bybit_rest_calls` inside START window (`HLM_P1HEGH` §3).

### 3.3 Already available before START (reuse candidates)

From SIM **`entry/prepare`** @ 13:00:53 CET and preview on disk:

- Strategy qty/price, instrument meta (local `get_instrument_meta` at prepare),
- `exchange_snapshot_ref` / readiness variant from earlier validate cycles,
- `sync_state: SYNCED` → GI **`FINALIZE_SYNC`** (confirmed **0** REST @ 13:01:22).

**Must stay fresh at START (safety):**

- Symbol guard / REAL arm flags (file + env),
- No concurrent HLM entry `order_map` conflict (**dedup** + open orders),
- Flat long or adopt path correctness (**positions** if cache stale or forced),
- Min notional / tick size (meta + price/qty — can reuse meta if age &lt; TTL),
- **`user_confirmed_real_start`** (personal authorization).

**Safe to reuse with short TTL (&lt;30–60 s) if SYNCED:**

- Open-order list for dedup only (not for post-create proof),
- Wallet / margin estimate for UI (not blocking create if already validated),
- Public mark for display.

---

## 4. Hidden waits — findings

| Mechanism | On START path? | Gen 8 impact | Evidence |
|-----------|----------------|--------------|----------|
| **`resolve_order_terminal`** | **YES — create** | **~8 s after ACK** | Code `hlm_live_real_execution_v1.py` **36–41**; audit `timeout_no_terminal_proof` |
| Terminal polling / `time.sleep(poll_sec)` | YES | Inside 8 s window | `hlm_live_order_terminal_v1.py` **51–122** |
| Fixed sleep (other) | NO | — | Not found on START hot path |
| `reconcile_pending_entry_session` 4 s terminal | **NO** on START | — | Only amend/state; START uses `sync_pending_entry_order_binding` only |
| Full-state `live/real/state` | **NO** inside START HTTP | — | Post-response polling; GI light poll |
| `rebuild_order_preparation` | YES | Small | Local + preview; part of ~2.1 s pre-ACK |
| Double FULL preview validation | **NO** (GI) | Saved ~1.9 s vs GH | `hlm.perf` finalize sync 0 REST |
| Serialized setup lock | YES | **~0 ms** wait | `execution_timing` |
| Session/preview persist | YES | **&lt;1 s** tail | Δ `main_long_open` → HTTP end |

**Design violation (documented):** A **New** GTC limit must not block on **terminal** resolution; GI already fixed this for **amend** via `confirm_entry_limit_amend` (`hlm_live_entry_amend_confirm_v1.py`); **create still uses terminal poll**.

---

## 5. Order Execution Lab comparison

| Layer | Order Execution Lab / `CentralOrderOperations` | HLM REAL START (gen 8) |
|-------|-----------------------------------------------|-------------------------|
| Transport | `place_limit_order` → single `POST /v5/order/create` | **Same** (`dispatch_prepared_order` → `long_limit_gtc`) |
| Typical transport latency | Personal audits: **sub-second to ~1 s** POST (`latency_ms` in lab matrix) | **~2.1 s** begin→ACK (includes HLM prep + RTT) |
| Post-ACK confirm | Lab records `order_id`, optional `post_trade.open_orders` — **no 8 s terminal wait** for New limit | **`_wait_for_order_terminal` 8.0 s** |
| Preflight | Minimal in lab UI | Cached snapshot + 1× open orders (gen 8); GH added **5×** FULL bundle |
| Session / pending model | N/A | `UNKNOWN` + pending session — **correct** safety; **wrong** wait primitive |
| HTTP/UI | Direct lab route | Dashboard `live_start` + overlay poll (**light** after GI) |

**Why HLM START ≫ lab “click → placed”:** almost entire gap is **HLM post-create terminal reconciliation**, not engine transport.

---

## 6. Phase budget table (measured vs optimizable)

Sorted by **descending time consumption** (gen 8).

| Phase | Current (measured / bound) | Optimizable? | P1HE-GL suggestion |
|-------|---------------------------:|:------------:|---------------------|
| Post-create `resolve_order_terminal` | **~8.0 s** (ACK → audit) | **YES — high** | Replace with `confirm_entry_limit_create`: 1× open-order row match on `orderLinkId`/price/qty, cap **≤1.25 s** (mirror amend confirm) |
| Create transport + OM dispatch | **~2.1 s** (begin→Bybit `createdTime`) | **PARTIAL** | Keep; shave prep overlap; optional single bundled pre-read |
| Pre-`real_start_begin` validation | **~1.0 s** | **PARTIAL** | Already SYNC-fast; add spans to locate remainder |
| FULL readiness (GH path) | **~1.85 s** (5 REST) | **DONE in GI** when SYNCED | Keep `FINALIZE_SYNC`; TTL stale guard only |
| Session + preview persist | **&lt;1 s** | LOW | Async non-critical preview patch if needed |
| Setup lock contention | **~0 ms** | — | No change |
| UI overlay draggable (post-HTTP) | **~13 s** to 1st amend (GI) | **LOW for START HTTP** | Separate binding UX; improved vs GH **~84 s** via light state |

**Realistic START HTTP target after GL (limit, flat, SYNCED preview):** **~2–4 s** (create RTT + fresh dedup read + open-order confirm + persist) — **not** sub-second unless exchange RTT is sub-second and confirm is single-shot. **1–2 s** may be achievable on ideal network with parallel pre-read + fast confirm, but should not be promised without measurement.

---

## 7. Top three bottlenecks (exact references)

1. **`_wait_for_order_terminal` on create** — `dashboard/research_charts/hlm_live_real_execution_v1.py` **27–41**, **97–110** (`timeout=8.0` default).  
2. **`resolve_order_terminal` poll loop** treating **New** as “wait until terminal or timeout” — `hlm_live_order_terminal_v1.py` **35–139** (`timeout` default 12.0; create uses 8.0).  
3. **(Historical / GH)** **`refresh_preview_exchange_state` → `fetch_exchange_bundle` (5 reads)** on non-SYNC start — `hlm_live_readiness_v1.py` **411–425**, `hlm_live_exchange_bundle_v1.py` **13–44**; mitigated by `live_start` **`FINALIZE_SYNC`** — `hlm_live_service_v1.py` **377–391**.

---

## 8. Minimal P1HE-GL implementation proposal (documentation only)

**Goal architecture:** START → **fresh safety-critical dedup reads** → **canonical create** → **open-order confirm (not terminal poll)** → session persist → HTTP 200 → client light state → draggable when `open_row` present.

### 8.1 Create confirm fast path (primary)

- Add `confirm_entry_limit_create(...)` alongside `confirm_entry_limit_amend` (`hlm_live_entry_amend_confirm_v1.py` pattern).  
- In `_submit_out_from_central_result`, if `orderType==Limit` and `retCode==0`: call create confirm with **provided or fetched** open orders; set `confirm.ok=True` when status **New** and price/qty/link match.  
- Map to `EXCHANGE_ACCEPTED` (not `UNKNOWN`) when confirm succeeds.  
- **Keep** `resolve_order_terminal` for **market** entry (fill expected) and **cancel** paths (12 s cancel already proven).

### 8.2 Preflight TTL (secondary)

- At START, if `exchange_snapshot_ref.checked_at` **&lt; 30 s** and `sync_state==SYNCED`: skip `reconcile_exchange_snapshot`; still **force** one fresh `fetch_open_orders` for dedup.  
- If TTL exceeded or `force_full_readiness` / not SYNCED: single `fetch_exchange_bundle` (not duplicate FULL inside `execute_start`).

### 8.3 Instrumentation (required for GL sign-off)

Extend `live_start` `execution_timing` with marks analogous to amend:

`finalize_ms`, `pre_start_reads_ms`, `create_dispatch_ms`, `create_ack_ms`, `post_create_confirm_ms`, `session_persist_ms`, `rest_read_count`, `rest_write_count`.

### 8.4 Explicit non-goals (do not touch)

- `submit_entry_limit_amend` / `confirm_entry_limit_amend` hot path  
- `live_real_line_cancel` terminal gating  
- Light `live/real/state` default  
- Exchange write guards, symbol guard, generation link IDs, UNKNOWN fail-closed for true ambiguity

---

## 9. Risks & regression tests (GL)

| Risk | Mitigation |
|------|------------|
| Accepting create without exchange row (race) | Confirm must fail closed → `UNKNOWN`; short bounded poll only |
| Duplicate START with stale open list | Keep `assess_entry_start_dedup` + **fresh** open orders at START |
| Market entry fill miss | Keep terminal poll for **market** only |
| Amend/cancel regression | Run existing `test_hlm_p1hegi_*`, `test_hlm_p1heg_real_entry_amend_fast_path_v1`, P1HE-GF cancel lifecycle |
| New START spans | Unit tests on mocked OM: limit create returns in **&lt;2 s** wall with New row present |

---

## 10. Data gaps (honest)

| Gap | Impact | GL instrumentation |
|-----|--------|---------------------|
| No per-REST log on START | Cannot enumerate poll iterations | `rest_read_count` in `execution_timing` |
| No `central_ops.latency_ms` in audit row | Transport vs wait split approximate | Append to `main_long_open` audit |
| T0 / overlay paint | UI not in server logs | Optional frontend `entry_start_frontend` JSONL |
| `find_limit_order` failures during poll | Explains `timeout_no_terminal_proof` vs `timeout_still_on_book` | Log `via` / last open snapshot in confirm |

Despite gaps, **ACK timestamp + 8 s code default + 10 s invariant** are sufficient for **ROOT_CAUSE_VERIFIED** on post-create terminal polling.

---

## 11. REST summary (gen 8 personal START)

| | Count |
|---|------:|
| Exchange **writes** | **1** (`POST /v5/order/create`) |
| Exchange **reads** (minimum) | **≥2** (pre-create open orders + poll); **exact poll count NOT_OBSERVABLE** |
| FULL bundle reads (finalize) | **0** (GI SYNC path) |

---

## 12. Status

**`HLM_P1HEGK_REAL_ENTRY_START_LATENCY_ROOT_CAUSE_VERIFIED`** — primary bottleneck is **post-create terminal wait on New limit orders**; GI removed duplicate FULL readiness; GL should implement **create open-order confirm** without altering amend/cancel paths.

**No implementation in P1HE-GK.** Stable recovery tag and production runtime untouched.