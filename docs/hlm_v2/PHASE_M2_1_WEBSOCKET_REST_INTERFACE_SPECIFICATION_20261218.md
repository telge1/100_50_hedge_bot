# HLM V2 — Phase M2_1: Architecture interface specification (read-only)

**Date:** 2026-12-18  
**Protocols:** Global **V1.0.2**, HLM Master Operating Protocol **V5**, **CONTROLLED** — **READ_ONLY_ANALYSIS** only.  
**Canonical DEV:** `feature/hlm-modular-v2-v1` @ `/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev`.  
**Production byte authority:** `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`  
**Immutable recovery reference:** `b624027770272e868d131dd722fd29a9e4d2ddb8` (tag `HLM_V2_C01_C02_C03_REAL_PARTIALLY_PERSONALLY_VERIFIED_20261218` where applicable)  
**Architecture audit anchor:** `524a489cb034c14bdcb0e59af897ddc4ee8613f0`

**Functional status (unchanged):** `HLM_V2_CONSOLIDATED_SOURCE_QA_PENDING` — this document is **interface analysis only**; not functional verification, not production acceptance, not M3 implementation approval.

**Preservation:** Extracted from operator-reviewed M2 interface analysis session (Cursor agent transcript `1f9db94e-b7f2-49ac-b37f-7cde2ad9d03f`). Wording preserved; do not treat as DEV_VERIFIED.

**STOP** — await joint architecture review before M3.

---

# HLM V2 — M2.1: Existing WebSocket and REST interface specification

Bounded description of **productive** exchange interfaces on the frozen hybrid production tree. Distinct from M0–M1C architecture audits.

---

## 1. WebSocket interface

### 1.1 Public market data

| Component | Source | Role |
|-----------|--------|------|
| **Reference price (productive)** | `dashboard/research_charts/hlm_instrument_precision_v1.py` — `fetch_linear_last_price_public` | **REST**, not WS: `GET /v5/market/tickers` (`category=linear`, `symbol`). Returns `Decimal` last price or `None`. |
| **Instrument meta (productive)** | Same module — `fetch_linear_instrument_public`, `get_instrument_meta` | **REST**: `GET /v5/market/instruments-info?category=linear&symbol=…`. Cached in-process (`_INSTRUMENT_CACHE`). |
| **Bundle consumer** | `hlm_live_exchange_bundle_v1.fetch_exchange_bundle` | Calls public meta + mark with optional `hlm_bybit_read_coalesce_v1.coalesced_read`. |
| **Modular public WS package** | `src/hlm/exchange/bybit/websocket/public/*` (`rest_ticker_adapter`, `in_memory`, `normalize`) | **Not** wired as a persistent productive public WS listener on the dashboard worker path (B1: no `wss://…/public` in `hlm_autonomous_worker_v1` / `hlm_worker_ws_v1`). |
| **Non-productive** | `dashboard/research_charts/ob_full_lifecycle.py` (`BYBIT_WS_URL` public linear) | Research / collector tooling, not REAL worker hot path. |

**Summary:** Productive “market data” for HLM planning and preflight is **public REST** (tickers + instruments-info), consumed by preview/preflight/bundle modules—not a backend public WebSocket subscription.

---

### 1.2 Private WebSocket (productive)

#### Transport and subscription

| Field | Detail |
|--------|--------|
| **Client** | `dashboard/research_charts/hlm_worker_ws_v1.py` — `HlmWorkerWsClient`, `hlm_ws_topics()`, `auth_message`, `subscribe_message`, `ping_message` |
| **URL** | `wss://stream.bybit.com/v5/private` (mainnet) or testnet variant via `BYBIT_ENVIRONMENT` |
| **Auth** | `op: auth`, HMAC-SHA256 over `GET/realtime{expires}` |
| **Subscribed topics (default)** | `position.linear`, `order.linear`, `execution.linear` |
| **Optional** | If `HLM_WS_FAST_EXECUTION_ENABLED=1`: prepends `execution.fast.linear` |
| **Readiness constants** | `hlm_private_ws_readiness_v1.py`: `REQUIRED_POSITION_TOPIC`, `REQUIRED_ORDER_TOPIC`, `EXEC_FAST_TOPIC`, `EXEC_FULL_TOPIC` |
| **Process entry** | `hlm_autonomous_worker_v1._run_ws_loop` → `HlmWorkerWsClient(_on_ws_message)` |
| **Gate** | `HLM_PRIVATE_READ_ENABLED=1`, `HLM_AUTONOMOUS_WS_ENABLED` (default on), `assert_worker_orders_disabled` (WS is read-only) |

#### Incoming message structure (Bybit → HLM)

Standard Bybit v5 private push:

```json
{
  "topic": "<position.linear|order.linear|execution.linear|execution.fast.linear>",
  "data": [ { /* row fields per topic */ } ],
  "type": "snapshot|delta",
  "ts": ...
}
```

`HlmWorkerWsClient._handle_topic_message` normalizes single-object `data` to a one-element list before downstream handling.

#### Normalized output (by topic)

| Topic | Parser / normalizer | Output shape |
|-------|---------------------|--------------|
| **Execution** | `hlm_fast_execution_v1.ingest_ws_message` → `HlmRawExecution` | `exec_id`, `order_id`, `orderLinkId`, `side`, `execQty`, `execPrice`, `execTime`, `positionIdx`, fees, `duplicate`, `ignored_reason`, `partial_label`, `source` ∈ `{fast,full}` |
| **Execution merge** | `hlm_execution_merge_v1.ExecutionMergeBook.ingest_message` | `MergedExecution` + `MergeStatus` (`applied`, `duplicate`, `pending_full`, `upgraded`, …) |
| **Position** | `hlm.exchange.bybit.websocket.private.position_events.normalize_ws_position_row` (via worker engine) | Row: `symbol`, `position_idx`, `size`, `avg_entry_price`, `side`, `seq`, … → PA hints via `ws_position_hint_from_normalized_row` |
| **Order** | `order_events.normalize_ws_order_row` / worker `_ingest_order` | Normalized order status row; lifecycle / priority wake integration |
| **Harness-oriented** | `src/hlm/exchange/bybit/websocket/private/event_normalize.normalize_private_ws_message` | `PrivateWsNormalizedMessage` with `connection_generation` stale guard — **isolated/harness paths**; worker engine uses topic-specific legacy/modular row parsers above for productive ingest |

#### Data consumers

| Consumer | Input |
|----------|--------|
| `hlm_autonomous_worker_v1._on_ws_message` | All topic messages: queue + wakes |
| `entry_fill_match.analyze_ws_message_for_sessions` | Execution topics → **entry fast-match** wake hints |
| `wake_scheduling.schedule_private_ws_ingestion_wakes_for_message` | `position.linear`, `order.linear`, `execution.linear` → ingestion wakes (coalesced) |
| `hlm_worker_engine_v1.HlmWorkerEngine.ingest_ws_message` | Dequeued messages → ledger, PA hints, order observations |
| `hlm_live_real_worker_bridge_v1` | Worker tick: merge results → post-fill REST reconcile, P1HFG, session persist |

#### Connection lifecycle

1. Request start: `request_autonomous_private_ws_start` / REAL session ensure via `hlm_private_ws_service_v1` (ensure + REST resync).
2. Connect → auth → subscribe → per-epoch **heartbeat** (`_heartbeat_loop`, app-level `ping` / `pong`).
3. **Connection epoch** bumped on reconnect (`_bump_epoch`); readiness patched via `hlm_private_ws_readiness_v1` (`patch_readiness`, `invalidate_readiness_for_epoch`).
4. After subscribe success: `hlm_private_ws_service_v1._run_rest_exchange_sync` — REST positions + open orders per owned symbol, `mark_exchange_sync_complete`.

#### Reconnection

- Outer loop in `HlmWorkerWsClient.run` (and autonomous worker): on failure, increment `reconnect_count`, sleep `min(5 * reconnect_count, 60)` seconds, new epoch.
- Heartbeat pong deadline expiry → disconnect reason `heartbeat:…`, readiness invalidated.
- Env tuning: `HLM_PRIVATE_WS_PING_INTERVAL_SEC`, `RECV_TIMEOUT_SEC`, `PONG_TIMEOUT_SEC`, `PING_RESPONSE_SEC`, `CONTROL_TIMEOUT_SEC`.

#### Duplicate-event handling

- **Global `execId` set:** `_SEEN_EXEC_IDS` in autonomous worker passed to `ingest_ws_message` / `analyze_ws_message_for_sessions`.
- **Per-merge book:** `ExecutionMergeBook.seen_exec_ids` — duplicate status, fast+full upgrade without dropping full payload.
- **Entry accumulator:** `EntryFillAccumulator.exec_ids` skips repeated exec on entry match path.
- **Fast vs full:** Same `execId` merges in `ExecutionMergeBook`; optional `HLM_WS_REQUIRE_FULL`-style gating in `_try_apply` can withhold ledger apply until full topic seen when configured.

#### Event ordering

- **Queue:** `MESSAGE_QUEUE` (capacity 4000) with `attach_receiver_envelope` (`received_mono`); bounded append telemetry.
- **Wake queue:** `_WAKE_QUEUE` (500) — exec-id hints can be `appendleft` for priority.
- **Ingestion wake coalescing:** `_INGEST_WAKE_QUEUED` / `_INGEST_WAKE_MORE` in `wake_scheduling.py` (one wake per setup until consumed).
- **No global exchange-seq total order** across topics; position uses Bybit `seq` in hints; execution uses `execTime` + merge state.

#### Behavior when disconnected

- `save_worker_status`: `ws.connected: false`, readiness `overall: NOT_READY`.
- `assert_ready_for_primary_entry` (private WS service) blocks REAL primary entry until READY (+ exchange synced when required).
- Worker ticks may still run on timer/HTTP wakes; accounting relies more on **REST reconcile** when WS absent (flat/post-fill paths).

#### Logging

| Layer | Functions / events |
|-------|-------------------|
| Raw / connection | `hlm_execution_trace_obs_v1`: `emit_raw_private_message_once`, `emit_ws_connection_event` (`ws_epoch_changed`, `ws_auth_result`, `ws_heartbeat_timeout`, `ws_rest_resync_*`) |
| Processing | `emit_debug_event` (`ws_heartbeat`, `ws_message_dequeued`), `emit_processing_outcome` (duplicate, unowned, parser rejected) |
| Accounting | `hlm_execution_trace_v1.trace_accounting_flow` (`ws_merge_status`, `ws_ownership_verdict`, `accounting_apply`, `ws_entry_match`) |
| Telemetry | `hlm_ws_execution_telemetry_v1.record_ws_message_received`, `record_worker_wake` |
| Component observability | `event_normalize` may call `hlm.observability.log_decision` on harness path |

---

### 1.3 WS → ingestion boundary

| Layer | Boundary |
|-------|----------|
| **WebSocket ends** | After `HlmWorkerWsClient._recv_dispatch` JSON-parses a frame and `_handle_topic_message` invokes `self.on_message(data)` with the **Bybit envelope dict** (plus optional `attach_receiver_envelope` metadata). |
| **Ingestion begins** | `hlm_autonomous_worker_v1._on_ws_message`: (1) `enqueue_ws_message` → `MESSAGE_QUEUE`; (2) `analyze_ws_message_for_sessions` (execution entry wakes); (3) `schedule_private_ws_ingestion_wakes_for_message`; (4) later dequeue → `HlmWorkerEngine.ingest_ws_message` in worker bridge tick. |

Private WS is **read-only** at the socket; exchange **writes** always leave via REST (executor / order manager).

---

## 2. REST interface (productive Bybit)

Two read stacks and one write stack coexist (hybrid):

- **Read (HLM-gated):** `hlm_bybit_readonly_v1` (`HLM_PRIVATE_READ_ENABLED=1`).
- **Read (executor / reconcile):** `BybitOrderManager` via pools `manual_long_box_live_sync_v1` + `read_positions_for_symbol` / `fetch_open_orders_direct` / `fetch_order_history`.
- **Write (REAL-gated):** `HlmLiveRealExecutor` → `CentralOrderOperations` / OM (`HLM_LIVE_REAL_WRITES` + arming).
- **Optional V2 port:** `hlm_v2_bybit_rest_bridge_v1.v2_rest_port_enabled()` → `compose_exchange_snapshot` (`src/hlm/exchange/bybit/rest/snapshot_compose.py`) when cutover flag on; else legacy bundle in `hlm_live_exchange_bundle_v1`.

### 2.1 Read operations

| Function | File | Endpoint | Inputs | Return (summary) | Productive callers |
|----------|------|----------|--------|------------------|-------------------|
| `fetch_linear_instrument_public` | `hlm_instrument_precision_v1.py` | `GET /v5/market/instruments-info` | `symbol` | tick/qty filters, scales | Bundle, preflight, prepare |
| `fetch_linear_last_price_public` | same | `GET /v5/market/tickers` | `symbol` | `Decimal` last | Bundle, `hlm_live_price_snapshot_v1`, preflight |
| `fetch_positions` | `hlm_bybit_readonly_v1.py` | OM `fetch_positions_direct` → `/v5/position/list` | `symbol` | `{ok, long[], short[], source}` normalized idx 1/2 | WS ensure resync, bundle, orphan recovery, flat reconcile inputs |
| `fetch_open_orders` | same | OM `fetch_open_orders_direct` × `Order` + `StopOrder` | `symbol` | `{ok, orders[]}` | WS resync, bundle, pending entry, bind paths |
| `fetch_order_history_readonly` | same | `GET /v5/order/history` | `symbol`, `orderId` or `orderLinkId`, `limit` | `{ok, orders[]}` | Read-only history probes |
| `fetch_fee_rate` | same | `GET /v5/account/fee-rate` | `symbol` | fee row | Auxiliary reads |
| `fetch_wallet_balance` | same | `GET /v5/account/wallet-balance` | `accountType` | wallet payload | Bundle, preflight |
| `fetch_account_info` | same | `GET /v5/account/info` | — | hedge mode hint | Diagnostics |
| `read_positions_for_symbol` | `src/hlm/execution/positions_read_bridge.py` | `/v5/position/list` via `fetch_positions_read_result` | `om`, `symbol` | strict transport envelope | Executor reconcile, post-fill |
| `resolve_order_terminal` | `src/hlm/reconciliation/order_terminal_polling.py` | Poll `open` (runtime port) + `fetch_order_history` | `order_id` / `order_link_id`, `timeout` ~12s, `poll_sec` 0.35 | `{terminal_confirmed, status, via}` | After create/cancel/amend in executor |
| `compose_exchange_snapshot` | `src/hlm/exchange/bybit/rest/snapshot_compose.py` | Sections per request | `ExchangeSnapshotRequest` | `ComposedExchangeSnapshot` | V2 REST port path when enabled |
| `fetch_exchange_bundle` | `hlm_live_exchange_bundle_v1.py` | Composes above reads | `symbol`, `use_cache` | positions, orders, wallet, meta, ref_price | Preview prepare / FULL validation |

**Error / timeout (read):** `_signed_get` and public `requests.get` use **~10s** timeout; failures return `{ok: false, retCode, retMsg}` or `HlmPrivateReadBlocked` if gate off. Coalesce layer may return cached reads when `use_cache=True` (not a separate cache design—existing coalesce only).

**Logging:** `hlm_execution_trace_v1` stage `bybit_rest` (`bybit_response`, `bybit_method_return`); REST compose logs via `hlm.observability` in modular path; `rest_adapter.log` cited in tg11 trace analysis for bundle timing.

---

### 2.2 Exchange write operations (REAL-gated)

| Function | File | Endpoint | Inputs | Confirmation | Callers (summary) |
|----------|------|----------|--------|--------------|-------------------|
| `HlmLiveRealExecutor.submit_prepared_order` | `src/hlm/execution/real_executor.py` | `POST /v5/order/create` | `prep` body (side, qty, positionIdx, trigger/limit fields), `setup_id` | `submit_out_from_central_result` + optional `resolve_order_terminal` / confirm modules | Entry, hedge, partial TP, re-hedge, close rest prepares |
| `amend_entry_limit_price` / conditional amends | `real_executor.py` | `POST /v5/order/amend` | `order_id`, price and/or `triggerPrice`, qty | `confirm_entry_limit_amend`, `confirm_hedge_conditional_*` | Native amend modules (`hlm_live_*_native_amend_v1`) |
| `cancel_setup_order` / related | `real_executor.py` | `POST /v5/order/cancel` (via `ops.cancel_order`) | `order_id` / link | `wait_for_order_terminal` ~12s | Hedge cancel, obsolete TP, exit coordination |
| `set_trading_stop` family | `real_executor.py` | `POST /v5/position/trading-stop` | TP/SL params | OM result + trace | Initial long TP / position stops where used |
| `dispatch_*_via_canonical_ops` | `src/hlm/execution/canonical_ops_routing.py` | routes to `order_engine.operations_v1.CentralOrderOperations` | typed requests | `ExchangeCallResult` | All canonical creates/amends/cancels |

**Gates:** `real_execution_armed()`, `assert_p6_exchange_writes_forbidden()`, `blocked_by_exchange_write_guard`, coordinator write authorization on productive paths (M1A/M1B).

**Error / timeout:** OM/central ops return `retCode`; trace wraps transport. Terminal polling **does not** treat “missing from open book” alone as cancel proof (`order_terminal_polling.py` docstring).

---

## 3. Productive data-flow call chains

### A. Incoming private WebSocket **execution** event

```
Bybit → HlmWorkerWsClient._handle_topic_message
     → hlm_autonomous_worker_v1._on_ws_message
         ├→ enqueue_ws_message (MESSAGE_QUEUE)
         ├→ analyze_ws_message_for_sessions (entry_fill_match + ingest_ws_message ports)
         │      └→ _schedule_wake (priority worker tick)
         └→ schedule_private_ws_ingestion_wakes_for_message
Worker tick → hlm_live_real_worker_bridge_v1
     → HlmWorkerEngine.ingest_ws_message
         → ExecutionMergeBook → classify_event_ownership → ledger apply (hlm_setup_ledger_v1)
     → reconcile_after_worker_fills (hlm_central_post_fill_reconcile_v1)
     → session persist / P1HFG (process_p1hfg_tick) when gated
```

**Normalize:** `hlm_fast_execution_v1` + merge book. **Store:** worker setup state + session `order_map` / lifecycle fields + PA projection. **Consume:** accounting, coordinator inputs, hedge execution, chart overlays (server-side).

### B. Incoming **position** update

```
WS position.linear → enqueue + ingestion wake
→ HlmWorkerEngine._ingest_position
   → normalize_ws_position_row
   → st.position_long / position_short buckets
   → update_position_authority_from_hints (session PA projection)
→ worker bridge post_fill_reconcile may use ws_position_hint
```

### C. Incoming **order** update

```
WS order.linear → HlmWorkerEngine._ingest_order
   → order row parse / observation
   → hlm_order_priority_wake_v1 / lifecycle integration
   → may schedule_order_lifecycle_wake
```

(Order WS supports **lifecycle / wake**; authoritative terminal state for trading still often confirmed via **REST** polling on writes.)

### D. REST **position** reconciliation

```
Trigger: worker tick post-fill, flat reconcile, clean-start preflight, WS ensure resync
→ fetch_positions / read_positions_for_symbol / post_fill position refresh
→ hlm_reconcile_positions_normalize_v1 → hlm.positions.confirmed_store ingest (PA)
→ persist_authoritative_position_authority → session_doc["position_authority"]
→ coordinator _authority_blocks_writes reads projection
```

Flat lifecycle: `hlm_live_flat_position_reconcile_v1` → `hlm.reconciliation.flat_position_lifecycle` (REST-heavy release path).

### E. REST **order creation** and confirmation

```
API live_start / P1HFG / entry modules
→ require_coordinator_write_authorization (when enforcement on)
→ HlmLiveRealExecutor.submit_prepared_order
→ CentralOrderOperations / OM POST /v5/order/create
→ trace bybit_rest
→ confirm_entry_limit_create (order_confirm) + bind session order_map
→ resolve_order_terminal (open poll + /v5/order/history)
→ WS execution may arrive in parallel; ledger apply on worker path
```

Amends: executor amend methods → `POST /v5/order/amend` → `confirm_*` modules → native_amend trace events.

---

## 4. REST call frequency (preserved evidence only)

Source: `research/hlm_real/HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_REAL_TRACE_ANALYSIS_20261218.md` (tg11 REAL window, DOGEUSDT, **not** a complete enumeration of every REST call site-wide).

| Phase | Documented REST pattern | Notes |
|-------|-------------------------|--------|
| **REAL START** | `POST /v5/order/create` (entry); follow-on `GET /v5/order/realtime` (and history in similar traces elsewhere) for terminal/open confirmation | ~826 ms gate→REST ack; WS fill ~1.2s after REST |
| **Clean-start preflight** | Position/readiness REST via session preflight (flat gate) | CONFIRMED_FLAT at 11:43:56Z in tg11 |
| **Hedge Open** | `POST /v5/order/create` (hedge conditional) after coordinator gate; polling until `order_create_confirmed` | ~3.7s gate→create confirmed in tg11 |
| **Re-Hedge** | `POST /v5/order/create`; native amends `POST /v5/order/amend` (multiple confirmed in window) | ~1.5s gate→create in tg11 |
| **Normal worker ticks** | `reconcile_after_worker_fills` → position/order REST refresh; repeated **post-fill REST reconcile** when ledger mismatch | ~**450–900 ms** per attempt documented; loop through 11:50+ on flat mismatch |
| **Preview Prepare** | `fetch_exchange_bundle` / `rest_compose_exchange_snapshot` (5-section style bundle) | **~1840–2308 ms** during prep (`rest_adapter.log`) |
| **Private WS ensure** | Per-symbol `fetch_positions` + `fetch_open_orders` once per epoch resync | `hlm_private_ws_service_v1._run_rest_exchange_sync` |
| **Light HTTP polling** | `GET …/live/real/state` (not Bybit directly; may trigger server-side reads) | p50 ~308 ms, 51 samples in tg11 window |

**Authoritative reads:** positions/open orders for PA, flat gates, post-fill reconcile, terminal resolution.  
**Repeated reads:** `resolve_order_terminal` poll loop, worker post-fill retries, bundle during prepare, `real/state` cadence — **necessary until proven otherwise** (no removal claim).

No live REST or new runtime measurements in this task.

---

## 5. Compact specification table

| Component | Existing function | Input | Output | Consumer | Side effects | Error behavior |
|-----------|-------------------|-------|--------|----------|--------------|----------------|
| Private WS transport | `HlmWorkerWsClient.run` / `_handle_topic_message` | Bybit JSON frames | Callback dict (+ trace envelope) | `_on_ws_message` | status file, readiness, epoch++ | Reconnect backoff; readiness NOT_READY |
| WS execution parse | `hlm_fast_execution_v1.ingest_ws_message` | topic + data[] | `HlmRawExecution[]` | merge + entry match | `seen_exec_ids` | `ignored_reason`, `duplicate` |
| WS execution merge | `ExecutionMergeBook.ingest_message` | message | merge status + `MergedExecution` | `HlmWorkerEngine` | ledger mutations | duplicate / pending_full |
| WS entry wake | `analyze_ws_message_for_sessions` | message, sessions | wake hints | autonomous worker queue | schedules tick | quarantine unmatched |
| WS ingestion wake | `schedule_private_ws_ingestion_wakes_for_message` | message, sessions | coalesced wakes | worker tick ingest | wake queue | drop if no owned session |
| WS position | `normalize_ws_position_row` + `_ingest_position` | position row | PA hints, worker buckets | PA integration, reconcile hint | in-memory + session PA patch path | parser reject → trace outcome |
| Public ref price | `fetch_linear_last_price_public` | symbol | `Decimal?` | bundle, preflight | HTTP GET | `None` on failure |
| Public instrument | `fetch_linear_instrument_public` | symbol | meta dict | tick rounding | cache | `None` on failure |
| Private read positions | `fetch_positions` | symbol | long/short rows | WS resync, bundle | REST GET | `HlmPrivateReadBlocked`, `{ok:false}` |
| Private read orders | `fetch_open_orders` | symbol | order list | resync, bind | REST GET | same |
| Exchange bundle | `fetch_exchange_bundle` | symbol | multi-section dict | preview FULL | coalesced cache optional | `read_error` string |
| Order create | `HlmLiveRealExecutor.submit_prepared_order` | prep, symbol, setup_id | submit result | REAL start, P1HFG | **exchange write** | blocked if not armed; trace retCode |
| Order amend | executor amend methods | order_id, fields | amend + confirm | native amend paths | **write** | confirm failure surfaced in trace |
| Order cancel | `cancel_setup_order` | ids | cancel + terminal | exits / hedge cancel | **write** | terminal poll timeout |
| Terminal confirm | `resolve_order_terminal` | om, ids, timeout | terminal dict | after writes | repeated GETs | timeout → not confirmed |
| V2 snapshot (optional) | `compose_exchange_snapshot` | section request | composed snap | v2 port when enabled | REST reads per section | plan_error / auth probe |

### Interfaces that can remain unchanged (for joint review)

- Private WS topic set and `HlmWorkerWsClient` epoch/heartbeat/readiness contract.
- `hlm_fast_execution_v1` + `ExecutionMergeBook` fast/full merge semantics.
- `hlm_bybit_readonly_v1` gated read surface (when `HLM_PRIVATE_READ_ENABLED=1`).
- `HlmLiveRealExecutor` + `CentralOrderOperations` write routing and `resolve_order_terminal` semantics.
- WS ensure REST resync (`fetch_positions` + `fetch_open_orders` per symbol).

### Unresolved decisions (operator approval only)

1. **`v2_rest_port_enabled()` production default** — legacy coalesced bundle vs modular `compose_exchange_snapshot` for all preview/start reads.
2. **`HLM_WS_FAST_EXECUTION_ENABLED`** — whether fast execution topic stays opt-in or becomes standard (affects subscription list and duplicate merge patterns).
3. **Authoritative order terminal** — degree to rely on `order.linear` WS vs REST `resolve_order_terminal` for each action class (behavior differs today; WS accelerates fills, REST confirms writes).
4. **Harness `normalize_private_ws_message` vs productive per-topic parsers** — whether future work unifies on one normalizer without changing Chart/Trading Box contracts.

No new managers, caches, retries, or sync mechanisms proposed.

---

**Assessment:** Productive exchange I/O is a **small number of stable surfaces** (private WS client, fast/full execution merge, readonly REST module, canonical OM writes, terminal polling). Further migration is mostly **which read adapter** (`hlm_bybit_readonly_v1` vs `compose_exchange_snapshot`) and **import-path bridges**, not a missing exchange layer.

**STOP** — joint interface review.
