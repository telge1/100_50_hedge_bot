# HLM_STATE_TRANSITION_MATRIX

**Phase:** P1 Design — verbindliche Spezifikationsvorlage  
**Legende:** WS = WebSocket, REST = Bybit REST, SM = Session persist, TP = Partial TP, CR = Close Rest, RH = Re-Hedge

Spalten pro Übergang: **Evidence**, **Allowed action**, **Forbidden**, **Failure**, **Retry**, **Dedupe**, **Trace**

---

## A. Hauptzustands-Matrix (Auszug)

| Current | Event | Required evidence | WS | REST | Preconditions | Allowed | Forbidden | Target | Failure → | Retry | Dedupe | Trace (fbbd9bfc) |
|---------|-------|-------------------|----|------|---------------|---------|-----------|--------|-----------|-------|--------|------------------|
| S0 | OPERATOR_PREPARE | Valid preview | — | — | No REAL session | Update preview/prepared overlays | START_REAL | S1 | — | — | revision | drag_release, api_* |
| S1 | OPERATOR_START_REAL | Consent gates | — | — | P6 armed if REAL writes | Create entry plan | Hedge submit | S2 | gate off → stay S1 | — | setup_id | operator_action, order_plan |
| S2 | WS_ENTRY_FAST+FULL | execId, buy, session link | ✓ | opt | Pending entry active | Promote long probe; wake worker | Hedge open | S2→S3 | missing link → quarantine | reconcile tick | execId | ws_entry_match, accounting_apply |
| S2 | REST_ENTRY_CONFIRM | order status / position | opt | ✓ | — | Set ORDER_CONFIRMED | Cancel hedge | S3 | UNKNOWN → S2 | entry terminal reconcile | orderId | reconcile_positions_outcome |
| S2 | OPERATOR_ENTRY_CANCEL | open order | — | ✓ | — | Entry cancel batch | Hedge | S1/S0 | reject → S2 UNKNOWN sub | cancel retry | link | cancel_path |
| S3 | WORKER_P1HFG_TICK | long_qty confirmed | opt | ✓ | hedge gate, scope | Plan hedge submit | TP/CR/RH | S4 | trigger crossed → substate | tick | intent registry | worker_tick, order_plan |
| S4 | WS_HEDGE_FILL | full execution + idx | ✓ | opt | — | Update hedge substate | Second open hedge | S5 | unexpected → quarantine | — | execId | ws_merge_status, accounting_apply |
| S5 | P1HFG_TP_PLAN | hedge qty, step | — | ✓ | TP gate | Submit partial TP | CR before TP policy | S6 | below min qty → stay S5 | — | — | order_plan, bybit_* |
| S6 | WS_TP_FILL | sell reduce | ✓ | opt | — | TP substate FILLED/PARTIAL | RH if policy blocks | S7 | — | — | execId | accounting_apply |
| S7 | CR_PLAN / RH_PLAN | preview lines, lifecycle | — | ✓ | close_rest/rehedge gates | **Ordering per policy table B** | Over-hedge writes | S8 | gate off | amend preflight | order ref | cancel_path, order_plan |
| S8 | WS_CR_OR_RH_FILL | execution | ✓ | opt | — | Lifecycle update | Conflicting amend | S8 | UNKNOWN amend | confirm timeout | execId | positions_normalize |
| S8→S9 | LONG_FLAT_SIGNAL | position authority | opt | ✓ | **Not** accounting-only | Open cancel batch (authorized path only) | New entry | S9 | READ_FAILED → no cancel | REST backoff | — | cancel_position_assessment |
| S9 | FLAT_RECONCILE_OK | exit proof or REST flat | ✓ | ✓ | — | Session terminal, release drawings | New hedge writes | S10 | STALE → S9 | flat reconcile | — | session_saved |
| S10 | OPERATOR_NEW_TRADE | explicit reset | — | — | S10 stable | New setup / generation++ | Auto REAL | S1 | — | — | live_setup_id | operator_action |

---

## B. Partial TP / Close Rest / Re-Hedge — Reihenfolge (Design, Strategie unverändert)

Aktuelle Ist-Logik verteilt auf `hlm_live_rehedge_coordination_v1.py`, `hlm_live_close_rest_execution_v1.py`, `hlm_hedge_execution_v1.py`. SM verbindet **gleiche** Entscheidungen, dokumentiert **Erlaubnis**:

| Situation | Erlaubte Reihenfolge (Draft) | Verboten ohne Freigabe |
|-----------|------------------------------|-------------------------|
| TP partial fill läuft | TP amend/fill fortsetzen | CR/RH **open** die Over-Hedge verschärfen |
| TP confirmed, CR pending | CR submit/amend | RH qty up vor CR-Policy |
| CR filled, RH active | RH amend/fill laut lifecycle | Zweites CR |
| RH vor CR (Ist-Coordination) | Nur wenn `rehedge_execution_enabled` + lifecycle erlaubt | Blind RH cancel bei accounting long=0 **ohne** position confirm (Finding 4 → Migration) |
| Re-Hedge vor vollständigem TP | Wenn Preview/Scope TP als „first slice done“ markiert (Ist: lifecycle flags) | TP-Order gleichzeitig AMEND_PENDING + RH SUBMITTING |
| Native amend während Fill | AMEND_PENDING; Fill-Event queued | Zweites amend |

**Evidence für Reihenfolge:** `hedge_lifecycle_p1hfg` Flags + Open-Orders-Snapshot (`hlm_hedge_worker_snapshot_v1`) + Position Authority.

---

## C. Order-Substate-Übergänge (generisch)

| From | Event | Evidence | Target | Failure |
|------|-------|----------|--------|---------|
| — | SUBMIT_REQUEST | valid prepare | SUBMITTING | REJECTED |
| SUBMITTING | REST_ACK | retCode=0, orderId | ACCEPTED/UNTRIGGERED | UNKNOWN |
| ACCEPTED | WS_FILL | execQty | PARTIALLY_FILLED/FILLED | — |
| * | AMEND_REQUEST | preflight ok | AMEND_PENDING | revert chart |
| AMEND_PENDING | REST_ACK / WS | confirmed fields | prior active | UNKNOWN |
| * | CANCEL_REQUEST | policy ok | CANCEL_PENDING | — |
| CANCEL_PENDING | REST/WS terminal | canceled | CANCELED | UNKNOWN |
| UNKNOWN | RECONCILE_TICK | terminal known | terminal substate | stay UNKNOWN, block writes |

**Duplicate protection:** `execId` in merge book + dedupe store; Submit dedupe via `order_link_id` generation (`entry_order_link_generation`).

**Retry policy (align Fixed Cycle):** Pending REST confirmations dictionary analog `runtime._schedule_pending_rest_fill_confirmation` — für HLM Entry/Hedge terminal status (Design Phase 2).

---

## D. Sonderfälle — Spezifikations-Checkliste

| Fall | Evidence | State handling | Cancel? | Trace |
|------|----------|----------------|---------|-------|
| Entry partial fill | WS cumQty, session accum | S2, entry PARTIALLY_FILLED | Entry cancel partial policy | ws_entry_match |
| Entry cancel after partial | REST order + position | S2→S1/S9 | entry cancel path | cancel_path |
| Hedge partial fill | hedge substate | S4→S5 partial | nicht opening cancel | accounting_apply |
| TP partial fill | TP substate | S6 | — | ws_merge_status |
| Manual long exit on exchange | REST flat + WS | S9 | hedge cancel if CONFIRMED_FLAT | positions_rest_chain |
| WS outage | no full within T | UNKNOWN substates | no new submits | ws_parser_rejected |
| REST outage | _get None | READ_FAILED | **no** cancel-on-flat | bybit_transport |
| Unknown submit status | reconcile open orders | UNKNOWN | block | bybit_method_return |
| Stale duplicate WS | duplicate execId | no re-apply | — | ws_merge_status duplicate |
| Server restart | load session + ledger replay | restore substates or S9 | — | session_saved |
| New trade after S10 | operator + new generation | S0→S1 | — | operator_action |

---

## E. Session Persistence (pro Übergang)

- **Wann:** Nach jedem terminalen Substate oder Hauptphasen-Wechsel.
- **Was:** Atomisch: `main_state`, `order_map` substates, `hedge_lifecycle_p1hfg` (abgeleitet), `entry_submit_status`, Position Authority Snapshot-Referenz.
- **Risiko:** `stale_overwrite_risk` (Trace FULL) — SM soll Monotonic-Generation (`trade_generation`) erzwingen.

---

## F. Nicht-Ziele dieser Matrix

- Keine exakte Zeile pro Codezeile — Implementierung mappt Handler auf Zeilen.
- Keine Strategieparameter-Änderung.
- Production `8b932585` bleibt bis Merge unverändert; Matrix gilt für **Zielarchitektur** und Trace-Rekonstruktion.