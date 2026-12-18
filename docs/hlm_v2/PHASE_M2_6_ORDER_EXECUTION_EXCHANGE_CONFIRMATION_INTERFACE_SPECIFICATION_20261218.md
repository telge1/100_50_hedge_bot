# HLM V2 — Phase M2_6: Architecture interface specification (read-only)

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

# M2.6 — Order Execution and Exchange Confirmation Interface Specification

## Task 1 — Existing execution architecture

### Productive core (hot path)

| Component | Path | Responsibility | Inputs | Outputs / side effects | Mutation authority | Consumers |
|-----------|------|------------------|--------|------------------------|-------------------|-----------|
| **HlmLiveRealExecutor** | `src/hlm/execution/real_executor.py` (legacy re-export `dashboard/research_charts/hlm_live_real_execution_v1.py`) | Gated REAL writes: create, cancel, amend, trading-stop, position reconcile, DL-007 remainder | `prep` dicts, `symbol`, `setup_id`, order ids/links | `submit_out` with `exchange_success`, `confirm`, `actual_exchange_writes` | **Exchange only** when `real_execution_armed()` + `assert_p6_exchange_writes_forbidden` pass; does not own session JSON | `HlmLiveRealSession.submit_line_order`, worker bridge injectees, amend modules |
| **BybitOrderManager** | `order_engine/canonical.py` → `fixed_cycle_hedge_bot/order_manager.py` | HTTP transport (`_post`, `place_*`, `fetch_open_orders*`, `fetch_order_history`, trading-stop helpers) | Signed REST bodies | Bybit `retCode` / raw JSON | None (stateless transport) | `CentralOrderOperations`, optional trace wrapper via `maybe_wrap_order_manager_for_trace` |
| **CentralOrderOperations** | `order_engine/operations_v1.py` | Strategy-free façade: builds bodies via `order_engine/payload_builders.py`, calls OM | Typed kwargs / amend fields | `ExchangeCallResult` | None | `dispatch_prepared_order`, `dispatch_trading_stop_prep` in `src/hlm/execution/canonical_order_ops_bridge.py` |
| **Order preparation** | `hlm_live_order_prepare_v1.rebuild_order_preparation`, `prepare_line_order` → `hlm_live_conditional_prepare_v1.prepare_line_order` | Rebuild all `preview.prepared_orders` from chart lines + `LiveExchangeSnapshot` | Preview, optional `body` with session doc for links | `prepared_orders[]` (`prepare_only: true`, `body`, `order_link_id`) | Preview disk only (`save_preview` elsewhere) | `submit_line_order`, preview/start flows |
| **Conditional prep** | `hlm_live_conditional_prepare_v1` (`prepare_sell_stop_market_conditional`, `prepare_buy_stop_market_conditional`, `prepare_partial_short_close`, close-rest variants) | Tick-round triggers; `resolve_action_qty` for qty | Line, snap, `session_doc` for logical links | POST `/v5/order/create` or trading-stop bodies | None | `rebuild_order_preparation` |
| **Native trading-stop prep** | `hlm_exit_trading_stop_v1` (`build_e1_full_long_tp_trading_stop`, `build_e2_full_short_sl_trading_stop`); partial TP in conditional prep | E1/E2/DL-007 shapes for `/v5/position/trading-stop` | Prices, qty, setup id | Prepare dicts | None | `hlm_exit_sync_v1`, `execute_exit_drag`, P1HFG `_first_partial_tp_prep` (inline body in `hlm_hedge_execution_v1.py`) |
| **Order confirmation** | `src/hlm/execution/order_confirm/*` + `hlm/reconciliation/order_terminal_polling.resolve_order_terminal` | Post-ACK verification (open book / history / conditional untriggered) | OM, symbol, expected price/qty/trigger | `confirm.*`, `conditional_confirmed`, `terminal_confirmed` | None | `submit_out_from_central_result`, amend methods on executor |
| **REST read adapters** | `src/hlm/execution/positions_read_bridge.py`; OM `fetch_positions_read_result`; compose in `hlm_live_exchange_snapshot` / reconcile helpers | Position and order book reads | Symbol | Normalized positions / open orders | Updates `position_authority` via hedge tick / post-fill reconcile (outside executor) | Submit path, worker, coordinator evidence |
| **WS consumers** | `hlm_autonomous_worker_v1._on_ws_message` → execution apply + wake; `hlm_ws_execution_telemetry_v1` | Parse private executions; schedule worker ticks (not order submit) | WS payloads | Accounting hints, wake signals | Session via worker paths, not direct executor | Worker bridge ticks |
| **Pending intent** | `src/hlm/core/trading_manager/coordinator_pending_intent.py`; bridge `hlm_trade_coordinator_v1.py` | Reserve / finalize coordinator writes | `action`, `action_id`, `submit_out` | `session_doc.pending_intent` status transitions | **Session** via `mutate_real_session` port when enforcement on | All gated REAL writes |
| **Order map binding** | `hlm_live_real_chart_order_adapter_v1.bind_chart_line_to_exchange`; `hlm_live_partial_tp_bind_v1`, `hlm_live_close_rest_bind_v1`, `hlm_logical_order_link_v1` | Map `live_line_ref` → `order_id`, `order_link_id`, hedge_action metadata | Submit `confirm`, open orders before create | `session_doc.order_map` | **Session** | Coordinator, P1HFG, overlays |

### Harness / non-productive (do not treat as authority)

- `dashboard/vendor/core/bybit_order_manager.py` — legacy vendor copy; REAL path requires canonical class (`audit_order_manager_capabilities.is_canonical_class`).
- `fixed_cycle_hedge_bot/order_manager.py` when used outside `order_engine/canonical` credential scope tests.
- Order Lab direct OM bypass (listed in `src/hlm/safety/bypass_inventory.py`).
- `hlm_test_isolation_v1` / `hlm_test_positions_double` test doubles in unit tests.

### Dispatch contract (productive)

`canonical_order_ops_bridge.dispatch_prepared_order` routes `prep.body` to CO ops by shape:

- Conditional sell stop (hedge open / re-hedge): `side=Sell`, `positionIdx=2`, `triggerPrice`, `triggerDirection`, no `reduceOnly`.
- Close-rest buy stop: `side=Buy`, `positionIdx=2`, `reduceOnly=true`, `closeOnTrigger`.
- Market entry / reduce-only close / limits: order type and `reduceOnly` flag.
- Trading stops: `dispatch_trading_stop_prep` → `set_full_tp_sl`, `set_short_take_profit_partial`, etc.

---

## Task 2 — Complete exchange operation matrix

**Legend:** Auth = `require_coordinator_write_authorization` when `HLM_TRADE_COORDINATOR_ENFORCEMENT` on (default **off** on production per M2.4). Confirmation = post-REST-ACK, not fill-proof unless stated.

| Action | Authorization | Preparation | Executor method | Exchange API | Payload highlights (existing fields) | Confirmation | Persistence | Failure behavior |
|--------|---------------|-------------|-----------------|--------------|--------------------------------------|----------------|-------------|------------------|
| **Primary market entry** | `MAIN_LONG_OPEN` / short analog | `prepare_main_long_open` (Market IOC body) | `submit_prepared_order` → `long_market_open` | POST `/v5/order/create` | `category=linear`, `side=Buy`, `orderType=Market`, `qty`, `positionIdx=1`, `timeInForce=IOC`, `orderLinkId` | `wait_for_order_terminal` or entry WS-driven reconcile (market) | `order_map` entry row; pending intent; accounting on fill | `exchange_error`; DL-008 / emergency via `real_submit_prepared_with_fallback` when armed |
| **Primary limit entry** | Same | `prepare_main_long_open` Limit GTC | `long_limit_gtc` | POST create | `price` tick-rounded, `timeInForce=GTC` | `confirm_entry_limit_create` (open row match) | Same | `UNKNOWN_RECONCILIATION_REQUIRED` if ack ok but confirm fails; `ok` may still true for non-conditional per `submit_out_from_central_result` quirk |
| **Conditional hedge open** | `HEDGE_OPEN_50` | `prepare_sell_stop_market_conditional` or P1HFG via line rebuild | `short_stop_market_conditional` | POST create | `side=Sell`, `positionIdx=2`, `triggerPrice`, `triggerDirection` (1=rise, 2=fall), `triggerBy=LastPrice`, `orderType=Market`, `qty`, `timeInForce=IOC` | `confirm_hedge_stop_market_create` (**Untriggered** = success) | `lifecycle.hedge_*`, `order_map`, chart bind | `exchange_status_unknown`; ambiguous ACK → reconcile only in fallback (no DL-008 hedge) |
| **Partial TP (P1HFG)** | `HEDGE_CLOSE_25` | `_first_partial_tp_prep` in `hlm_hedge_execution_v1` **or** preview `prepare_partial_short_close` | `submit_trading_stop_prep` | POST `/v5/position/trading-stop` | `tpslMode=Partial`, `takeProfit`, `tpSize`, `tpOrderType=Market`, `positionIdx=2`, `tpTriggerBy=LastPrice` | Trading-stop submit uses simplified `confirm` in executor; bind reconciliation via `bind_partial_tp_after_create` | `tp_state`, `order_map`, `tp_submitted_qty` | Coordinator deny; insufficient hedge leg blockers in P1HFG |
| **Re-hedge** | `RE_HEDGE_50` | `prepare_sell_stop_market_conditional` (`re_hedge_50`) | Same as hedge open | POST create | Same shape as hedge open, new `orderLinkId` / logical link gen | `confirm_hedge_stop_market_create` | `rehedge_state`, `order_map` | Duplicate link recovery `110072` bump generation |
| **Close rest** | Close-rest create action (coordinator) | `prepare_partial_short_close` / long hedge close variant; auto path in `hlm_live_close_rest_execution_v1` | `submit_prepared_order` → buy stop reduce-only | POST create | `side=Buy`, `positionIdx=2`, `reduceOnly`, `closeOnTrigger`, `triggerPrice`, `qty` | Conditional create confirm | `close_rest_*`, `CLOSE_REST_AUTO_LINE_REF` in `order_map` | Deferred if trigger crossed; eligibility errors |
| **Initial long TP** | `INITIAL_LONG_TP_SYNC`, setup completion | `plan_initial_long_tp_exit_sync` / `build_e1_full_long_tp_trading_stop` | `submit_trading_stop_prep` | POST trading-stop | `tpslMode=Full`, `takeProfit`, `tpOrderType=Market`, `positionIdx=1` | Limited confirm object on submit | Exit state, order_map / legs | Economics blocked if canonical accounting diverges |
| **Dynamic TP / SL** | `DYNAMIC_BE_EXIT_SYNC` | `plan_dynamic_be_exit_sync` (E4) → E1/E2 bodies, cancel/replace plan | `submit_trading_stop_prep` / `execute_exit_drag` | POST trading-stop | Full or partial per leg; DL-007 ±1 tick from BE | Prepare-heavy; submit confirm stub + later reconciliation | `exit_levels`, dynamic arms | Emergency 100/100 lock blocks; pending intent duplicate denial (tg11 trace) |
| **Trigger price amend** | `ACTION_ORDER_TRIGGER_AMEND` | Native amend prep | `submit_hedge_conditional_trigger_amend` | POST `/v5/order/amend` | `triggerPrice` only | `confirm_hedge_conditional_trigger_amend` | Chart + session price fields | `110001` chart rollback; `needs_reconcile` |
| **Quantity amend** (re-hedge / close rest) | `REHEDGE_QTY_AMEND`, `CLOSE_REST_QTY_AMEND` | `required_rehedge_qty` / `reconcile_active_close_rest_qty` | `submit_hedge_conditional_qty_amend` | POST amend | `qty` string only | `confirm_hedge_conditional_qty_amend` | Locks: `rehedge_qty_amend_locked`, lifecycle amend state | `exchange_status_unknown` on timeout; `needs_reconcile` |
| **Entry limit amend** | Entry amend action | Chart drag / entry amend | `submit_entry_limit_amend` | POST amend | `price` | `confirm_entry_limit_amend` | Preview `limit_price` patch path | `ORDER_FILLED_DURING_AMEND`, `UNKNOWN_RECONCILIATION_REQUIRED` |
| **Order cancellation** | Coordinator + ownership checks | Cancel plans in hedge/exit modules | `cancel_setup_order`, `cancel_obsolete_partial_tp` | POST cancel / trading-stop clear | `orderId` or link; partial TP may `clear_short_take_profit` | `wait_for_order_terminal` **12s**; missing from book ≠ cancel proof | `order_map`, lifecycle terminal states | `terminal_confirmed` false → `ok` false |
| **Normal terminal cleanup** | `TRADE_EXIT_ORDER_CLEANUP` | `process_long_exit_order_cleanup_tick` plans | cancel batch fns → executor cancel | Cancel API | Per open hedge/entry rows | Terminal poll | Lifecycle reset flags | Blocked if position unknown |
| **DL-007 remainder** | `DL007_SHORT_REMAINDER` | `plan_dl007_remainder_close` in exit decisions | `submit_dl007_remainder_close` | POST create reduce-only market | `side`, `qty`, `positionIdx`, `reduceOnly=true`, `orderLinkId` | `submit_out_from_central_result` | Accounting-driven closure | Plan not `ARMED` → no write |

**Rounding:** Qty in create bodies → `format(qty, "f")` or float in OM payload builders; strategy `round_qty` DOWN to `qty_step` at prep. Prices → `round_trade_price` / `compute_entry_limit_price` HALF_UP to tick.

**Identity:** `hlm_order_ownership_v1` / `setup_order_link_id`; compact `h*` links max **36** chars (`BYBIT_ORDER_LINK_ID_MAX_LEN`). `order_belongs_to_setup` gate in executor.

---

## Task 3 — Execution and confirmation lifecycle

### Common pipeline (varies by family)

```mermaid
sequenceDiagram
    participant Orch as Orchestrator P1HFG / Session / Worker
    participant Coord as Coordinator
    participant PI as pending_intent
    participant Prep as rebuild_order_preparation / inline prep
    participant Ex as HlmLiveRealExecutor
    participant CO as CentralOrderOperations
    participant OM as BybitOrderManager
    participant Conf as order_confirm / terminal poll
    participant Sess as session_doc + order_map

    Orch->>Coord: evaluate / require_coordinator_write_authorization
    Coord->>PI: stage_pending_intent_for_write (if enforcement)
    Orch->>Prep: build prep body + orderLinkId
    Orch->>Ex: submit_prepared_order / amend / trading_stop
    Ex->>CO: dispatch_*
    CO->>OM: REST
    OM-->>Ex: retCode + orderId (ACK)
    Ex->>Conf: confirm_* or wait_for_order_terminal
    Conf->>OM: fetch open / history (poll 0.35s, timeout 8–12s)
    Ex-->>Orch: submit_out ok + confirm
    Orch->>PI: finalize_pending_intent_from_submit_out
    Orch->>Sess: bind_chart_line_to_exchange / bind_partial_tp_*
    Note over Sess: WS fill may arrive before/after REST confirm
    Orch->>Sess: post_fill reconcile, lifecycle merge, SM derive
```

### Outcome semantics (existing)

| State | Meaning | How established |
|-------|---------|-----------------|
| **Request submitted** | HTTP POST issued | `exchange_success` / `retCode==0` on create-amend |
| **Exchange acknowledgement** | Bybit accepted request | `order_id` returned; **not** fill |
| **Confirmed open order** | Limit/conditional visible with expected fields | `create_confirmed` / `conditional_confirmed` / open row match |
| **Partial fill** | `partiallyfilled` or cum_exec & leaves | Entry confirm classifier; WS accounting |
| **Confirmed fill** | Terminal filled or position/ledger updated | `resolve_order_terminal`, WS execution apply, accounting |
| **Confirmed cancellation** | Terminal status in TERMINAL_STATUSES **or** explicit cancel confirm | `wait_for_order_terminal`; **not** merely absent from open poll |
| **Rejection** | Definitive retCode / rejected status | `exchange_error`, `DEFINITIVELY_REJECTED` entry paths |
| **Unknown outcome** | ACK without confirm, or ambiguous amend | `UNKNOWN_RECONCILIATION_REQUIRED`, `exchange_status_unknown`, `needs_reconcile` |

### Per-family differences

- **Conditional hedge / re-hedge / close rest create:** Success = **untriggered** on book (`confirm_hedge_stop_market_create`), not terminal poll.
- **Limit entry:** Open-row price/qty match; no fill assumed.
- **Market entry / reduce-only market:** Often `wait_for_order_terminal` after ACK.
- **Trading-stop (partial/full):** Executor attaches lightweight confirm; binding modules may fetch open orders separately.
- **Amends:** `ok` gated on `confirm.confirmed` / `price_confirmed`; ACK alone leaves `needs_reconcile`.

### ACK succeeded, confirmation failed

- Entry limit amend: `ok=false`, status `UNKNOWN_RECONCILIATION_REQUIRED` or filled-during-amend paths (`real_executor.py` 288–313).
- Hedge qty amend: `exchange_status_unknown` if confirm timeout (428–444).
- Conditional create: `real_submit_prepared_with_fallback` treats ambiguous hedge ACK as reconcile-only (no emergency hedge).
- `submit_out_from_central_result`: for non-conditional, **exchange_success with failed confirm may still set `ok=true`** (lines 98–102) — **confirmed behavioral quirk** for some market paths.

---

## Task 4 — Quantity and price authority (execution payload)

### Does execution recalculate prepared qty/price?

| Path | Recalculation at submit? |
|------|--------------------------|
| **`submit_line_order`** | **Yes — full rebuild:** `reconcile_exchange_snapshot()` then `rebuild_order_preparation` → `resolve_action_qty` on fresh `snap` (`hlm_live_real_session_v1` 1593–1602, `hlm_live_order_prepare_v1` 77–89). |
| **P1HFG partial TP** | **No preview rebuild:** qty from `first_hedge_partial_tp_qty(cum_hedge)`; prep built inline (`hlm_hedge_execution_v1` 845–878). Trigger from chart authority. |
| **P1HFG hedge open** | Qty from `net_initial_hedge_open_qty` at tick; submit uses line rebuild qty from snap at lock time. |
| **Amends** | New `qty`/`triggerPrice` from coordination modules at amend time; not from stale prep. |
| **Dynamic exits** | Prices from BE + DL-007 at sync time; drag uses `execute_exit_drag` with new price. |

### Partial TP formula split (M2.5 preserved)

- **Preview / chart prepare (`hedge_close_25`):** `partial_close_25_qty(planned_q0)` → **0.25 × Q0** (`hlm_live_qty_state_v1`, `strategy/partial_tp`).
- **Productive P1HFG submit:** `0.5 × hedge_cum_filled_qty` (`first_hedge_partial_tp_qty`). Numerically equal for 500/250 illustration only; **authoritative inputs differ**.

### Coordinator exposure vs passed accounting (confirmed)

`evaluate_trade_coordinator` **always** sets:

```335:337:src/hlm/core/trading_manager/coordinator_evaluate.py
    long_q, short_q = coordinator_exposure_qtys(
        session_doc, accounting_long=accounting_long, accounting_short=accounting_short
    )
```

`coordinator_exposure_qtys` **replaces** passed values when `position_authority.freshness ∈ {fresh, hint_only}` and `current_*_qty` present (`coordinator_action_evidence.py` 41–46).

**Therefore:** Passing `accounting_long=snap.long_qty` from P1HFG or submit_line does **not** guarantee coordinator uses those numbers if PA `current_*` differs. Caller-passed accounting is a **fallback seed**, not an override of fresh/hint authority.

**Execution payloads** for line submit use **`exchange_snapshot_for_preview`** after reconcile (`submit_line_order` 1667–1686), not coordinator_exposure — **second divergence** between gate evidence and payload sizing.

### Authority matrix (final payload)

| Order family | Price source | Qty source | Executor mutates? |
|--------------|--------------|------------|---------------------|
| Entry market/limit | Strategy limit or market; tick round at prep | `resolve_main_open_qty` / snap `planned_q0` | Rebuild at submit from REST snap |
| Hedge open / re-hedge | Chart trigger → `round_trade_price` | `net_initial_hedge_open_qty` or `resolve_action_qty` | Rebuild uses snap legs + pending open |
| P1HFG partial TP | Chart / `_authoritative_trigger_for_line` | `first_hedge_partial_tp_qty` | **Fixed at P1HFG prep** |
| Preview partial TP (manual line) | Line trigger | **0.25×Q0** via rebuild | Rebuild at submit |
| Close rest | Hedge entry × offset; tick round | `compute_close_rest_order_qty` | Auto exec at tick; manual via rebuild |
| Close rest amend | N/A | `round_qty(short_qty)` from exit coord exposure | Amend string only |
| Re-hedge amend | N/A | `compute_required_rehedge_qty` | Amend string only |
| Initial / dynamic TP-SL | Config / DL-007 ± tick | Full long or partial sizes from exit plans | Trading-stop body as prepared |
| DL-007 remainder | Plan | Plan `close_plan.qty` | float in body |

---

## Task 5 — Existing execution safety

| Mechanism | Location | Business vs transport |
|-----------|----------|------------------------|
| **REAL arming** | `hlm.safety.real_execution_gate`, `HLM_LIVE_REAL_WRITES`, user arm | Transport gate |
| **Exchange write guard** | `assert_hlm_exchange_write_allowed` | Transport |
| **Duplicate prevention** | `pending_intent` in-flight same action; `hedge_create_locked` / amend locks; `close_rest_create_locked`; logical link generation bump on `110072` | Confirmation / reservation |
| **Order ownership** | `order_belongs_to_setup`, foreign link reject | Business |
| **Trade generation** | Session `trade_generation`; worker discards stale gens; clean-start archives | Business |
| **Unknown submission** | `pending_intent` status `unknown`; `exchange_status_unknown`; reconcile flags | Confirmation |
| **Partial fills** | Accounting ledger + WS; conditional still untriggered | Business accounting |
| **Unconfirmed amend/cancel** | `needs_reconcile`, `terminal_confirmed` false, `UNKNOWN_RECONCILIATION_REQUIRED` | Confirmation |
| **Position reconcile before dependent writes** | `dependent_position_writes_blocked` blocks P1HFG partial/close-rest; `serialized_setup` lock | Business safety |
| **Scope gates** | `hedge_execution_writes_allowed`, entry-only preview skip, emergency lock, economics block on BE/initial TP | Business |
| **Notional / min qty** | `opening_notional_blockers`, lifecycle blockers | Business validation |

No new guards documented; enumeration only.

---

## Task 6 — Execution timing and dependencies (evidence-backed)

### Measured (tg11 REAL, C01–C03)

| Segment | ~ms | Evidence |
|---------|-----|----------|
| Entry gate → Bybit return | 826 | Trace analysis §B |
| Hedge gate → create confirmed | 3709 | §B |
| └ traced create after `order_plan` | 783 | §B |
| └ **untraced gap before `order_plan`** | **2926** | Agent2 LATENCY_CORRELATION §Ranked #1 |
| Re-hedge gate → create | 1490 (850 REST position + 638 create) | §B / Agent2 |
| Post-fill reconcile retry | 450–900 | §B |

### ~2926 ms interval (preserved distinction)

- **Confirmed:** Occurs inside `HlmLiveRealSession.submit_line_order` between coordinator gate (`11:43:59.713Z`) and `order_plan` (`11:44:02.639Z`).
- **Confirmed:** **No** `bybit_transport` line in that window; **783 ms** create is separate traced REST.
- **Not classified as:** proven non-exchange-only, removable, or solely `time.sleep` (none on hedge path).
- **Source-attributed candidates in window:** `serialized_setup`, `reconcile_exchange_snapshot` (GET positions), `rebuild_order_preparation`, `save_real_session`, logical link apply.
- **Insufficient evidence:** fraction of 2926 ms spent in position GET vs CPU rebuild; `hedge_line_timing` marks exist in code but **were not in preserved slice**.

### Instrumentation available (static)

- `HedgeExecutionTiming` / `hlm_hedge_execution_timing_v1` (P1HFG + `hedge_line_timing` on submit).
- `current_start_timing` marks in `submit_out_from_central_result` (`create_ack`, `conditional_confirm_*`, `terminal_wait_*`).
- `hlm_execution_trace_v1` (`order_plan`, `bybit_transport`, `coordinator_write_gate`, `order_create_confirmed`).
- OM trace wrapper when armed.

### Sequential REST (confirmed on paths, not all measured)

- Submit line: mandatory `reconcile_exchange_snapshot` before rebuild (even immediately after post-fill REST).
- Create/amend: open-order fetches inside confirm modules (poll loops `poll_sec=0.35`).
- Cancel: `wait_for_order_terminal` up to **12s**.
- Preview prepare: serial compose sections (~1.8–2.3 s when logged).

**Do not** infer removing REST confirm without equivalence — not supported by evidence.

---

## Task 7 — Component isolation and verification

| Area | Existing artifacts | Independent op testing? |
|------|-------------------|-------------------------|
| **Mock exchange** | Test OM + `apply_hlm_test_isolation`; `hlm_test_positions_double` | Yes for executor dispatch with stub OM |
| **Executor / CO parity** | `test_hlm_p1g_canonical_real_execution_v1.py`, `test_hlm_p1gb_central_order_parity_v1.py` | Yes (dry_run CO when disarmed) |
| **Payload builders** | `order_engine/payload_builders` used in lab tests | Pure JSON tests |
| **Order confirm** | `test_hlm_p1hegl_entry_create_confirm_v1.py`, hedge cancel confirmation tests | With mocked open-order rows |
| **Partial fill / unknown** | Clean-start lifecycle, native amend latency suites, `real_submit_prepared_with_fallback` tests | Mock + trace fixtures |
| **Amend / cancel** | `test_hlm_native_amend_latency_*`, partial TP native amend | Mock OM |
| **Full lifecycle** | `test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py`, `test_hlm_final_e2e_functional_acceptance_v1.py` | Integrated mock backend |

**Personally REAL-verified (partial):** tg11 DOGEUSDT trade gen 11 — hedge create, partial TP order create, re-hedge create, native amends (`HLM_V2_CORRECTIONS_01_02_03_POST_DEPLOY_REAL_TRACE_ANALYSIS_20261218.md`). Not every operation (close rest, uncertain-amend branch, full BE closure) exercised.

---

## Task 8 — Final specification (A–K)

### A. Productive execution architecture diagram

```mermaid
flowchart TB
    subgraph dashboard [dashboard/research_charts]
        WB[hlm_live_real_worker_bridge_v1]
        SESS[HlmLiveRealSession.submit_line_order]
        P1[process_p1hfg_tick]
        PREP[hlm_live_conditional_prepare_v1 + rebuild_order_preparation]
        WB --> P1
        WB --> SESS
        P1 -->|submit_*_fn| SESS
    end
    subgraph hlm_exec [src/hlm/execution]
        EX[HlmLiveRealExecutor]
        BR[canonical_order_ops_bridge]
        CF[order_confirm/*]
    end
    subgraph engine [order_engine]
        CO[CentralOrderOperations]
        PB[payload_builders]
        CO --> PB
    end
    OM[BybitOrderManager canonical]
    SESS --> PREP
    SESS --> EX
    EX --> BR --> CO --> OM
    EX --> CF
    OM -->|REST| BYBIT[Bybit v5 API]
```

### B. Exchange operation matrix
Task 2 table.

### C. Sequence diagrams
Task 3 common pipeline + per-family notes.

### D. Exact payload contracts
Task 2 “Payload highlights” + `order_engine/payload_builders.py` / `OrderPayload.to_json()` field names (`orderLinkId`, `triggerDirection`, `positionIdx`, `reduceOnly`, `closeOnTrigger`, trading-stop `tpslMode`, `tpSize`).

### E. Quantity and price authority matrix
Task 4.

### F. Execution safety responsibilities
Task 5.

### G. Latency evidence and unresolved intervals
Task 6 — **2926 ms untraced** explicitly **unresolved**; **783 ms** traced hedge create.

### H. Isolation and verification coverage
Task 7.

### I. Interfaces that can remain unchanged (evidence-based)

- `HlmLiveRealExecutor` public methods and inject fn signatures on worker bridge.
- `dispatch_prepared_order` / `dispatch_trading_stop_prep` routing table.
- `CentralOrderOperations` + canonical `BybitOrderManager` transport.
- `order_confirm` modules and `resolve_order_terminal` poll contract.
- `pending_intent` schema `p3_pending_intent_v1` staging/finalize hooks.
- Prepare-only dict shape (`ok`, `prepare_only`, `body`, `order_link_id`, `endpoint`).

### J. Confirmed discrepancies, structural risks, insufficient evidence

| ID | Type | Summary |
|----|------|---------|
| J-1 | **Confirmed** | Coordinator uses `coordinator_exposure_qtys`, not raw passed accounting, when PA fresh/hint. |
| J-2 | **Confirmed** | Submit payloads use rebuild snap; P1HFG partial TP bypasses rebuild qty formula. |
| J-3 | **Confirmed** | Partial TP **0.25×Q0** (preview) vs **0.5×cum hedge** (P1HFG). |
| J-4 | **Confirmed** | `submit_out_from_central_result` may set `ok=true` on exchange_success despite weak confirm for some non-conditional creates. |
| J-5 | **Structural risk** | Mandatory pre-submit `reconcile_exchange_snapshot` duplicates recent REST (tg11: 5 ms after post-fill confirm). |
| J-6 | **Insufficient evidence** | Root cause split of **2926 ms** gap; `hedge_line_timing` not archived for tg11. |
| J-7 | **Insufficient evidence** | Full trading-stop submit confirm strength vs bind-time reconciliation. |

### K. Unresolved decisions (operator approval)

1. Align coordinator exposure with submit-path snap for enforcement gates.
2. Single partial-TP qty authority across preview and P1HFG.
3. Whether to tighten `ok` semantics when REST ACK succeeds but confirm fails (market paths).
4. Policy on pre-submit position GET when worker/post-fill already confirmed same book.
5. Production default for `HLM_TRADE_COORDINATOR_ENFORCEMENT` given pending-intent + exposure coupling.

---

**STOP — M2.6 ready for joint interface review.** No implementation plan.
