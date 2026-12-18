# HLM V2 — Phase M2_5: Architecture interface specification (read-only)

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

# M2.5 — Trading Component Interface & Business Logic Specification

## Task 1 — Component inventory (8 components)

Legend: **Calc** = pure math; **Orch** = tick/branch selection; **Auth** = coordinator / lifecycle authorization; **Exec** = exchange submit; **Persist** = session/lifecycle/accounting.

---

### 1. Primary Entry

| Dimension | Detail |
|-----------|--------|
| **Productive sources** | `dashboard/research_charts/hlm_live_service_v1.py` (`_live_start_impl`, `live_start`); `hlm_live_real_session_v1.py` (REAL session arm/submit); `hlm_live_order_prepare_v1.py`, `hlm_live_qty_state_v1.py` (`resolve_action_qty` → `main_long_open` / `main_short_open`); `hlm_live_entry_preparation_v1.py` (`validate_entry_config`, `hedge_auto_placement_allowed`); coordinator: `hlm_trade_coordinator_v1.py` + `src/hlm/core/trading_manager/coordinator_write_authorization.py` (via bridge). |
| **Modular** | `src/hlm/strategy/entry/calculator.py` — `resolve_main_open_qty`, `resolve_main_long_open_qty`, `compute_entry_limit_price`, `validate_entry_strategy_fields`; models in `strategy/entry/models.py`. |
| **Legacy orchestration** | Preview lock/arm, conditional prepare, worker generation sync, chart bindings, post-fill reconcile (`hlm_central_post_fill_reconcile_v1.py` → `src/hlm/reconciliation/post_fill_reconcile.py`). |
| **Inputs** | Strategy: `planned_long_qty` / planned Q0 (contracts, `Decimal`); `entry_type`, `limit_price`; snapshot: `long_qty`, `short_qty`, `variant`, `adopt_existing_long`; instrument `qty_step`, tick size. |
| **Outputs** | Resolved entry `qty` (`Decimal`, contracts); rounded limit price (`str`); validation `ok` + `rule` / `error`. |
| **Calc responsibility** | **Calc:** `round_qty` (hedge calculator), planned Q0 vs adopt-existing-long rules. **Orch:** live start chooses entry-only vs full hedge. **Auth:** coordinator `MAIN_LONG_OPEN` / short-primary analog when enforcement on. **Exec:** `HlmLiveRealExecutor` / session submit path (not re-derived here). |
| **Order prep** | `hlm_live_qty_state_v1.resolve_action_qty(hedge_action="main_long_open")` → modular entry calculator. |
| **Exchange consumer** | Entry conditional/market APIs via live session + order prepare modules. |
| **Session mutations** | `session_doc` entry terminal fields, `trade_generation`, accounting ledger init, `position_authority`, pending entry intents, `order_map` on fill. |
| **Lifecycle / SM** | Pending entry gates (`pending_entry_gate`); SM S2 `ENTRY_PENDING` → S3 `LONG_CONFIRMED` / `SHORT_CONFIRMED` via `snapshot_derive.py`. |
| **Dependencies** | Instrument meta; optional hedge preview lines (`hedge_auto_placement_allowed`). |
| **Logging** | `hlm_execution_trace_v1` on worker/cancel paths; observability package at V2 boundaries (hot path still trace-centric). |
| **Tests** | `tests/hlm_v2/test_entry_calculator.py`; `dashboard/research_charts/tests/test_hlm_short_primary_s3_entry_initial_hedge_mock_v1.py`; clean-start lifecycle tests. |

---

### 2. Initial Primary TP (Initial Long TP)

| Dimension | Detail |
|-----------|--------|
| **Productive sources** | `hlm_live_real_initial_tp_authorization_v1.py`; `hlm_exit_sync_v1.py` (`plan_initial_long_tp_exit_sync`); `hlm_exit_phase_v1.py` / `hlm_exit_state_v1.py`; worker: `hlm_live_real_worker_bridge_v1.py` (tick ordering, not `process_p1hfg_tick`). |
| **Modular** | Exit **prices** via `hlm_exit_decisions_v1.dl007_be_tick_exit_prices` + trading-stop builders; no standalone “initial TP qty” calculator (full long position qty). |
| **Legacy orchestration** | Initial vs dynamic phase (`initial_phase_active`, `exit_phase`, `dynamic_exits_armed`); chart overlay sync; cancel/replace prepare (`hlm_exit_cancel_replace_v1.py`). |
| **Inputs** | `initial_long_tp_price` (strategy or exit state); accounting long/short qty & avgs; open orders snapshot; coordinator evaluation. |
| **Outputs** | Trading-stop prepare payloads (full long TP); setup-completion markers. |
| **Calc** | **Calc:** tick-rounded TP price from configured initial level (not BE formula). **Decision:** initial phase active and price present. **Auth:** `ACTION_INITIAL_LONG_TP_SYNC`, `ACTION_INITIAL_LONG_TP_SETUP_COMPLETION`; economics blocked if canonical accounting diverges (`economics_action_blocked`). |
| **Order prep** | `plan_initial_long_tp_exit_sync` (prepare-only; `order_execution_disabled` in sync planners). |
| **Exec** | REAL exit sync submit path after authorization (worker bridge). |
| **Session** | Exit state persistence, initial TP order ids in `order_map` / exit legs. |
| **Lifecycle / SM** | Overlaps S5+; not driven by hedge lifecycle `tp_state` (that is partial hedge TP). |
| **Dependencies** | Confirmed long position; hedge optional per phase policy. |
| **Tests** | `test_hlm_real_initial_long_tp_lifecycle_v1.py`, `test_hlm_long_exit_order_cleanup_v1.py`. |

---

### 3. Hedge Open

| Dimension | Detail |
|-----------|--------|
| **Productive sources** | **Orch:** `hlm_hedge_execution_v1.py` `process_p1hfg_tick` (hedge branch); **qty:** `hlm_hedge_lifecycle_v1.py` `net_initial_hedge_open_qty`; **math bridge:** `hlm_hedge_targets_v1.initial_hedge_qty` → `src/hlm/strategy/hedge/calculator.py`; **position:** `src/hlm/execution/primary_hedge_position_contract.py` → `hedge_position_confirm.resolve_*_for_hedge_tick`. |
| **Modular** | `initial_hedge_qty`, `compute_hedge_open_qty`, `round_qty`, `emergency_hedge_*` (G1). |
| **Legacy** | Lifecycle `hedge_state`, chart trigger authority, opening hedge cancel (`hlm_hedge_open_cancel_v1.py`), `submit_hedge_fn` injection from worker bridge. |
| **Inputs** | Confirmed primary leg qty (contracts); opposite leg filled + **pending** opening hedge from exchange snapshot + `order_map`; `qty_step`; trigger from chart/session. |
| **Outputs** | `qty` to open; `target` (= 0.5× primary); rule string; blockers. |
| **Calc** | **F1:** `target = initial_hedge_qty(primary)`; **need** = `target - (hedge_leg + pending_open)`, `round_qty` DOWN. **Orch:** crossed-trigger block, notional blockers. **Auth:** `ACTION_HEDGE_OPEN_50` coordinator gate. |
| **Prep** | `net_initial_hedge_open_qty` then `submit_hedge_fn(live_line_ref=...)`. |
| **Exec** | Conditional hedge open via live hedge line submit (injected fn). |
| **Session** | `lifecycle.hedge_*`, `order_map`, `hedge_cum_filled_qty`, `position_authority` updates on REST reconcile. |
| **SM** | S4 `HEDGE_PENDING` / S5 `HEDGE_CONFIRMED` from lifecycle + position qtys (`_position_qtys` uses `observed_rest_*` first). |
| **Dependencies** | Primary entry confirmed; full hedge preview; open-order snapshot for pending deduction. |
| **Tests** | `test_hlm_p1hfg_initial_hedge_partial_tp_v1.py`, `test_hlm_p1hfh_hedge_execution_safety_v1.py`, `tests/hlm_v2/test_hedge_calculator.py`. |

---

### 4. Partial TP (first hedge partial — P1HFG)

| Dimension | Detail |
|-----------|--------|
| **Productive sources** | `process_p1hfg_tick` (TP branch); `hlm_hedge_lifecycle_v1.first_hedge_partial_tp_qty`; prep: `_first_partial_tp_prep` / `_first_partial_long_tp_prep`; bind: `hlm_live_partial_tp_bind_v1.py`; auth: `ACTION_HEDGE_CLOSE_25`. |
| **Modular (parallel contract)** | `src/hlm/strategy/partial_tp/calculator.py` **F2:** `partial_close_25_qty` = **0.25 × Q0**; used by `hlm_live_qty_state_v1` for chart/action-line **preview** qty (`hedge_close_25`), **not** by P1HFG submit qty. |
| **Legacy** | `tp_state`, `first_tp_done`, trading-stop partial API; post-bind automatic `process_automatic_rehedge_v1` **same tick**. |
| **Inputs (productive)** | `cum_hedge` / `hedge_cum_filled_qty` and live `hedge_leg_qty` (contracts); hedge TP leg must cover `tp_qty`; trigger from chart authority. |
| **Outputs** | `tpSize` in trading-stop body; `tp_submitted_qty` in lifecycle. |
| **Calc** | **Productive:** `tp_qty = round_down(0.5 × filled_hedge_qty)` (`first_hedge_partial_tp_qty`). **F2 (elsewhere):** `0.25 × Q0`. **Decision:** hedge filled/partial, not `first_tp_done`, gate off reconcile block. |
| **Auth** | Coordinator gate with `accounting_long`/`short` = **P1HFG tick** `long_qty`/`short_qty` (position assess path), not `coordinator_exposure_qtys`. |
| **Exec** | `submit_tp_fn(prep=prep)`. |
| **Session** | `tp_*` lifecycle, `order_map`, `hedge_close_25_fill_confirmed`, accounting completion hooks. |
| **SM** | S6/S7 partial TP states tied to lifecycle `tp_state` + fill flags. |
| **Tests** | `test_hlm_p1hfg_initial_hedge_partial_tp_v1.py`, `test_hlm_partial_tp_*`, `tests/hlm_v2/test_partial_tp_calculator.py` (F2 only). |

---

### 5. Re-Hedge

| Dimension | Detail |
|-----------|--------|
| **Productive sources** | `hlm_live_rehedge_execution_v1.py` `process_automatic_rehedge_v1`; qty: `hlm_live_rehedge_qty_v1.py` → `src/hlm/strategy/rehedge/calculator.py`; amend: `hlm_live_rehedge_qty_amend_v1.py`, `hlm_live_rehedge_coordination_v1.py`; confirm: `hlm.execution.order_confirm.rehedge_qty_amend`. |
| **Modular** | `compute_initial_rehedge_qty` (pending partial TP projection), `compute_required_rehedge_qty` (pending other re-hedge orders), `re_hedge_target_qty` (F4). |
| **Legacy** | `rehedge_state`, order_map `re_hedge_50`, coordinator `ACTION_RE_HEDGE_50`, qty amend locks. |
| **Inputs** | Primary & hedge leg qtys; `pending_partial_tp` from lifecycle/order_map; `pending_opening_rehedge_qty` from book; `qty_step`. |
| **Outputs** | Opening re-hedge qty or amend target qty. |
| **Calc** | **Initial:** `max(0, 0.5×primary − (hedge_leg − pending_partial_tp))` rounded down. **Amend:** `max(0, 0.5×primary − hedge_leg − pending_other_open)`. |
| **Auth** | Per-action coordinator gates on submit/amend paths. |
| **Exec** | `submit_rehedge_fn`; amend via `submit_rehedge_qty_amend_fn`. |
| **Session** | `rehedge_*` lifecycle, locks, order_map. |
| **SM** | S8 hedge cycle when rehedge active. |
| **Tests** | `test_hlm_dynamic_rehedge_v1.py`, `test_hlm_rehedge_after_tp_ack_staging_v1.py`, `tests/hlm_v2/test_rehedge_calculator.py`. |

---

### 6. Close Rest

| Dimension | Detail |
|-----------|--------|
| **Productive sources** | `hlm_live_close_rest_execution_v1.py` `process_automatic_close_rest_v1`; trigger: `hlm_live_close_rest_offset_v1.py` → `compute_close_rest_trigger`; qty: `compute_close_rest_order_qty` / `assess_close_rest_qty_eligibility`; coordination: `hlm_live_exit_order_coordination_v1.reconcile_active_close_rest_qty`. |
| **Modular** | `src/hlm/strategy/close_rest/calculator.py` (offset migration, trigger, remaining-leg qty). |
| **Legacy** | `close_rest_state`, hedge fill VWAP ref, deferred trigger, native amend preflight. |
| **Inputs** | Long/short after partial TP; confirmed hedge entry price; strategy offset; `partial_tp_fill_confirmed` gate; prices for crossed check. |
| **Outputs** | Conditional order qty (= **remaining hedge leg** rounded); trigger price string. |
| **Calc** | Eligibility: hedge leg must be **&lt; 0.5×primary** (partial TP took half). **Qty:** `round_qty(remaining_hedge_leg)`. **Trigger:** `hedge_open_price × (1 + signed_offset%/100)`, tick HALF_UP. **Amend:** `want = round_qty(short_qty)` (LONG-primary) on active order. |
| **Auth** | Close rest create + `ACTION_CLOSE_REST_QTY_AMEND` coordinator. |
| **Exec** | `submit_close_rest_fn`; amend via exit coordination. |
| **Session** | `close_rest_*`, `confirmed_hedge_entry_price`, order_map `CLOSE_REST_AUTO_LINE_REF`. |
| **SM** | Close rest substates in lifecycle merge; S8/S9 transitions. |
| **Tests** | `test_hlm_automatic_close_rest_v1.py`, `test_hlm_partial_tp_fill_close_rest_gate_v1.py`, `tests/hlm_v2/test_close_rest_calculator.py`. |

---

### 7. Dynamic Break-even

| Dimension | Detail |
|-----------|--------|
| **Productive sources** | `hlm_combined_be_v1.compute_combined_be` → `src/hlm/strategy/break_even/calculator.py`; sync planner: `hlm_exit_sync_v1.plan_dynamic_be_exit_sync`; worker: `hlm_worker_engine_v1.py`; auth: `hlm_live_real_dynamic_be_authorization_v1.py` / `hlm_live_real_exit_sync_v1.py`. |
| **Modular** | `combined_be_price`, `net_pnl_at_price`, `compute_combined_break_even`, ledger revision hash. |
| **Legacy** | DL-006/DL-007 decisions, emergency 100/100 lock, cancel/replace, trading-stop legs. |
| **Inputs** | Accounting: `long_qty`, `short_qty`, avgs, `realized_gross_pnl`, `fees_paid`, `funding_net`, `ledger_revision`; optional mark (PnL display only for BE **price**). |
| **Outputs** | BE price; DL-007 long TP / short SL offsets (±1 tick tradeable); prepare payloads. |
| **Calc** | **BE price:** solve `net_pnl_at_price(p)=0` with fee close term `fee_close×(q_l+q_s)×price`; quantize `1e-8`. **Decision:** emergency lock, BE status ok, mark vs BE for DL-006. |
| **Auth** | `DYNAMIC_BE_EXIT_SYNC` coordinator; economics gate on canonical accounting. |
| **Exec** | Worker REAL exit sync submit (separate from P1HFG). |
| **Session** | `exit_levels`, dynamic arms, overlay legs. |
| **SM** | Exit phase `dynamic`; not identical to hedge `tp_state`. |
| **Tests** | `test_hlm_p5a_combined_be_v1.py`, `test_hlm_real_be_exit_overlay_integration_v1.py`, `tests/hlm_v2/test_break_even_calculator.py`. |

---

### 8. Normal Trade Exit

| Dimension | Detail |
|-----------|--------|
| **Productive sources** | `hlm_live_full_trade_closure_v1.py` `process_full_trade_be_closure_tick`; remainder: `plan_dl007_remainder_close` in `hlm_exit_decisions_v1.py`; cleanup: `process_long_exit_order_cleanup_tick` in `hlm_hedge_open_cancel_v1.py`; coordinator `ACTION_TRADE_EXIT_ORDER_CLEANUP`, `ACTION_DL007_SHORT_REMAINDER`. |
| **Modular** | DL-007 price math (decisions module); BE remainder logic tied to accounting. |
| **Legacy** | Confirmed snapshot for closure scenario; worker ordering in `hlm_live_real_worker_bridge_v1.py`. |
| **Inputs** | Accounting + `confirmed_snapshot`; which legs remain after BE exits. |
| **Outputs** | Cancel/submit plans for residual shorts/long cleanup. |
| **Calc** | Scenario classification (`both_flat`, `long_exit_short_remainder`, …). **Exec sequencing:** long TP / short SL fills then DL-007 remainder. |
| **SM** | S10 `COMPLETED` when flat + cleanup done. |
| **Tests** | `test_hlm_real_be_execution_authorization_trade_closure_v1.py`, clean-start closure in `test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py`. |

---

## Task 2 — Exact calculation contracts

| Quantity / formula | Authoritative implementation | Formula & rounding | Authoritative input |
|--------------------|------------------------------|--------------------|---------------------|
| **Primary position qty (entry)** | `strategy/entry/calculator.py` | Variant B adopt: `round_qty(existing long)`; else `round_qty(planned_q0)` DOWN to step | **Strategy** `planned_q0`; **confirmed** long for adopt |
| **Initial hedge (F1)** | `strategy/hedge/calculator.py` | `0.5 × primary_ref`, `round_qty` DOWN | **Confirmed primary** at tick (`net_initial_hedge_open_qty` uses assess qtys) |
| **Net hedge open** | `hlm_hedge_lifecycle_v1.net_initial_hedge_open_qty` | `need = target − (hedge_leg + pending_open)` | Confirmed legs + **exchange open orders** (mapped) |
| **Partial TP (P1HFG)** | `first_hedge_partial_tp_qty` | `0.5 × filled_hedge_qty` DOWN | **Lifecycle/cum hedge fill**, not Q0 |
| **Partial TP (F2 / chart)** | `partial_close_25_qty` | `0.25 × Q0` DOWN | **planned_q0** from preview snapshot |
| **Re-hedge initial** | `compute_initial_rehedge_qty` | `max(0, 0.5×primary − (hedge − pending_tp))` | Confirmed legs + **pending partial TP** from lifecycle |
| **Re-hedge amend** | `compute_required_rehedge_qty` | `max(0, 0.5×primary − hedge − pending_other_rehedge)` | Legs + **order book** pending |
| **Re-hedge target (F4)** | `re_hedge_target_qty` | `max(0, 0.5×Q0 − hedge_leg)` | **Q0 reference** + hedge leg (used in qty_state preview) |
| **Close rest qty** | `compute_close_rest_order_qty` | Full **remaining hedge leg** rounded DOWN | Confirmed long/short at execution |
| **Close rest trigger** | `compute_close_rest_trigger` | `hedge_open × (1 + offset%/100)`; price ROUND_HALF_UP to tick | **Confirmed hedge entry** VWAP + strategy offset |
| **Close rest amend** | `reconcile_active_close_rest_qty` | `want = round_qty(short_qty)` (LONG-primary path) | **Coordinator exposure** long/short in exit coord |
| **Combined BE** | `combined_be_price` | Rational formula in `break_even/calculator.py`; `1e-8` quantize | **Accounting ledger** fills (not mark for price) |
| **Dynamic TP/SL** | `dl007_be_tick_exit_prices` | `tradeable_BE ± tick` per instrument | BE math price + tick metadata |
| **Unrealized / realized PnL** | `net_pnl_at_price`, ledger fields | Long: `q×(p−avg)`; Short: `q×(avg−p)`; fees paid + projected close fee + funding | **Accounting** + optional mark |
| **Fees / funding** | `BreakEvenAccountingInput` | `fees_paid`, `funding_net`, `DEFAULT_FEE_CLOSE` on future close notional | Ledger / execution accounting |

**Input classes:** strategy parameters (Q0, offsets, initial TP); **REST-confirmed** (`observed_rest_*`, reconcile norm); **accounting** (fill-driven ledger); **WS/hints** (`current_*`, `fresh_positions_fn`); **preview** (planned_q0, triggers).

---

## Task 3 — Authorization vs order sizing (quantity authority matrix)

**Global rules (confirmed):**

- **State machine** (`snapshot_derive._position_qtys`): prefers `position_authority.observed_rest_*`, else `current_*`, else accounting.
- **P1HFG tick** (`resolve_primary_position_for_hedge_tick`): starts accounting → optional `fresh_positions_fn` → REST `rest_norm` when primary flat path needs reconcile; **does not** use `coordinator_exposure_qtys`.
- **Exit coordination** (`process_exit_order_coordination_v1`): uses **`coordinator_exposure_qtys`** (`current_*` when `freshness ∈ {fresh, hint_only}`).
- **P1HFG coordinator gates** (hedge open, partial TP): pass **`long_qty`/`short_qty` from position assess**, not coordinator exposure helper.

| Action | SM qty | Coordinator evaluate* | Calculator input | Prepared order qty | Exchange payload |
|--------|--------|------------------------|------------------|--------------------|------------------|
| Main entry open | `observed_rest` / acct | `coordinator_exposure` + evidence matrix | `planned_q0`, snapshot legs | `resolve_main_open_qty` | Session submit body |
| Hedge open 50 | `observed_rest` | Assess qtys at gate† | `net_initial_hedge_open_qty(long,short,snap)` | `qty_plan["qty"]` | Conditional hedge `qty` |
| Partial TP (P1HFG) | `observed_rest` | Assess qtys at gate† | `0.5×cum_hedge` | `prep.body.tpSize` | Trading-stop partial |
| Re-hedge open | `observed_rest` | Accounting / coord paths in module | `compute_initial_rehedge_qty` | Re-hedge prep | Conditional qty |
| Re-hedge amend | `observed_rest` | `required_rehedge_qty` legs from accounting‡ | `compute_required_rehedge_qty` | Amend payload | Amended qty |
| Close rest create | `observed_rest` | `cr_accounting` from P1HFG tick | `compute_close_rest_order_qty` | Submit fn | Conditional qty |
| Close rest amend | `observed_rest` | **`coordinator_exposure`** in exit coord | `round_qty(short_qty)` | Amend fn | New `qty` |
| Dynamic BE exits | Accounting canonical for economics | Coordinator + economics block | DL-007 from BE | Trading-stop prepare | Native TP/SL |
| Full trade closure | `confirmed_snapshot` preferred | Coordinator allowed_actions | Scenario classifier | DL-007 / cleanup | Cancels + stops |

\*When `HLM_TRADE_COORDINATOR_ENFORCEMENT` enabled.  
†`process_p1hfg_tick` lines 679–685, 884–891: `accounting_long=long_qty` from assess.  
‡`maybe_rehedge_qty_amend_after_short_flat` uses raw `accounting.long_qty`/`short_qty`, not PA `current_*`.

### Hypothetical scenarios (static; LONG-primary; REST = authoritative observe; hint = `current_*` / worker hint)

Assume enforcement **off** unless noted; SM always uses REST when present.

| Case | SM / hedge tick typical | Coordinator exit coord | Reachability | Downstream validation |
|------|-------------------------|-------------------------|--------------|------------------------|
| **A. REST 500, hint 250** | If REST ingested into PA: tick uses **500** (reconcile/assess). If only hint before REST: transient **250** possible on tick. | Exit coord may use **250** when `freshness=hint_only`. | **Reachable** during hint-only window before REST apply. | Partial TP checks `hedge_tp_leg_qty < tp_qty`; close-rest resize uses coord qty → **250 vs 500 mismatch risk** for amend sizing. **Structural risk** (M2.3/M2.4), not proven single-tick failure. |
| **B. REST 500, hint 0** | Tick **500** once REST norm ok. | Coord **500** if fresh; **0** if hint_only and current_short=0. | Reachable if WS drops hedge hint early. | Re-hedge amend skipped while `short_not_flat`; may skip or over-amend depending on path — **insufficient evidence** of live misfire. |
| **C. REST 0, hint 500** | Primary flat → hedge cancel / cleanup branches; hedge open blocked (`no_confirmed_long`). | Coord may show **500** short under hint_only. | Reachable in stale-hint edge. | `dependent_position_writes_blocked` can freeze P1HFG hedge/partial/close-rest writes; SM may disagree with coord allowed_actions — **confirmed structural divergence**. |
| **D. Accounting ≠ REST** | `accounting_for_order_functions` may prefer confirmed snapshot for economics; P1HFG still uses assess path first. | Economics actions blocked via `canonical_accounting_economics_blocked`. | **Reachable** after partial fills / lag. | Dynamic BE / initial TP blocked; hedge tick may still use reconciled physical qty — **by design split** between economics vs physical open. |

---

## Task 4 — Normal trading sequences (illustrative LONG 500 / hedge 250 / partial 125)

**Baseline (productive math):**

- Hedge target: `0.5 × 500 = 250` short.
- Partial TP: `0.5 × 250 = 125` (`first_hedge_partial_tp_qty`), not F2 `0.25×Q0` (numerically 125 here but tied to **cum hedge**, not Q0).
- Remaining short: **125**.
- Close rest size: **125** (`compute_close_rest_order_qty`).
- Re-hedge after partial TP (initial): `target 250 − projected_short(250−125)=125` → **125** open qty.

```mermaid
sequenceDiagram
    participant E as Entry
    participant H as Hedge Open
    participant PT as Partial TP
    participant CR as Close Rest
    participant RH as Re-Hedge
    E->>H: LONG 500 confirmed
    H->>H: SHORT 250 filled
    PT->>PT: Submit 125 partial TP on short
    par Same worker tick (possible)
        PT->>RH: process_automatic_rehedge_v1 after bind
        PT->>CR: process_automatic_close_rest_v1
    end
```

**Scenario A — Partial TP fills; Close Rest fills before Re-Hedge**

1. Partial TP fill → `partial_tp_fill_confirmed`; short **125**; long **500**.
2. Close rest fills → short **0**; `close_rest_fill_confirmed`; `CLOSE_REST_FILLED`.
3. Exit coordination: cancels obsolete partial TP sibling; `maybe_rehedge_qty_amend_after_short_flat` when `REHEDGE_ACTIVE` and close rest terminal — **`required_rehedge_qty`** toward **250** short (subject to pending orders).
4. **Exposure:** long **500**, short **0** until re-hedge/amend completes.
5. **Deviation note:** Re-hedge **opening** may have been staged at partial TP ack; amend path reconciles qty after CR fill (`process_rehedge_coordination_tick_v1` + exit coord).

**Scenario B — Partial TP fills; Re-Hedge fills before Close Rest**

1. After partial TP ack, automatic re-hedge may submit **~125** (initial formula).
2. Re-hedge fill → short back toward **250**; exit coord block (`rehedge_coordination`): if `REHEDGE_ACTIVE` + hedge at target + `CLOSE_REST_ACTIVE` → **`plan_close_rest_cancel_for_rehedge_fill`** + partial TP cancel reasons `rehedge_restored_full_hedge`.
3. **Close rest cancellation** (not merely amend) is the productive behavior when re-hedge restores full hedge.
4. **Exposure:** long **500**, short **~250**; close rest should be cancelled/superseded.

**Other documented behaviors**

- **Partial fills:** `HEDGE_PARTIALLY_FILLED`, `TP_PARTIALLY_FILLED`; cum qty updated from `hedge_leg_qty` each tick.
- **Repeated cycles:** S8 `HEDGE_CYCLE_ACTIVE`; multiple re-hedge + partial TP archive/reuse (`test_hlm_partial_tp_reuse_v1.py`).
- **Dynamic BE:** Initial TP retired when `exit_phase=dynamic` / `dynamic_exits_armed`; `initial_phase_active` false → initial TP sync blocked.
- **Completion:** BE exits → `process_full_trade_be_closure_tick` → both flat → S10 / order cleanup.

---

## Task 5 — Orchestration responsibilities (`process_p1hfg_tick`)

| Responsibility | Owner |
|----------------|--------|
| **Select hedge open / partial TP / close rest / coord** | Fixed **branch order** inside `hlm_hedge_execution_v1.process_p1hfg_tick` (not `primary_next_action` alone). |
| **Parameter calculation** | Lifecycle modules + `src/hlm/strategy/*` calculators; triggers from chart authority helpers. |
| **Action ordering** | Single function: hedge open → state sync → partial TP → (optional re-hedge) → close rest → fill-driven exit coord → rehedge coord → second exit coord reconcile pass. |
| **Same-tick multiples** | **Confirmed:** hedge submit + partial TP + close rest + rehedge + cancels/amends possible; `writes` accumulator. |
| **Depends on prior completion** | Partial TP requires cum hedge &gt; 0; close rest requires partial TP fill flag / eligibility; exit coord fill handlers require fill confirmations; rehedge amend after short flat often needs `CLOSE_REST_FILLED` or supersede flags. |
| **Legitimate safety** | `hedge_execution_writes_allowed`, `dependent_position_writes_blocked`, trigger-crossed deferral, notional minimums, coordinator deny (when enabled), opening hedge cancel on primary flat, orphan short reconciliation. |
| **Overlap with coordinator** | **Proven:** coordinator authorizes **individual** writes; P1HFG **selects** which branches run. Coordinator shadow attached via `_attach_p1hfg_trade_coordinator_shadow` without replacing branches. Initial/dynamic exits orchestrated in **worker bridge**, not P1HFG. |

---

## Task 6 — Component isolation (as-is)

| Component | Calc isolated | Prep isolated | Mock exec | Direct import other trading component | Shared session | Legacy bridge | Boundary retainable? |
|-----------|---------------|---------------|-----------|----------------------------------------|----------------|---------------|---------------------|
| Entry | Yes (`tests/hlm_v2`) | Partial (needs snapshot) | Yes (mock session) | Via qty_state → hedge `round_qty` | Yes | `hlm_hedge_targets_v1` | Yes — entry calculator clean |
| Initial TP | N/A (price config) | Yes (`exit_sync` prepare-only) | Partial | Exit decision stack | Yes | Heavy exit legacy | Partial — planner isolated, auth not |
| Hedge open | Yes | Yes (`net_initial_hedge_open_qty`) | Yes | lifecycle imports targets | Yes | `hlm_hedge_targets_v1` | Yes for F1; net needs snap |
| Partial TP | F2 yes; P1HFG formula in lifecycle | Yes (`_first_partial_tp_prep`) | Yes | P1HFG couples to rehedge | Yes | Two formulas (F2 vs 50% hedge) | **Calc split — productive uses lifecycle** |
| Re-hedge | Yes | Yes with order_map fixtures | Yes | Coordination imports amend | Yes | `hlm_live_rehedge_qty_v1` bridge | Yes modular core |
| Close rest | Yes | Yes with strategy dict | Yes | Eligibility + trigger modular | Yes | offset migration in calc | Yes |
| Dynamic BE | Yes | Yes (`plan_dynamic_be_exit_sync`) | Mock exit sync tests | Many exit modules | Yes | `hlm_combined_be_v1` | Yes for math; sync is composite |
| Normal exit | Partial | Scenario functions | Yes | Coordinator + snapshot | Yes | confirmed_snapshot shim | Partial |

---

## Task 7 — Final specification (A–J)

### A. Complete trading component inventory
Sections **Task 1** (8 components) — productive modules enumerated per component.

### B. Exact calculation contracts
**Task 2** table (F1, F2, P1HFG partial, re-hedge, close rest, BE, PnL/fees).

### C. Quantity authority matrix
**Task 3** table + scenarios A–D.

### D. Normal trading sequence diagrams
**Task 4** mermaid + scenarios A/B narrative.

### E. Existing component dependency map

```mermaid
flowchart TB
    subgraph orch [Worker orchestration]
        WB[hlm_live_real_worker_bridge_v1]
        P1[process_p1hfg_tick]
        WB --> P1
        WB --> ILTP[initial TP auth]
        WB --> DBE[dynamic BE sync]
        WB --> FTC[full trade closure]
    end
    subgraph calc [src/hlm/strategy]
        E[entry]
        H[hedge]
        PT[partial_tp]
        RH[rehedge]
        CR[close_rest]
        BE[break_even]
    end
    subgraph legacy [dashboard lifecycle]
        LC[hlm_hedge_lifecycle_v1]
        HT[hlm_hedge_targets_v1]
    end
    P1 --> LC
    P1 --> HT
    HT --> H
    LC --> H
    P1 --> RH
    P1 --> CR
    ILTP --> BE
    DBE --> BE
```

### F. Decision, calculation, execution ownership

| Layer | Owner modules |
|-------|----------------|
| **Decision** (when) | P1HFG branches; exit_phase / emergency locks; exit_order_coordination fill events; coordinator `evaluate_trade_coordinator` |
| **Calculation** (how much / price) | `src/hlm/strategy/*`; `first_hedge_partial_tp_qty` (exception); `hlm_exit_decisions_v1` for DL-* |
| **Execution** | Injected fns from REAL worker bridge → `HlmLiveRealExecutor`; confirm modules under `src/hlm/execution/` |

### G. Component isolation & verification coverage

- **Strong:** hedge, rehedge, close_rest, break_even, entry calculators — `tests/hlm_v2/test_*_calculator.py`.
- **Integration:** `test_hlm_p1hfg_*`, `test_hlm_automatic_close_rest_v1.py`, `test_hlm_dynamic_rehedge_v1.py`, BE/initial TP REAL tests.
- **Gaps:** End-to-end **hint_only vs REST** quantity divergence not covered by a single acceptance test (**insufficient evidence**).

### H. Interfaces that can remain unchanged (evidence-based)

- `src/hlm/strategy/**/calculator.py` + input models (already bridged by `hlm_hedge_targets_v1`, `hlm_combined_be_v1`, `hlm_live_rehedge_qty_v1`, `hlm_live_close_rest_offset_v1`).
- `process_p1hfg_tick` injected submit fn signatures (worker bridge contract).
- `plan_dynamic_be_exit_sync` / `plan_initial_long_tp_exit_sync` prepare-only APIs.
- Coordinator action constants + `coordinator_exposure_qtys` semantics (documented divergence, not corrected here).

### I. Confirmed discrepancies, structural risks, insufficient evidence

| ID | Type | Description |
|----|------|-------------|
| **I-1** | **Confirmed** | SM `_position_qtys` prefers `observed_rest_*`; coordinator exposure uses `current_*` under `hint_only` / `fresh`. |
| **I-2** | **Confirmed** | Partial TP **P1HFG** uses **50% × cum hedge**; F2/chart `hedge_close_25` uses **25% × Q0** (`hlm_live_qty_state_v1`). |
| **I-3** | **Confirmed** | P1HFG coordinator gates use **position assess** qtys; exit coordination uses **`coordinator_exposure_qtys`**. |
| **I-4** | **Structural risk** | Transient hint/REST mismatch (scenarios A/C) can yield different close-rest amend targets vs physical REST. |
| **I-5** | **Insufficient evidence** | Whether scenario B always cancels close rest before exchange fill in all partial-fill interleavings (code intends cancel; timing not formally verified). |
| **I-6** | **Confirmed** | `IntegratedTradingExecutionPipeline` / typed single-action evaluator **not** on productive hot path (M0–M2.4). |

### J. Unresolved architecture decisions (operator approval required)

1. **Single physical quantity authority** for coordinator gates, P1HFG assess, and SM derivation under `hint_only`.
2. **Canonical partial TP formula** for migration: retain P1HFG 50%-of-hedge vs standardize on F2 25%-of-Q0 for chart and execution.
3. Whether **exit coordination** quantity source should align with **hedge tick** assess for amend paths.
4. **Initial vs modular** orchestration boundary: keep worker-bridge ordering vs eventual coordinator-only selection (not specified here).
5. Enabling **`HLM_TRADE_COORDINATOR_ENFORCEMENT`** production-wide given SM/TM quantity divergence (policy, not technical proof).

---

**STOP — M2.5 ready for joint interface review.** No implementation plan included per assignment.
