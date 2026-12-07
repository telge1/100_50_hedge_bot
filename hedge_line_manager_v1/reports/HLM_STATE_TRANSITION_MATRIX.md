# HLM_STATE_TRANSITION_MATRIX

**Phase:** P1B Review Corrected — verbindliche Spezifikationsvorlage (**Implementation NOT approved**)  
**Legende:** WS = WebSocket, REST = Bybit REST, SM = Session persist, TP = Partial TP (`hedge_close_25`), CR = Close Rest, RH = Re-Hedge  
**Order-Semantik:** `HLM_STATE_MACHINE_SPECIFICATION.md` §3

**Vollzeilen-Template (jede implementierte Übergangszeile muss füllen):**

| Current State | Event | Order Substate | Required Evidence | Preconditions | Exact Order Semantics | Allowed Action | Forbidden Actions | Pending State | Exchange Confirmation | Success State | Failure State | Retry / Recovery | Duplicate Protection | Persistence | Debug Trace |

---

## A. Hauptzustands-Matrix (Auszug, P1B-korrigiert)

| Current | Event | Order Substate | Required evidence | Preconditions | Order semantics | Allowed | Forbidden | Pending | Confirm | Target | Failure → | Retry | Dedupe | Trace |
|---------|-------|----------------|-------------------|---------------|-----------------|---------|-----------|---------|---------|--------|-----------|-------|--------|-------|
| S0 | OPERATOR_PREPARE | — | Valid preview | No REAL session | — | Update preview/prepared overlays | START_REAL writes | — | — | S1 | — | — | revision | drag_release, api_* |
| S1 | OPERATOR_START_REAL | entry: PLANNED | Consent gates | P6 armed if REAL | MAIN_LONG_OPEN | Create entry plan + submit | Hedge submit | submit pending | REST ACK | S2 | gate off → S1 | — | setup_id, action_id | operator_action, order_plan |
| S2 | WS_ENTRY_FAST+FULL | entry: PARTIAL/FILLED | execId, **Buy idx=1**, session link | — | MAIN_LONG_OPEN fill | Promote long probe; process fill | Hedge open | — | WS full/partial | S2/S3 | missing link → quarantine fill | reconcile tick | execId | ws_entry_match, accounting_apply |
| S2 | ENTRY_PARTIAL_FILL | entry: PARTIALLY_FILLED | cum ≥ prior, < target | — | MAIN_LONG_OPEN | Update cum; remain S2 or S3 if policy | S0/S1 ohne Flat | — | WS | S2/S3 | — | — | execId | accounting_apply |
| S2 | ENTRY_REST_CANCELED | entry: CANCELED | REST order terminal | long_qty may >0 | — | **Remain long**; S3 if long active | IDLE without flat proof | cancel pending | REST | S3 | UNKNOWN cancel | cancel retry | link | cancel_path |
| S2 | REST_ENTRY_CONFIRM | entry: ACCEPTED→FILLED | order status / position | — | — | Set ORDER_CONFIRMED | Cancel hedge | reconcile pending | REST | S3 | UNKNOWN → S2 | entry terminal reconcile | orderId | reconcile_positions_outcome |
| S2 | OPERATOR_ENTRY_CANCEL | entry: CANCEL_PENDING | open order | — | MAIN_LONG_OPEN cancel | Entry cancel batch | Hedge | cancel pending | REST/WS CANCELED | S1/S9* | reject → UNKNOWN | cancel retry | link | cancel_path |
| S3 | WORKER_P1HFG_TICK | hedge: — | **Position Authority** long confirmed | hedge gate, scope | HEDGE_OPEN_50 prepare | Plan hedge submit | TP/CR/RH | submit pending | REST ACK | S4 | trigger crossed → substate | tick | intent registry | worker_tick, order_plan |
| S4 | WS_HEDGE_FILL | hedge: PARTIAL/FILLED | **Sell idx=2**, execId | — | HEDGE_OPEN_50 | Update hedge substate | Second open hedge | — | WS fill | S5 | unexpected → quarantine | — | execId | ws_merge_status, accounting_apply |
| S5 | P1HFG_TP_PLAN | tp: SUBMITTING | hedge filled qty, step | TP gate | HEDGE_CLOSE_25 trading-stop | Submit partial TP | CR/RH **open** before TP complete policy | submit pending | REST ACK only → **S6** | S6 | below min qty → S5 | — | action_id | order_plan, bybit_* |
| S6 | WS_TP_FILL_PARTIAL | tp: PARTIALLY_FILLED | **Buy idx=2**, cum < target | — | HEDGE_CLOSE_25 close | TP substate PARTIAL; **stay S6** | S7, CR auto | — | WS partial | S6 | — | — | execId | accounting_apply |
| S6 | WS_TP_FILL_FULL | tp: FILLED | **Buy idx=2**, cum ≥ partial_tp_target | partial_tp complete evidence | HEDGE_CLOSE_25 | Mark partial_tp_complete | CR ohne confirmed partial | — | WS full (+ opt REST) | **S7** | qty mismatch → S6 UNKNOWN | REST corroborate | execId | accounting_apply |
| S6 | WS_TP_ACK_ONLY | tp: ACTIVE | tp_ack / first_tp_done (Ist) | — | — | **Kein S7** (P1B) | Treat ack as fill | — | REST ACK | S6 | — | — | — | order_plan |
| S7 | CR_PLAN | cr: PLANNED | S7 evidence, short qty | close_rest gate | HEDGE_CLOSE_REST | CR submit/amend | RH qty up policy | submit pending | REST ACK | S8 | gate off | preflight | order ref | order_plan |
| S7 | RH_PREPLACE | rh: UNTRIGGERED | rehedge gate, lifecycle | **Over-hedge risk** | RE_HEDGE_50 | RH place (preplacement) | Auto exposure fix | submit pending | REST ACK | S8 | gate off | — | link | order_plan |
| S8 | WS_CR_FILL | cr: PARTIAL/FILLED | Buy idx=2 reduce | — | HEDGE_CLOSE_REST | Lifecycle CR update | — | — | WS | S8 | — | — | execId | accounting_apply |
| S8 | WS_RH_FILL | rh: PARTIAL/FILLED | Sell idx=2 open | — | RE_HEDGE_50 | Lifecycle RH update | Second RH | — | WS | S8 | — | — | execId | accounting_apply |
| S8 | FILL_DURING_CANCEL | *: CANCEL_PENDING | exec while cancel open | — | per action table | Process fill first; reconcile cancel outcome | Ignore fill | cancel pending | WS+REST | S8 | UNKNOWN | reconcile tick | execId | cancel_path |
| S8→S9 | LONG_FLAT_SIGNAL | — | **WS exit Buy/Sell idx=1** + REST valid | **Not** accounting-only; **not** READ_FAILED | MAIN_LONG_CLOSE | Cancel batch **one policy** | New entry; P1HF-only cancel | cancel pending | REST flat corroborate | S9 | READ_FAILED → **no cancel** | REST backoff | — | cancel_position_assessment, positions_rest_chain |
| S9 | FLAT_RECONCILE_OK | all relevant terminal | **CONFIRMED_FLAT** + orders clean | no unknown pending_intent | — | Session terminal | New hedge writes | — | REST+WS | S10 | STALE → S9 | flat reconcile | — | session_saved |
| S10 | OPERATOR_NEW_TRADE | — | explicit reset | S10 stable | — | generation++ | Auto REAL | — | — | S1 | — | live_setup_id | operator_action |

\* S1 nur wenn Flat-Nachweis; sonst S3/S9 mit long>0.

---

## B. Partial TP / Close Rest / Re-Hedge — Event-Reihenfolge-Matrix (vollständig)

**Normregel:** S7 nur bei **vollständiger** Partial-TP-Zielmenge (§4 Spec). Close Rest nur mit `_confirmed_partial_tp_fill`-Äquivalent in Zielarchitektur.

| # | Event order (examples) | TP substate | CR substate | RH substate | Allowed coordinator actions | Forbidden | Hauptzustand | Offene Strategie? |
|---|------------------------|-------------|-------------|-------------|------------------------------|-----------|--------------|-------------------|
| 1 | Partial TP fill **before** any RH fill | PARTIAL→FILLED | — | — | Complete TP tracking; then CR/RH per gates | CR on partial TP only | S6→S7 | No |
| 2 | RH fill **before** partial TP complete | PARTIAL | — | FILLED/PARTIAL | Process RH fill in ledger; **no auto de-hedge** | RH cancel via accounting long≤0 alone | S6/S8 | **Over-hedge** — operator |
| 3 | RH **preplaced**, TP still partial | PARTIAL | — | UNTRIGGERED | Document exposure; block second RH | Auto qty correction | S6/S8 | Preplacement timing |
| 4 | Close Rest **before** RH fill | FILLED | SUBMITTING→FILLED | UNTRIGGERED/PARTIAL | CR lifecycle; RH per coordination module | New hedge open | S8 | Ist policy in rehedge_coordination |
| 5 | RH **before** Close Rest | FILLED | — | FILLED then CR | Coordination tick ordering (Ist) | Contradicting simultaneous submits without dedupe | S8 | Yes — document Ist flags |
| 6 | CR and RH **near-simultaneous** | FILLED | FILLED | FILLED | Process fills in WS order; reconcile short qty once | Double-submit same action_id | S8 | No |
| 7 | Partial fills on **each** order | PARTIAL | PARTIAL | PARTIAL | Update cum per order; main state from §G | Promote to S7 on any slice | Derive | No |
| 8 | Long exit during S6/S7/S8 | — | * | * | S9; cancel **authorized** hedge orders | P1HF-H-only vs rehedge-only paths | S9 | No — **one** cancel evidence |
| 9 | Order trigger during **CANCEL_PENDING** | * | CANCEL_PENDING | * | Fill first; then terminal cancel or partial cancel outcome | Drop fill | S8/S9 | No |
| 10 | Unknown submit/amend/cancel | UNKNOWN | UNKNOWN | UNKNOWN | Block writes; reconcile open orders | Blind retry submit | S* + UNKNOWN | Recovery §5.3 Spec |

**Overhedging-Risiko (RH preplaced):** Zusätzliche Short-Exposure wenn RH triggert während Short noch > Ziel nach Partial TP. **Keine** automatische Exposure-Korrektur ohne Operator-Freigabe.

**Offene Strategieentscheidungen (nicht erfunden — separat tracken):**

- Hedge-Zeitpunkt bei Partial Entry (Long 400 von 500).
- Exakte RH-Preplacement-Freigabe vs Partial-TP-ACK (Ist lifecycle flags vs Fill-Evidence).
- `rehedge_execution_enabled` Interaktion mit CR-first in allen Symbol-Configs.

---

## C. Order-Substate-Übergänge (ACK ≠ Fill)

| From | Event | Evidence | Target | Failure | Pending op |
|------|-------|----------|--------|---------|------------|
| — | SUBMIT_REQUEST | valid prepare + **action_id** persisted | SUBMITTING | REJECTED | submit |
| SUBMITTING | REST_ACK | retCode=0, orderId | ACCEPTED/UNTRIGGERED | UNKNOWN | clear submit |
| ACCEPTED | WS_FILL | execQty, side, idx | PARTIALLY_FILLED / FILLED | — | — |
| * | AMEND_REQUEST | preflight ok | AMEND_PENDING | revert chart | amend |
| AMEND_PENDING | WS_FILL | exec during amend | update cum; stay amend until ACK | UNKNOWN | amend |
| AMEND_PENDING | REST_ACK / WS | confirmed fields | prior active | UNKNOWN | clear amend |
| * | CANCEL_REQUEST | policy ok | CANCEL_PENDING | — | cancel |
| CANCEL_PENDING | WS_FILL | fill during cancel | **process fill** | UNKNOWN | cancel |
| CANCEL_PENDING | REST/WS terminal | canceled | CANCELED | UNKNOWN | clear cancel |
| FILLED/CANCELED/REJECTED | late REST_ACK | — | **no change** (terminal) | — | — |
| UNKNOWN | RECONCILE_TICK | terminal known | terminal substate | stay UNKNOWN, block writes | — |

**Duplicate protection:** `execId` merge book + `order_link_id` + `action_id` + `trade_generation`.

**Retry:** Pending REST confirmation (Fixed Cycle pattern); never retry submit without reconcile when UNKNOWN.

---

## D. Sonderfälle — Spezifikations-Checkliste (P1B)

| Fall | Evidence | State handling | Cancel? | Trace |
|------|----------|----------------|---------|-------|
| Entry partial fill 400/500 | WS cumQty Buy idx=1 | S2/S3; entry PARTIALLY_FILLED | Entry rest cancel only | ws_entry_match |
| Entry cancel rest 100 | REST CANCELED; REST long=400 | **S3** (not S0) | — | cancel_path |
| Hedge partial fill | Sell idx=2 | S4→S5 partial | nicht opening cancel ohne policy | accounting_apply |
| TP partial fill | **Buy idx=2** | **S6 only** | S7, CR | ws_merge_status |
| TP full fill | cum ≥ target | S7 | CR without confirm | accounting_apply |
| TP REST ACK only | orderId | S6; lifecycle ack separate | `first_tp_done` als Fill (Ziel) | order_plan |
| Manual long exit | REST flat + WS | S9 | hedge cancel if CONFIRMED_FLAT | positions_rest_chain |
| WS outage | no full within T | UNKNOWN substates | no new submits | ws_parser_rejected |
| REST outage | _get None | READ_FAILED | **no** cancel-on-flat | bybit_transport |
| accounting.long==0 alone | accounting | **not flat** | no auto cancel | positions_normalize |
| Unknown submit | reconcile | UNKNOWN | block writes | bybit_method_return |
| Stale duplicate WS | duplicate execId | no re-apply | — | ws_merge_status duplicate |
| Server restart | session + state_revision | reconcile unknown intents | no blind resubmit | session_saved |
| S10 COMPLETED | flat + clean orders | S10 | — | session_saved |

---

## E. Session Persistence und Action Identity

| When | Persist (atomic) |
|------|------------------|
| Before exchange write | `pending_intent`: action_id, semantics_hash, idempotency_key, state_revision |
| After ACK | order_map substate ACCEPTED; **not** equivalent to fill |
| After fill | cum qty, lifecycle flags **fill-based** |
| After main transition | `main_state`, `state_revision++`, generation if S10→new |

**Restart:** Reconcile exchange truth first; drop or resume `pending_intent` with trace — no blind duplicate submit.

**Single writer:** one mutation queue per `live_setup_id` (Migration Phase 3).

---

## F. Write-Pfad-Zuordnung (kein Legacy-Bypass)

| Write path | Authorized by (Ziel) | Notes |
|------------|---------------------|-------|
| `submit_prepared_order` (entry/hedge) | Coordinator + state | MAIN_LONG_OPEN, HEDGE_OPEN_50, RE_HEDGE_50, HEDGE_CLOSE_REST |
| `submit_trading_stop_prep` | Coordinator | HEDGE_CLOSE_25, MAIN_LONG_CLOSE |
| `execute_open_hedge_cancel_batch` | Coordinator + **same** flat evidence as S9 | replaces isolated P1HF-H-only rule |
| `process_rehedge_coordination_tick_v1` cancels | Coordinator + Position Authority | **not** accounting-only |
| Operator manual UI | Operator + Coordinator | trace operator_action |

---

## G. Deterministische Hauptzustands-Ableitung (kein „dominant phase“)

Priority (first match wins) when deriving display `main_state`:

1. S9 if long flat **signal** or exit reconcile active and not S10  
2. S10 if CONFIRMED_FLAT + no blocking unknowns  
3. S8 if CR or RH substate ∈ {SUBMITTING, ACTIVE, PARTIAL, AMEND_PENDING, CANCEL_PENDING}  
4. S7 if partial_tp_complete  
5. S6 if TP mechanism active and partial_tp incomplete  
6. S5 if hedge filled ≥ target and not in S6–S8  
7. S4 if hedge open order not terminal  
8. S3 if Position Authority CONFIRMED_ACTIVE long  
9. S2 if entry order not terminal or entry pending  
10. S1/S0 otherwise  

**Write authorization** uses **action-specific** substate + pending op + evidence — not this priority alone.

---

## H. Exit-Reconciliation Erreichbarkeit

From **S3–S8**: `LONG_FLAT_SIGNAL` or operator exit → **S9** always reachable.  
From **S9**: success → **S10** only with CONFIRMED_FLAT + cleaned orders + no unresolved `pending_intent`.

---

## I. Nicht-Ziele

- Keine Payload-Änderungen in P1B.
- Production `8b932585` unverändert bis Implementierungsfreigabe.
- Trace candidate `fbbd9bfc` preserved for E2E replay.