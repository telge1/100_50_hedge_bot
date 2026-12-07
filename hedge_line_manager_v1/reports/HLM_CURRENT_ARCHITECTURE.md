# HLM_CURRENT_ARCHITECTURE

**Phase:** READ-ONLY Architecture P1C Final Strategy Clarified (Design only — Implementation NOT approved)  
**Production reference:** `8b932585`  
**Trace reference:** `fbbd9bfc` (`feature/hlm-full-e2e-debug-trace`)  
**Out of scope:** Nicht deployte Cancel-/Exit-Evidence-Kandidaten (separate Branches)

---

## 1. Zweck

Ist-Zustand des Hedge Line Manager (HLM) im Research-Dashboard: Verantwortlichkeiten, Datenflüsse, Doppelungen und Risikopunkte. Grundlage für eine zentrale State Machine **ohne** Neuimplementierung des Bots.

---

## 2. Schichtenmodell (Ist)

| Schicht | Primäre Module | Aufgabe |
|--------|----------------|---------|
| **Chart / UI** | `research_charts.js`, `hlm_hedge_manager_v1.js`, `hlm_*_overlay_v1.js` | Zeichnen, Drag, Panel, Operator-Aktionen, optimistische Chart-Updates |
| **HTTP API** | `api.py` (research routes) | Preview, Live-Start, Drawing-Events, Prepare, Real-Line-Submit, Trace-Ingest |
| **Setup / Preview** | `hlm_live_preview_*`, `hlm_live_service_v1.py`, `hlm_position_simulation_v1.py` | Preview-Revision, Validierung, SIM/Prepared-Linien |
| **Order Preparation** | `hlm_live_order_prepare_v1.py`, `hlm_live_conditional_prepare_v1.py`, `hlm_live_*_prepare_v1.py` | Prepare-only Bodies, Amend-Pläne, Gates |
| **Order Execution (REAL)** | `hlm_live_real_execution_v1.py` (`HlmLiveRealExecutor`), `hlm_central_order_ops_bridge_v1.py` | Submit/Cancel/Amend/Reconcile über kanonischen OM |
| **Exchange Transport** | `fixed_cycle_hedge_bot/order_manager.py` (`BybitOrderManager`), `hlm_canonical_order_manager_v1.py` | `_get`/`_post`, CCXT-Wrapper, Instrument-Cache |
| **Fast / Full WS** | `hlm_fast_execution_v1.py`, `hlm_worker_ws_v1.py`, `hlm_autonomous_worker_v1.py` | Parse, Dedupe, Entry-Wake, Queue |
| **Entry matching (Fast path)** | `hlm_live_ws_entry_fill_v1.py` | Session-gebundenes Entry-Fill-Matching (inkl. Order-ID-Fallback) |
| **Accounting (Worker path)** | `hlm_execution_merge_v1.py`, `hlm_worker_engine_v1.py`, `hlm_setup_ledger_v1.py` | Fast+Full Merge, Ledger, Combined BE |
| **Position Management** | `hlm_reconcile_positions_normalize_v1.py`, `hlm_hedge_cancel_position_confirm_v1.py`, `hlm_live_flat_position_reconcile_v1.py` | REST-Reconcile, Normalize, Cancel-Gate, Flat-Lifecycle |
| **Lifecycle (Hedge cycle)** | `hlm_hedge_lifecycle_v1.py`, `hlm_hedge_execution_v1.py` (`process_p1hfg_tick`) | `hedge_lifecycle_p1hfg`, TP/Close-Rest/Re-Hedge-States |
| **Re-Hedge / Close Rest / Partial TP** | `hlm_live_rehedge_*`, `hlm_live_close_rest_*`, `hlm_live_partial_tp_*` | Eigene Gates, Amend, Coordination |
| **Session Persistence** | `hlm_live_real_store_v1.py`, `hlm_live_real_session_v1.py` | Disk-Session, Order-Map, Accounting-Snapshot-Felder |
| **Worker Bridge** | `hlm_live_real_worker_bridge_v1.py` | WS-Queue → Worker → P1HFG → Exit-Sync |
| **Debug Trace** | `hlm_execution_trace_v1.py`, `fbbd9bfc` Hooks | PASSIVE JSONL (kein Runtime-Einfluss) |
| **Audit (legacy parallel)** | `hlm_live_real_audit_v1.py`, `hlm_entry_drag_*_audit_v1.py` | Unabhängige Audit-JSONL |

---

## 3. Fixed Cycle Hedge Bot — übernehmbare Prinzipien

Analysiert: `fixed_cycle_hedge_bot/cycle_sequence.py`, `fixed_cycle_strategy.py`, `runtime.py` (Referenz-Tree `spread_recovery_hedge_short_dev`).

| Mechanismus | Fixed Cycle | HLM-Analog / Lücke |
|-------------|-------------|------------------|
| **Globaler Bot-Zustand** | `RuntimeState` + Strategy-State-Dict (persistiert) | Verteilt: Session-JSON, `hedge_lifecycle_p1hfg`, Worker-Ledger, Preview |
| **Cycle Sequence** | `active_cycle_index`, `cycle_step`, `last_completed_purpose` | Kein einheitlicher „next required“ für gesamten HLM-Trade |
| **next_required_purpose** | `derive_next_required_purpose` — nur ein erwarteter Fill-Typ | HLM: mehrere parallele Orders (Entry, Hedge, TP, Close Rest, Re-Hedge) |
| **Zulässige Übergänge** | `advance_cycle_sequence_after_fill` + `unexpected_fill` | HLM: teils implizit in Tick-Handlern |
| **Unexpected Fill** | `type: unexpected_fill` wenn Purpose/Step nicht passt | HLM: WS-Quarantine / `unknown_order_link` / Fast-Match vs Worker-Divergenz |
| **Partial Fills** | Strategy-State + Purpose-Tracking | HLM: `PARTIALLY_FILLED` in Lifecycle + Merge `partial_label` |
| **WS + REST Fill** | Runtime WS-Handler + `_schedule_pending_rest_fill_confirmation` | HLM: Fast+Full Merge; REST-Reconcile separat |
| **Pending REST Retry** | `_retry_pending_rest_fills`, Dict `pending_rest_fill_confirmations` | HLM: Entry/Terminal-Reconcile, kein zentraler Pending-Fill-Store |
| **Duplicate Protection** | execId/registry, `fixed_cycle_refill_duplicate_intent_blocked` | HLM: `seen_exec_ids`, Dedupe-Store, Merge-Book |
| **Recovery / Restart** | Strategy state file, bootstrap, reconcile thread | HLM: Session reload, Worker ledger replay, autonomous worker |
| **Exit-/Refill-Sperren** | Refill duplicate block, exit cancel timeouts | HLM: `hedge_execution_gate_v1`, Scope, Over-Hedge Blocker |

**Design-Entscheidung P1:** Cycle-Sequence-**Disziplin** (single expected transition + explicit unexpected) übernehmen, **nicht** die Fixed-Cycle-Strategiemathematik kopieren.

---

## 4. Identifizierte strukturelle Probleme (Ist)

### 4.1 Doppelte Verantwortlichkeiten

- **Positionswahrheit:** Accounting-Ledger, REST `reconcile_positions` + Normalize, Session-Felder, Worker-Position-WS, `promoted_long_qty` (Autonomous Worker).
- **Fill-Bestätigung:** Fast Entry Matcher vs Worker Merge/Apply (getrennte Codepfade, unterschiedliche `orderLinkId`-Anforderungen).
- **Lifecycle:** Direkte Mutation von `hedge_lifecycle_p1hfg` in `hlm_hedge_execution_v1.py`, `hlm_hedge_open_cancel_v1.py`, Rehedge-Coordination, Amend-Modulen.

### 4.2 Cancel-Pfade (mehrere, unterschiedliche Gates) — P1B Ziel

| Pfad | Modul | Positionsnachweis (Ist) | P1B Ziel |
|------|--------|-------------------------|----------|
| P1HF-H Hedge Open Cancel | `hlm_hedge_execution_v1.py` → `execute_open_hedge_cancel_batch` | `resolve_long_position_for_hedge_tick` | **Coordinator** + einheitliches Evidence (WS exit + REST valid) |
| Rehedge Coordination | `hlm_live_rehedge_coordination_v1.py` | **Nur** Accounting `long_qty` | **Gleiche** Policy wie P1HF-H — **kein** accounting-only Auto-Cancel |
| Entry Cancel | `hlm_live_entry_cancel_v1.py` | Entry-Lifecycle | Unverändert; kein IDLE ohne Flat bei Partial Entry |
| Open-Order-Pläne | `hlm_hedge_open_cancel_v1.py` | Plan + Executor | Coordinator autorisiert Batch |

### 4.2a ACK vs Fill (Ist-Risiko)

- `first_tp_done` / `tp_ack` in `hlm_hedge_execution_v1.py` können **Submit-ACK** vor **Fill** setzen — Close Rest in `hlm_live_close_rest_execution_v1.py` prüft zusätzlich Fill-Flags; Ziel-SM trennt strikt (Spec §4).

### 4.2b Partial TP WS-Semantik

- Short-Hedge Partial TP: Exchange-Fill **Buy, positionIdx=2** — Spec und Matrix korrigiert (vorher fälschlich „sell reduce“ in Matrix-Entwurf).

### 4.2c Re-Hedge-Strategie (P1C — Operator-bestätigt, Ist unverändert)

- Nach Partial-TP-Platzierung + Binding: **Re-Hedge sofort** (S6), Linie unterhalb TP; Close Rest erst nach vollem TP-Fill.
- Coordination: `hlm_live_rehedge_coordination_v1` — CR-first → RH qty amend; RH-first → CR cancel.
- Extreme Fill-Reihenfolgen: Reconcile only, keine neue Auto-Korrektur.

### 4.2d Flat-Evidence (P1C)

- **LONG_CONFIRMED_FLAT** ≠ **S10**; S10 nur **ALL_POSITIONS_CONFIRMED_FLAT** (Long=0 und Short=0 autoritativ).
- Long-Exit-WS: **Sell idx=1** — Buy idx=1 ist kein Exit-Nachweis.

### 4.2e Hedge Partial Fill

- Initial Hedge unvollständig → **S4** bleibt; **S5** erst bei voller Zielmenge.

### 4.3 REST → scheinbar Flat (Architecture Audit)

`order_manager._get` → `None`; `fetch_positions` → `[]`; `reconcile_positions` → `ok=True`; Normalize → `long_qty=0`. **Kein** dedizierter POSITION_READ_FAILED an dieser Kette (Normalize fail-closed nur bei Formfehlern, nicht bei leerem Erfolg).

### 4.4 Status-Widersprüche

- **Entry:** `entry_submit_status` (z. B. `ORDER_CONFIRMED`, `EXCHANGE_ACCEPTED`, `ENTRY_POSITION_FLAT_RECONCILED`, `UNKNOWN_RECONCILIATION_REQUIRED`).
- **Hedge:** `HEDGE_*`, `TP_*`, `CLOSE_REST_*`, `REHEDGE_*` in `hlm_hedge_lifecycle_v1.py` (feiner als S0–S10-Entwurf).
- **Position confirm:** `CONFIRMED_LONG_*`, `POSITION_STALE`, etc. (`hlm_hedge_cancel_position_confirm_v1.py`).

### 4.5 Legacy / Fallback

- `hlm_live_real_fallback_v1.py`, Mock-Session-Pfade, Prepared-vs-REAL-Overlay-Exclusivity.
- Direkte `order_map`-Updates in Session ohne zentralen Order-Substate.

### 4.6 Verschluckte Exceptions

Trace-Hooks und viele Tick-Pfade: `try/except: pass` um Logging — bewusst fail-open für Trading; erschwert Diagnose ohne FULL Trace (`fbbd9bfc`).

---

## 5. Automatische Exchange-Write-Pfade (Inventar, kurz)

Alle gated durch `hlm_live_p6_real_gate_v1.real_execution_armed()` und `hlm_exchange_write_guard_v1` / `hlm_hedge_execution_gate_v1`:

- Entry: `hlm_live_real_session_v1` / deferred submit → `HlmLiveRealExecutor.submit_prepared_order`
- Hedge: `process_p1hfg_tick` → conditional create/amend
- Partial TP / Close Rest / Re-Hedge: jeweilige `*_execution_v1.py` + Coordination-Ticks
- Amends: Drawing-Events → `execute_exit_drag`, native amend modules
- Cancels: `execute_open_hedge_cancel_batch`, entry cancel, close-rest cancel for rehedge

Vollständige Funktionsliste: siehe `HLM_ORDER_FUNCTION_MAPPING.md`.

---

## 6. Datenfluss (vereinfacht)

```mermaid
flowchart LR
  UI[Chart/UI] --> API[Backend API]
  API --> Prep[Order Prepare]
  Prep --> Exec[HlmLiveRealExecutor]
  Exec --> OM[BybitOrderManager]
  WS[Bybit WS] --> Q[Message Queue]
  Q --> FastM[Entry Fill Matcher]
  Q --> WEng[Worker Engine]
  FastM --> AW[Autonomous Worker Tick]
  WEng --> AW
  AW --> P1HFG[process_p1hfg_tick]
  P1HFG --> Exec
  Exec --> Store[(real_exec.json)]
  REST[REST Reconcile] --> Norm[Normalize Positions]
  Norm --> CancelGate[Position Confirm]
```

---

## 7. Bezug Debug Trace

`fbbd9bfc` dokumentiert die kritischen Ist-Pfade für Root-Cause-Analyse; die State Machine Specification soll dieselben Evidence-Slots in Übergängen referenzieren (`HLM_STATE_TRANSITION_MATRIX.md`).

---

## 8. Nächster Schritt (Design, kein Code)

P1C Spec-Suite — Status `HLM_STATE_MACHINE_SPECIFICATION_P1C_FINAL_STRATEGY_CLARIFIED` in `HLM_STATE_MACHINE_ARCHITECTURE_SPECIFICATION_READY.md`. Implementierung nur nach expliziter Freigabe und über `HLM_INCREMENTAL_MIGRATION_PLAN.md` (260+ Tests, Trace `fbbd9bfc`).