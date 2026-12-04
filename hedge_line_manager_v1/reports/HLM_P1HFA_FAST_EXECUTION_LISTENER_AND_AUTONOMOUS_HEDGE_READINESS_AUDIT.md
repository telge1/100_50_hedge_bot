# HLM P1HF-A — Fast Execution Listener & Autonomous Hedge Readiness Audit

**Status:** `HLM_P1HFA_FAST_EXECUTION_LISTENER_AND_AUTONOMOUS_HEDGE_READINESS_AUDIT_COMPLETE`  
**Production baseline (frozen entry):** `757911fd` · tag `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`  
**Policy:** `HLM_ENTRY_LIFECYCLE_FREEZE.md` — **no entry/amend/cancel changes in this audit**  
**Cursor:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` — no orders, no service start/stop, no restart  
**Audit date (UTC):** 2026-12-04

---

## Executive summary

HLM already embeds a **Bybit-compatible fast/full execution parser** and a **read-only private WS client** aligned with the canonical **MC-ORDER-02** probe. On production **:3000**, fill-driven hedge logic is **not autonomous**: long-fill promotion and hedge follow-ons are driven primarily by **`POST /api/research/hlm/live/real/state`** (browser polling) plus **REST** (`fetch_open_orders`, `resolve_order_terminal`, `reconcile_positions`). A **daemon WS thread** exists in code (`hlm_live_real_worker_bridge_v1`) but only starts when **`real_session_active`** and is **fed only when `process_real_worker_tick` runs** (same poll path). There is **no** separate `hlm_worker_main` / systemd worker unit in the current production tree; rebuild-era **D-WORKER** verified WS connect offline only. **Live exchange→HLM fill latency on production: not measured** (no setup-owned fills in prod audit JSONL). **P1HF-B** should **reuse** `hlm_fast_execution_v1` + `hlm_worker_ws_v1` + merge/ownership stack — **not** a second WS stack.

---

## 0. Entry lifecycle freeze (acknowledged)

| Constraint | Status |
|------------|--------|
| Frozen commit `757911fd` | **unchanged** |
| No entry/amend/cancel code edits | **this audit — reports only** |
| No production restart / session mutation | **respected** |

---

## 1. Fast execution infrastructure inventory

### 1.1 Canonical observe-only probe (pre-HLM, still valid reference)

| Item | Detail |
|------|--------|
| **Repository** | `pools+ob+delta_bot` |
| **Path** | `research/mc_order_02_fast_execution_probe.py` |
| **Report** | `research/mc_order_02_fast_execution_probe_report.md` |
| **Process model** | Standalone CLI (not dashboard); Ctrl+C clean exit |
| **WS URL** | `wss://stream.bybit.com/v5/private` (mainnet via MLB `load_settings`) |
| **Topic** | **`execution.fast.linear`** (account-wide linear executions) |
| **Account** | Same Bybit API env as **manual long box** / trading box (`BYBIT_API_KEY` / `SECRET` via `load_dotenv_chain`) |
| **Symbols** | **All linear symbols** on that account (not per-symbol subscribe) |
| **Order matching** | `orderId` → MLB `BoxSyncState.exchange_order_id` registry (re-read on each event) |
| **Writes** | **None** (no `StateStore.save`, no orders) |
| **Dedupe** | In-memory `seen_exec_ids` per process |
| **Partial fill** | `leavesQty` / `orderStatus` when present; fast topic often **`UNKNOWN`** |
| **Reconnect** | Backoff 5→60 s; `--ready-check` verified double READY |
| **REST after fill** | Optional single `get_long_position` / `get_short_position` (`--no-rest` to skip) |
| **Live latency** | **UNMEASURED** (no real fill during probe audit); self-test validates formulas only |
| **Doc map** | `spread_hlm_rebuild_dev/hedge_line_manager_v1/docs/FAST_EXECUTION_CANONICAL.md` (points here + HLM modules) |

### 1.2 HLM dashboard modules (production code @ `757911fd`)

| Module | Role |
|--------|------|
| `dashboard/research_charts/hlm_fast_execution_v1.py` | Parse `execution.fast(.linear)` + `execution.linear`; fields: `execId`, `orderId`, `orderLinkId`, `side`, `execQty`, `execPrice`, `execTime`, `seq`, optional `positionIdx` on full; **execId dedupe**; non-`Trade` → ignored |
| `dashboard/research_charts/hlm_execution_merge_v1.py` | Fast+full merge per `execId`; fee upgrade from full; `partial_label` |
| `dashboard/research_charts/hlm_worker_ws_v1.py` | Private WS client; **same auth pattern** as probe / `core.websocket_client` |
| `dashboard/research_charts/hlm_worker_engine_v1.py` | Ingest → ownership → ledger → accounting; position topic cache |
| `dashboard/research_charts/hlm_worker_ownership_v1.py` | `orderLinkId` → setup digest + action (`main-long-open`, `hedge-open-50`, …); unknown → **quarantine** |
| `dashboard/research_charts/hlm_recovery_v1.py` | Persistent **execId** dedupe per setup (`hlm_recovery/exec_dedupe_*.json`) |
| `dashboard/research_charts/hlm_worker_status_v1.py` | `status.json` under `{user_data}/hlm_worker/` |
| `dashboard/research_charts/hlm_worker_guard_v1.py` | Worker path cannot place orders unless explicit forbidden override |
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | Queue + optional **daemon WS thread** + `process_real_worker_tick` |

**WS subscriptions (HLM):** `execution.fast.linear`, `execution.linear`, `position.linear`, `order.linear` — **broader than probe** (probe: fast only).

### 1.3 Service / process status (read-only observation)

| Runtime | Fast execution WS | Notes |
|---------|-------------------|--------|
| **`dashboard.service` :3000** | **In-process, on-demand** | `HlmWorkerWsClient` started from `hlm_live_real_worker_bridge_v1._start_ws_listener_if_needed()` — **daemon thread** `hlm-live-real-ws`; gated by `HLM_LIVE_REAL_WORKER_LISTEN` (default **1**), `real_execution_armed()` |
| **Standalone HLM worker unit** | **Not present** on this branch | `hlm_worker_main.py` / `run_hlm_worker_dev.sh` exist in **rebuild** tree only (`HLM_D_WORKER_REALTIME_REPORT.md`) |
| **MC-ORDER-02 probe** | Separate CLI | Not running in production audit |

**Production MainPID `2502313` (observed):** no `hlm-live-real-ws` thread name in `ps` snapshot at audit time (expected when **no active `real_session`**).  
**On-disk `user_data/hlm_worker/status.json`:** shows WS **online** with `last_event_at` **2026-12-04T08:25:47Z**, `live_fill_processing`: **`LIVE_FILL_PROCESSING_PENDING`** — likely from an earlier dev/probe run, **not** proof of current :3000 listener without corroborating process state.

**API (auth):** `GET /api/research/hlm/worker/status` → reads `status.json` (`hlm_worker_status_v1.py`).

### 1.4 Event payload & distribution

| Field | Fast topic | Full topic | HLM consumer |
|-------|------------|------------|--------------|
| `execId` | yes | yes | Dedupe key (memory + persisted) |
| `orderId` | yes | yes | Binding / ownership |
| `orderLinkId` | yes | yes | Generation tag via compact `h:{digest}:{nonce}:gN` |
| `execQty` / `execPrice` | yes | yes | Ledger qty/price |
| `side` | yes | yes | Ledger |
| `positionIdx` | often missing on fast | yes | Full enrichment |
| Partial vs full | `partial_fill_label()` | richer | Merge book; fast-only may be **`UNKNOWN`** |
| Distribution | — | — | WS → in-proc queue → `HlmWorkerEngine.ingest_ws_message` → optional `worker_ingest` audit on tick |

**Duplicate protection:** (1) `classify_raw_execution` in-memory per message batch; (2) `ExecutionMergeBook.seen_exec_ids`; (3) `PersistedExecDedupe` on apply; (4) engine returns `"duplicate"` if re-seen.

**Reconnect:** `hlm_worker_ws_v1` — sleep `min(5 * reconnect_count, 60)`; **no gap replay** (Bybit does not replay missed private execs).

**Persistence:** Worker ledger `hlm_worker/ledger_{setup}.json`; recovery dedupe files; **not** the same files as `live_real_exec.json` session.

### 1.5 Historical tests & fill audits

| Source | What was verified |
|--------|-------------------|
| `mc_order_02` `--self-test` | Dedupe, UNMATCHED, partial labels on synthetic payloads, no order writes in source |
| `tests/test_hlm_worker_realtime_v1.py` | Fast→full and full→fast merge; `hedge-open-50` action mapping; duplicate execId; quarantine foreign links |
| `tests/test_hlm_auto_v2_matrix_v1.py` | `ingest_ws_message` / classify matrix |
| Mock P4 chain (`HLM_LIVE_P4_*`) | `MockExchangeBook.fill` emits fast+full; worker single apply |
| **D-WORKER live probe** (rebuild, 2026-11-30) | WS auth + 4 topics; **LIVE_FILL_PROCESSING_PENDING** (no owned fill) |
| **Production DOGE REAL audits (P1HE-G*)** | Create/amend/cancel only — **no fills**, **no `worker_ingest` events** in `real_audit.jsonl` |

**Real fill latency (exchange → WS → HLM):** **NOT AVAILABLE** on production path. Probe documents **UNMEASURED** for live fills; only synthetic self-test timing.

---

## 2. Current HLM long-fill detection (REAL)

### 2.1 Limit entry lifecycle (frozen @ GL)

After limit create with `EXCHANGE_ACCEPTED`:

1. **`pending_entry_session_active`** = true (`hlm_live_pending_entry_v1.py`) — `real_session_active` stays **false** until fill confirmed.
2. **Order map** `live-entry` holds `order_id` / `order_link_id` + **generation** in link (`gN`).
3. **Fill detection today (REST, not WS-first):**
   - `reconcile_pending_entry_session` / `live_real_state` path:
     - `sync_pending_entry_order_binding` (open orders)
     - `resolve_order_terminal` (poll order history, timeout **4.0 s** default / **0.35 s** interactive amend)
     - `executor.reconcile_positions` → **`long_qty`**
   - Promote when `long_qty > 0` or terminal status **filled** → `entry_submit_status` **`ORDER_CONFIRMED`**, `real_session_active` **true**, `get_engine()` registers worker symbol.
4. **Market entry** (non-limit): can set `real_session_active` earlier via `entry_allows_live_session` on accept statuses.

### 2.2 Worker / WS path (when session active)

| Step | Trigger | Function |
|------|---------|----------|
| WS connect | First `process_real_worker_tick` while armed | `_start_ws_listener_if_needed` |
| Drain queue | Same tick | `engine.ingest_ws_message` |
| Apply fill | Owned link + merge rules | `_require_full=True` in bridge → **fast-only waits for full** (or timeout stuck as `pending_full`) |
| Hedge defer | `allow_dependent` + armed | `activate_deferred_orders` inside tick |
| Dynamic exits | Accounting present | `sync_dynamic_exits_to_real_exchange` |

**Critical gap:** Pending-entry fill promotion **does not** subscribe WS wakeups; it relies on **`live/real/state`** calling `reconcile_pending_entry_session` when `pending` and `worker_tick` ≠ false.

### 2.3 Browser-triggered vs server-capable

| Capability | Runs without browser poll? |
|------------|----------------------------|
| Dashboard HTTP API / session files | **Yes** (process up) |
| `live/real/state` reconcile / worker tick | **No** — requires authenticated POST from client (panel ~5–20 s cadence when session active) |
| In-proc WS thread | **Theoretically yes** once started, but **queued messages processed only on worker tick** |
| Hedge `activate_deferred_orders` | **No** without worker tick path |
| Entry cancel/amend (frozen) | HTTP from UI |
| Flat reconcile (P1HE-C) | Same poll path + worker tick early hook |

**If browser closed / user logged out / PC off:** server may stay up, but **no fill promotion, no hedge dispatch, no worker drain** unless another client hits the APIs. **Not autonomous today.**

### 2.4 REST reconciliation roles

- Open orders: binding, amend preflight, pending display  
- Terminal resolver: cancel confirm, fill detection fallback  
- Positions: `long_qty` for promotion and `entry_allows_dependent_orders`  
- Full state bundle: throttled (~8× light poll or 20 s with active session per GI docs)

---

## 3. Fill-to-hedge lifecycle (desired vs present)

### 3.1 Desired chain (P1HF spec)

```
REAL long limit (pending) → fill event → verify orderId/link/gen → confirm long position
  → valid full hedge setup (not entry-only) → hedge open 50% from **actual long size**
  → canonical short stop-market conditional
```

### 3.2 Present building blocks (reuse)

| Step | Present? | Location |
|------|----------|----------|
| Fast fill event | **Parser yes**, **prod wiring partial** | `hlm_fast_execution_v1`, bridge queue |
| Order/gen verify | **Partial** | Session `order_map` + `entry_order_link_generation`; worker `classify_event_ownership` for compact links |
| Long position confirm | **REST yes** | `reconcile_positions`; worker `position.linear` cache |
| Entry-only guard | **Yes** | `hedge_auto_placement_allowed` / `is_entry_only_preview` / `user_confirmed_entry_only_no_hedge` |
| Hedge 50% qty from long | **Yes (rules)** | `hlm_live_qty_state_v1.resolve_action_qty` — uses **`snap.long_qty`** with cap vs `q0_eff`; partial long → `min(need, initial_hedge_qty(long))` |
| Short stop-market prep | **Yes** | `hlm_live_conditional_prepare_v1.prepare_sell_stop_market_conditional` |
| Deferred place after fill | **Yes** | `activate_deferred_orders` → `run_deferred_submissions` (not at START) |
| WS-driven pending promotion | **No** | Gap |

### 3.3 Edge cases (code awareness / gaps)

| Case | Current behavior | Risk |
|------|------------------|------|
| Partial fills | REST `long_qty` + terminal; fast `partial_label` often UNKNOWN | Hedge sizing must use **position qty**, not single exec slice — qty_state already oriented to long size |
| Multiple exec events | Dedupe by `execId`; merge book | OK if all paths use same dedupe |
| Duplicate WS events | Ignored | OK |
| Fill during amend | Amend preflight checks `filled` / terminal | Race: REST vs WS ordering — needs single **serialized_setup** + idempotent promotion (**partially present**) |
| Fill during cancel | Cancel terminal path wins in reconcile | Must not hedge after release — session flags / `entry_cancelled` |
| WS reconnect gap | Missed events | **REST fallback required** (already in pending reconcile; must run on schedule without browser) |
| Lost events | Same | Periodic full reconcile |
| External position close | `flat_position_reconcile` (P1HE-C) | OK for session release; hedge must not fire |
| Entry-only chart | `hedge_not_configured` blocks defer | **Required** — keep |

---

## 4. Browser-independent execution — evidence matrix

| Scenario | Entry frozen path | Fill → hedge |
|----------|-------------------|--------------|
| Browser closed, dashboard up | Session files persist; **no automatic polling** | **Stalled** |
| Logged out | 401 on APIs | **Stalled** |
| Computer off | No process | **Stalled** |
| Client disconnected, server up | Same as browser closed | **Stalled** |
| WS brief drop | Reconnect in `hlm_worker_ws_v1`; **missed fills not replayed** | Needs **REST catch-up** on timer |

**Conclusion:** Execution monitoring and hedge follow-on are **browser-coupled** via `live/real/state`. WS is **auxiliary** and **tick-coupled**.

### 4.1 Minimal persistent worker proposal (P1HF-B, design only)

**Goal:** One logical runtime, **reuse existing modules**, no parallel WS.

1. **Process:** Either  
   - **(A)** extend `dashboard.service` with a **dedicated asyncio task** started at app boot (not only on `real_session_active`) that runs `HlmWorkerWsClient` + dispatches to sessions by symbol/registry, **or**  
   - **(B)** restore **singleton** `hlm_worker_main` + `run_hlm_worker_dev.sh` pattern from D-WORKER, communicating via **same user_data** ledger + a **lightweight wake channel** (file marker or internal queue) consumed by dashboard on next request.  
   **Recommendation:** **(A)** for production :3000 single-unit policy — fewer moving parts; still use `hlm_worker_ws_v1` unchanged.

2. **Wake rules (read-only ingest, writes only via existing REAL gates):**  
   - On owned **main-long-open** exec: enqueue **pending promotion** job keyed `(symbol, live_setup_id, entry_order_link_generation)`.  
   - Do **not** call hedge submit until: `ORDER_CONFIRMED`, `hedge_auto_placement_allowed`, fresh **position read**, symbol guard, `entry_allows_dependent_orders`.

3. **Poll complement:** Background **REST reconcile** every N s for **active HLM-owned sessions only** (pending or real), independent of browser — reuse `reconcile_pending_entry_session` / flat reconcile **without touching frozen amend/cancel modules**.

4. **No new WS topics** unless audit proves insufficiency.

**Explicitly out of scope for P1HF-B design:** changing entry create confirm, amend, or cancel (freeze).

---

## 5. Security requirements mapping

| Requirement | Present | Gap |
|-------------|---------|-----|
| Idempotent fill handling | execId dedupe + ledger | Tie promotion to **generation** in session doc |
| Unique event association | orderLinkId ownership | Pending entry must match **live-entry** map + gen |
| Generation isolation | `entry_order_link_generation` in session | Worker must reject stale gen fills |
| No duplicate hedge orders | deferred submit + order map | Needs idempotent **hedge-open-50** submit token |
| Symbol guard | `hlm_active_live_symbols.json` | Preserve on autonomous path |
| Write guards | `real_execution_armed`, `assert_hlm_state_write_allowed` | Worker remain read-only; writes only through existing REAL session |
| Fresh position confirm | reconcile_positions | Mandatory before hedge dispatch |
| REST fallback on WS loss | reconcile paths exist | Must run **without browser** |
| No retry of unclear writes | fail-closed patterns in entry submit | Extend to hedge dispatch |
| Crash recovery | session JSON + worker ledger + dedupe files | Document replay order on startup |

---

## 6. Performance

| Measurement | Value |
|-------------|--------|
| Exchange → WS receive (MC probe, live) | **UNMEASURED** |
| WS receive → local classify (probe self-test) | Formulas verified; not prod SLA |
| GJ/GI/GL REAL **entry** HTTP | Documented in P1HE reports — **not fill path** |
| Fill → hedge (prod) | **NOT OBSERVED** |

**Future P1HF-B metrics (separate benchmark):** exchange `execTime` → WS receive → HLM handler → position confirm → hedge prepare → dispatch → ACK. No latency promises in this audit.

---

## 7. Reusable vs missing components

### Reusable (do not duplicate)

- `mc_order_02_fast_execution_probe.py` — operational reference, auth, topic choice  
- `hlm_fast_execution_v1.py` / `hlm_execution_merge_v1.py` / `hlm_worker_ownership_v1.py`  
- `hlm_worker_ws_v1.py` — subscriptions + reconnect  
- `hlm_worker_engine_v1.py` + `hlm_recovery_v1.py`  
- `hlm_live_real_worker_bridge_v1.py` — queue + tick integration (extend wake, do not rewrite parser)  
- Hedge prep: `hlm_live_qty_state_v1`, `hlm_live_conditional_prepare_v1`, `activate_deferred_orders`  
- Safety: `hlm_live_entry_preparation_v1`, symbol guard, write guards  

### Missing / incomplete for autonomous hedge

1. **Browser-independent session reconcile loop** for pending + active REAL sessions.  
2. **WS event → pending promotion** (without waiting for chart poll).  
3. **Production-verified live fill** through worker into REAL session (status still **LIVE_FILL_PROCESSING_PENDING**).  
4. **Standalone worker packaging** on production branch (optional if dashboard task chosen).  
5. **End-to-end prod audit** for hedge-open-50 after real fill (only mock/P4 tests today).  
6. **Fast-only apply policy** for *latency* vs current `_require_full=True` in bridge (trade-off: speed vs fee/positionIdx) — decision needed in P1HF-B, not implemented here.

---

## 8. Minimal P1HF-B implementation plan

| Phase | Deliverable | Touches freeze? |
|-------|-------------|-----------------|
| **B1** | Design doc + feature flag `HLM_LIVE_FILL_WAKE_V1` default off | **No** entry/amend/cancel |
| **B2** | Dashboard background task: run existing `HlmWorkerWsClient`; on owned main-long-open fast+full, enqueue reconcile job | **No** |
| **B3** | Timer-driven `reconcile_pending_entry_session` for all `hlm_session_owned` symbols (REST only) | **No** |
| **B4** | After promotion + `hedge_auto_placement_allowed`, call existing `process_real_worker_tick` / `activate_deferred_orders` with **fresh position** | Hedge path only |
| **B5** | Audit JSONL: `fill_wake_timing`, `worker_ingest`, hedge dispatch timings | Observability |
| **B6** | Paper/demo fill on mock port OR controlled live fill **operator-only** — measure latencies | Exchange by operator, not Cursor |

### Regression tests (P1HF-B)

- All frozen entry tests (`test_hlm_p1hegl_*`, amend/cancel suites) — **must pass unchanged**  
- `test_hlm_worker_realtime_v1.py` + P4 mock fill matrix  
- New: pending session promoted on injected fast+full messages **without** HTTP poll  
- New: entry-only preview → **no** `activate_deferred_orders`  
- New: duplicate execId → single hedge attempt  
- New: fill during cancel → terminal release wins, **zero** hedge writes  
- New: WS disconnect → REST promotion on timer  

### Risks

| Risk | Mitigation |
|------|------------|
| Breaking frozen entry path | B1–B3 read-only or post-create only; code review against `HLM_ENTRY_LIFECYCLE_FREEZE.md` |
| Duplicate hedge on partial fills | Gate on session gen + idempotent defer map |
| Fast-only without full | Keep merge policy explicit; prefer full before hedge write |
| Second WS connection load | Single client multiplexer per account |
| Browser + background double tick | Single `serialized_setup` per symbol (existing) |

---

## 9. Related documents

- `HLM_HEDGE_DEVELOPMENT_PREREQUISITES.md`  
- `HLM_ENTRY_LIFECYCLE_FREEZE.md`  
- `HLM_LIVE_P4_EXECUTION_WORKER_INTEGRATION_REPORT.md`  
- `HLM_LIVE_P5C_FINAL_V1_TECHNICAL_ACCEPTANCE_REPORT.md` (§ fast execution)  
- `HLM_D_WORKER_REALTIME_REPORT.md` (rebuild WS verify)  
- `pools+ob+delta_bot/research/mc_order_02_fast_execution_probe_report.md`

---

**Audit complete:** `HLM_P1HFA_FAST_EXECUTION_LISTENER_AND_AUTONOMOUS_HEDGE_READINESS_AUDIT_COMPLETE`