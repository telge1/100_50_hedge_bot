# HLM V2 — Phase M2_2: Architecture interface specification (read-only)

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

# HLM V2 — M2.2: Exchange data authority interface specification

Bounded specification of **who owns what evidence** on the productive hybrid path. Not a redesign.

---

## Task 1 — Existing data structures

Legend: **Auth** = authoritative for trading decisions; **Obs** = observation; **Der** = derived; **Proj** = durable projection of in-process auth.

| Structure | Definition | Key fields (types / units) | Auth owner | Producers | Consumers | Mutation | Storage | Identity scope | Freshness |
|-----------|------------|----------------------------|------------|-----------|-----------|----------|---------|----------------|-----------|
| **Confirmed exchange positions (process store)** | `src/hlm/positions/confirmed_store.py` — `_CONFIRMED_STORE` | `bundle`: qty decimals (strings in public view), `long_state`/`short_state`, `freshness`, `data_validity`, `observation_seq`, timestamps (float sec), `evidence[]`, `conflicts[]` | **`_CONFIRMED_STORE`** per `EvidenceScope.store_key()` = `{SYMBOL}:{live_setup_id}:{trade_generation}[:account_scope]` | `ingest_rest_reconcile` (publish on `freshness==fresh`), `ingest_position_hints` (always publish) | `read_position_authority_bundle`, reconciliation, traces | `confirmed_store_set_bundle`, `invalidate_observation` | **In-memory** process-global | Per symbol + live setup + **trade_generation** | `fresh` (REST), `hint_only`, `stale`, `unknown`; WS age `max_ws_age_sec` (default 30) |
| **Position authority public bundle** | `src/hlm/positions/rest_apply.py` / `hint_apply.py` → `bundle_to_public` | `current_*_qty`, `last_confirmed_*_qty`, `observed_rest_*_qty`, states, avgs, PnL fields | Same store when published; else transient return value | `confirmed_runtime.ingest_*` | `position_authority_integration` → session | Ingest APIs only | Store + copied to session | Same scope | REST: `snapshot_timestamp`; hints: `freshness: hint_only` |
| **Session `position_authority`** | `session_doc["position_authority"]` on REAL session | Same bundle fields (string qtys); **no** `observation_seq` in public worker status | **Proj** of store / reconcile output (M1B) | `persist_authoritative_position_authority`, `apply_authoritative_position_authority_to_session`, post-fill snap writer | `evaluate_trade_coordinator` `_authority_blocks_writes`, hedge gates, flat lifecycle | Session patch + `real_session_store` persist | **`{sym}_{live_setup}_real_exec.json`** | Binds to `session_doc.trade_generation` (mismatch → `RealSessionPersistError`) | Copied from store at persist; may lag store |
| **`confirmed_position_snapshot`** | `src/hlm/reconciliation/post_fill_reconcile.py` — schema `hlm_confirmed_position_snapshot_v1` | `status`: `confirmed` \| `pending_rest` \| `stale` \| `mismatch_blocked`; `long_qty`/`short_qty` (str contracts); avgs; `ledger_revision`, `position_revision`, `last_applied_execution_ids`, embedded `position_authority`, `rest_confirmation_seq` | **REST-confirmed post-fill** evidence on **session** (mandatory reconcile after applied fills) | `reconcile_after_worker_fills` success path | `confirmed_snapshot()`, `accounting_for_order_functions`, coordinator-adjacent sizing | Worker reconcile mutates `session_doc` then persist | **Persistent** session JSON | **trade_generation** on snap | `confirmed` only after successful REST reconcile; invalidated on new exec IDs |
| **Worker accounting ledger** | `src/hlm/accounting/models.py` — `AccountingState`, `AccountingFill`; worker uses `HlmSetupFill` / `HlmAccountingState` via `hlm_setup_ledger_v1` | `long_qty`/`short_qty`/`long_avg`/`short_avg` (Decimal); `realized_gross_pnl`, `fees_paid`, `ledger_revision`, `accounting_status` | **Obs / internal** — not exchange truth | `HlmWorkerEngine._try_apply` → `apply_fill` / `replay_ledger` | Post-fill reconcile (hint), coordinator exposure helpers, BE publish | Append fill → recompute ledger; `_persist_fills` | **In-memory** + `ledger_{setup}.json` under worker data dir | Per **hedge_setup_id** + symbol | Updated per applied `exec_id`; stale gen rejected in `_try_apply` |
| **Execution events / fills** | `hlm_fast_execution_v1.HlmRawExecution`; `hlm_execution_merge_v1.MergedExecution` | `exec_id`, `order_id`, `order_link_id`, `exec_qty`/`exec_price` (Decimal), `positionIdx`, `duplicate`, merge `fast_seen`/`full_seen` | **Exchange WS** (Obs until applied) | WS → merge book → ledger | Post-fill REST reconcile, entry match wakes | `seen_exec_ids` dedupe; merge status | Queue + worker state | **execId** global dedupe in worker | `exec_time` string; seq optional |
| **Confirmed open orders (read models)** | `hlm_bybit_readonly_v1.fetch_open_orders`; OM `fetch_open_orders_direct` | `orderId`, `orderLinkId`, `orderStatus`, `qty`, `cumExecQty`, `leavesQty`, `triggerPrice`, … | **Exchange REST** at read instant (Obs) | REST bundle, worker tick fetch, confirm modules | `evaluate_trade_coordinator(open_orders=…)`, bind/amend paths | Read-only via readonly module; OM on REAL writes path | None (snapshot per call) | Per symbol | Per-request; coordinator `open_orders_snapshot_ok` flag |
| **Order terminal evidence** | `src/hlm/reconciliation/order_terminal_polling.resolve_order_terminal` | `terminal_confirmed`, `normalized_status`, `via` (`open_orders` \| `order_history`), `reason` on timeout | **REST** open + history polling (not open-book absence alone) | After create/cancel/amend | Executor, cancel_setup_order | N/A (read loop) | Ephemeral | Per order_id/link | Poll until timeout (~12s default) |
| **Exchange snapshot (planning)** | `hlm_live_exchange_snapshot_v1.LiveExchangeSnapshot`; optional `ComposedExchangeSnapshot` (`src/hlm/exchange/bybit/rest/models.py`) | `long_qty`/`short_qty`, `open_orders[]`, `mark_price`/`last_price`, `data_source` | **Obs** for prepare (`MOCK` \| `EXCHANGE` \| bundle) | `fetch_exchange_bundle`, fixtures, `reconcile_exchange_snapshot` | Prepare/qty/conditional planners | Rebuilt per prepare; not trading auth | Ephemeral / preview context | Per prepare call | Cache via `hlm_bybit_read_coalesce_v1` when enabled |
| **`order_map`** | `session_doc["order_map"]` — dict keyed by **logical line ref** (e.g. `live-entry`, `ll-*`) | Typical: `order_id`, `order_link_id`, `live_line_ref`, exchange binding metadata (per writer) | **Session document** (HLM binding Auth for *which* exchange order belongs to setup) | Entry/hedge/P1HFG submit, chart sync writers | Hedge execution, coordinator, `build_central_state_snapshot`, chart | Mutated before `save_real_session` / `mutate_real_session` | **Persistent** session | Scoped to **live_setup** + **trade_generation** sync | Must match active generation (`stale_entry_link_generation` guards) |

**Classification:** Exchange **truth** = Bybit REST position list + order history/terminal semantics + WS execution rows. **Confirmed HLM position authority** = in-process store after REST ingest (and hint-only bundles with explicit semantics). **Accounting** = internal fill sum. **SM/coordinator** = **derived** from `session_doc` + lifecycle + optional `open_orders` list passed per evaluation.

---

## Task 2 — Position authority paths & precedence

### A. REST position response → confirmed position authority

```
read_positions_for_symbol / fetch_positions
  → normalize_reconcile_positions_bundle (hlm.positions.reconcile_normalize)
  → update_position_authority_from_reconcile
  → ingest_rest_reconcile → apply_rest_reconcile_ingest
  → if freshness=="fresh" and reason is None: confirmed_store_set_bundle
  → persist_authoritative_position_authority (optional, projects to session)
```

REST success sets `current_*` and `last_confirmed_*` from observed REST qty, `long_state`/`short_state` via `classify_observed_leg`, `source: rest_position_snapshot`.

### B. WebSocket position event → position hints

```
WS position.linear → HlmWorkerEngine._ingest_position
  → normalize_ws_position_row → ws_position_hint_from_normalized_row
  → update_position_authority_from_hints → ingest_position_hints → build_position_hints_bundle
  → confirmed_store_set_bundle (always)
```

Trusted sources: `ws_position`, `worker_ws_position_event`, `rest_position_snapshot` (`hint_apply._WS_PHYSICAL_QTY_SOURCES`). Stale hints ignored (`max_ws_age_sec`); seq/regression conflicts → `CONFLICTING` or ignore leg update.

### C. Execution event → accounting ledger

```
WS execution.* → ExecutionMergeBook → classify_event_ownership → _try_apply
  → apply_fill (hlm_setup_ledger / hlm.accounting.ledger)
  → accounting_state on WorkerSetupState; optional _persist_fills
```

Ledger qty is **accounting observation**, compared to REST in `apply_rest_reconcile_ingest` (`accounting_*_mismatch` conflicts).

### D. Confirmed position authority → session projection

```
bundle → apply_authoritative_position_authority_to_session
      → session_doc["position_authority"]
      → persist_real_session_patch (via persist_authoritative_position_authority)
Post-fill: session_doc["confirmed_position_snapshot"] + copy PA bundle (lines 452–477 post_fill_reconcile.py)
```

### E. Session projection → State Machine & Trade Coordinator

```
evaluate_trade_coordinator(session_doc, open_orders=…)
  → _authority_blocks_writes(session_doc["position_authority"])  # UNKNOWN|READ_FAILED|STALE|CONFLICTING → deny
  → build_central_state_snapshot(session_doc, open_orders=…)     # SM-D: S0–S10, leg flat/active from PA + lifecycle + ledger hints
```

SM reads **session** PA and lifecycle, not the store directly.

### Precedence rules (existing only)

| Situation | Rule (source) |
|-----------|----------------|
| REST valid vs WS position hint mismatch | REST `observed_rest_*` wins for confirmed reconcile; conflicts recorded; leg may be `CONFLICTING` (`rest_apply` ws_*_mismatch) |
| Prior REST-confirmed bundle + non-physical hint | `hint_qty_ignored_rest_confirmed`; `current_*` reverted to `last_confirmed_*` (`hint_apply` 125–132) |
| Hint-only ingest | `freshness: hint_only`, `data_validity: hint`; **does not** advance `last_confirmed_*` without REST |
| WS can influence store without REST | Yes, via `ingest_position_hints` (Obs/hint states); **REST required** for `ingest_rest_reconcile` publish with `freshness: fresh` and for **`confirmed_position_snapshot.status == confirmed`** |
| REST read fails | Retain previous bundle with `freshness: stale` when prev exists (`_failed_bundle(retain_prev=True)`) |
| Coordinator writes | Blocked if projected `long_state`/`short_state` ∈ {UNKNOWN, READ_FAILED, STALE, CONFLICTING} (`coordinator_evaluate._authority_blocks_writes`) |
| Flat release / economics | Flat lifecycle + post-fill gates use REST-backed `confirmed_position_snapshot` and PA states (`flat_position_lifecycle`, M1B) — WS explicit zero alone is not a substitute for REST flat in post-fill confirm path |

---

## Task 3 — Order authority & evidence

| Stage | Evidence required (productive) | Sources |
|-------|----------------------------------|---------|
| **Submitted** | Local `pending_intent`, session submit flags, executor request planned | Session / coordinator reservation (not exchange) |
| **Accepted (create)** | REST `POST /v5/order/create` `retCode==0` + `orderId` / `orderLinkId` in result | Trace `order_create_confirmed`; session `order_map` bind |
| **Open** | `confirm_entry_limit_create`: row in **open orders** with `OPEN_STATUSES` or partial with leaves>0 | REST open book (`_find_open_row`, `_classify_row`) |
| **Partially filled** | WS `MergedExecution` applied OR open row `partiallyfilled` / cumExecQty with leaves>0 | WS merge + ledger; optional open poll |
| **Filled** | WS fill applied to ledger + **post-fill REST** confirms `confirmed_position_snapshot`; and/or `resolve_order_terminal` → terminal `filled` | WS + REST reconcile; history/open terminal |
| **Cancelled** | Terminal status in **history or open** ∈ TERMINAL (cancelled/deactivated/…) via `resolve_order_terminal` | **Not** inferred from missing open row alone (`order_terminal_polling` note) |
| **Rejected** | Terminal `rejected` in history/open poll | REST |
| **Unknown / ambiguous** | `timeout_no_terminal_proof`, `timeout_still_on_book`; `pending_intent.status == unknown` blocks same action | Polling timeout; coordinator pending rules |

**Missing from open orders:** `resolve_order_terminal` continues polling history; if both absent until timeout → `status: Ambiguous`, `reason: timeout_no_terminal_proof` — **explicitly not cancel proof**.

**Order map:** Binds logical refs to exchange IDs (**session Auth** for ownership); exchange status still from REST/WS evidence above.

---

## Task 4 — Existing consistency rules

| Condition | Existing behavior |
|-----------|-------------------|
| REST vs WS position differ | Conflicts array; REST reconcile sets observed REST qty; WS may set `CONFLICTING` on leg (`rest_apply`) |
| REST fails | PA bundle `freshness: stale` or `READ_FAILED`; retain `last_confirmed_*` if prior bundle exists; coordinator may block (`STALE`/`READ_FAILED`) |
| WS disconnected | Readiness `NOT_READY`; entry ensure blocked; worker relies more on REST on tick/reconnect resync (`hlm_private_ws_service_v1`); accounting queue may backlog |
| Duplicate executions | `seen_exec_ids`, merge `duplicate`, entry accumulator skip; trace `REASON_DUPLICATE` |
| Out-of-order events | WS position seq / obs timestamp regression → ignore or conflict; REST snapshot timestamp regression → keep prev (`rest_snapshot_timestamp_regression`); merge fast/full enriches same execId |
| Stale position data | `max_ws_age_sec`; PA `STALE`; `confirmed_position_snapshot` → `STATUS_STALE` / `pending_rest` on new exec IDs |
| Session vs exchange evidence | `accounting_position_discrepancy` / post-fill `mismatch_blocked`; `post_fill_rest_ledger_mismatch` (tg11 trace); dependent writes blocked (`worker_position_economics_blocked`, PA persist failure latch) |
| Trade generation changes | `EvidenceScope` keyed by generation; `_try_apply` rejects `stale_trade_generation` / stale entry link gen; persist raises `position_authority_trade_generation_mismatch`; snapshot must match `trade_generation` for coordinator long-qty helpers |

No new mechanisms proposed.

---

## Task 5 — Consumer interface table (compact)

| Producer | Function | Input | Output | Consumer | Authority | Side effects | Errors |
|--------|----------|-------|--------|----------|-----------|--------------|--------|
| REST positions | `ingest_rest_reconcile` | reconcile dict, hints | PA public bundle | persist PA, coordinator via session | **Auth** when `fresh` | Store publish | stale/retain prev |
| WS position | `ingest_position_hints` | ws_position_hint | hint_only bundle | Worker PA update | **Obs/hint** | Store publish | stale ignored |
| WS execution | `ExecutionMergeBook.ingest_message` | WS msg | merge status | Worker ledger | Exchange Obs | fills list | duplicate/stale apply |
| Post-fill | `reconcile_after_worker_fills` | ledger, exec IDs, executor | confirmed snap | SM inputs via session | **REST confirm** | session fields | retry loop, blockers |
| Session PA persist | `persist_authoritative_position_authority` | bundle, session | patch | Coordinator | Proj | disk session | persist error, revert |
| Coordinator | `evaluate_trade_coordinator` | session_doc, open_orders | allow/deny, SM snapshot | Hedge/entry gates | **Der** decision | pending_intent | authority/pending block |
| SM derive | `build_central_state_snapshot` | session_doc, open_orders? | `hlm_main_state`, substates | dual_write, gates | **Der** | none | — |
| Executor create | `submit_prepared_order` | prep | order ids | order_map bind | Exchange write | REST create | locked/blocked guard |
| Terminal | `resolve_order_terminal` | order refs | terminal dict | cancel/create confirm | REST evidence | poll | ambiguous timeout |
| Planning bundle | `fetch_exchange_bundle` | symbol | LiveExchangeSnapshot inputs | Preview prepare | Obs | coalesced HTTP | read blocked |
| Chart/box | Session + preview APIs | session_doc, preview | overlays, action_lines | Browser | Read mostly | preview files | stale fetch gen (trace) |

**Subsystems:** Hedge Open / Partial TP / Re-Hedge / Close Rest → coordinator + `order_map` + executor REST writes + WS fills + post-fill reconcile. Dynamic BE → worker `plan_dynamic_be_exit_sync` (ledger/proj) + separate coordinator auth path (M1A). Persistence → `real_session_store` merges patches including `order_map`, PA, lifecycle.

---

## Task 6 — Joint review

### A. Data authority diagram

```mermaid
flowchart TB
  subgraph exchange [Bybit exchange]
    REST[REST position/list orders history]
    WS[Private WS position order execution]
  end
  subgraph hlm_ingest [HLM ingest]
    RO[hlm_bybit_readonly / OM reads]
    WSp[WS parse merge]
    RR[ingest_rest_reconcile]
    HI[ingest_position_hints]
    PF[reconcile_after_worker_fills]
    LG[Worker ledger apply_fill]
  end
  subgraph authority [Authority layers]
    STORE[(confirmed_store)]
    SNAP[confirmed_position_snapshot on session]
    SESS[session_doc: position_authority order_map lifecycle]
  end
  subgraph derive [Derived decisions]
    SM[build_central_state_snapshot]
    TC[evaluate_trade_coordinator]
  end
  REST --> RO --> RR --> STORE
  WS --> WSp --> LG
  WSp --> HI --> STORE
  LG --> PF
  RO --> PF
  PF --> SNAP
  STORE --> SESS
  SNAP --> SESS
  SESS --> SM --> TC
```

### B. Exact data contracts (minimum)

- **Store key:** `{symbol}:{live_setup_id}:{trade_generation}` (`EvidenceScope.store_key`).
- **PA leg states:** `CONFIRMED_ACTIVE` \| `CONFIRMED_FLAT` \| `UNKNOWN` \| `STALE` \| `READ_FAILED` \| `CONFLICTING` (`positions/constants.py`).
- **Confirmed snap:** `status == "confirmed"` required for `confirmed_snapshot()` (`post_fill_reconcile.py`).
- **Terminal:** `terminal_confirmed` only with explicit terminal status from open or history (`order_terminal_polling.py`).

### C. Evidence precedence matrix

| Decision need | Primary evidence | Secondary | Not sufficient |
|---------------|------------------|-----------|----------------|
| Coordinator write allowed | Session PA legs not blocked | pending_intent | hint_only alone for REST-fresh requirements on post-fill |
| Post-fill position sizes | REST after fills | WS hint in reconcile call | ledger alone |
| Hedge/order submit confirm | REST create + open/terminal | WS fill | local order_map only |
| Cancel confirmed | REST terminal cancelled | — | absent from open book |
| Flat lifecycle release | REST + PA/snapshot gates | — | accounting-only flat |
| SM main state | session lifecycle + PA + pending + open_orders list | ledger | — |

### D. Confirmed vs observed vs derived

| Class | Examples |
|-------|----------|
| **Confirmed exchange** | REST position list success → store `fresh`; REST terminal status; `confirmed_position_snapshot.status==confirmed` |
| **Observed** | WS executions, WS position hints, per-tick open orders fetch, ledger fill sums |
| **Derived** | `hlm_main_state`, coordinator allow/deny, `LiveExchangeSnapshot` for prepare |

### E. Interfaces that can remain unchanged (review)

- `EvidenceScope` + `confirmed_store` publish rules for REST vs hints.
- Post-fill mandatory REST reconcile → `confirmed_position_snapshot`.
- `resolve_order_terminal` semantics (no cancel from absence alone).
- Coordinator `_authority_blocks_writes` on PA leg states.
- `order_map` session ownership + generation guards in worker apply.

### F. Unresolved decisions (operator)

1. Whether **hint-only** PA publish (`ingest_position_hints`) should ever gate writes the same as REST-fresh bundles (today: coordinator uses projected states; post-fill still demands REST for confirm snap).
2. **Cutover** of preview bundle to `compose_exchange_snapshot` vs legacy coalesced reads (M2.1) — same authority semantics, different adapter.
3. **Open orders** for coordinator: always injected per tick vs nullable `open_orders_snapshot_ok` (affects SM book_ok paths).

### G. Contradiction check vs M0–M2.1

| Prior audit | M2.2 alignment | Evidence |
|-------------|----------------|----------|
| M1B: store Auth, session PA Proj | Matches `confirmed_store` + `persist_authoritative_position_authority` | `confirmed_store.py`, M1B matrix |
| M1B: no competing SM/TM | SM-D reads session; store not read in `coordinator_evaluate` | `snapshot_derive.build_central_state_snapshot` imports PA from `session_doc` |
| M2.1: WS read-only; REST writes | Unchanged | worker WS + executor |
| M2.1: missing open ≠ cancel | Matches `order_terminal_polling` | lines 113–118 |

**No supported contradiction** found. **Nuance:** `ingest_position_hints` can set leg `CONFIRMED_FLAT`/`ACTIVE` with `freshness: hint_only` while `last_confirmed_*` stays on older REST — coordinator reads **states on session projection**; post-fill economics still hinge on REST `confirmed_position_snapshot` (tg11 mismatch behavior).

---

**STOP** — joint interface review. No implementation plan.
