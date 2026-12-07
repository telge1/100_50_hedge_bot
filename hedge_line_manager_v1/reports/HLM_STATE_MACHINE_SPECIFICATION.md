# HLM_STATE_MACHINE_SPECIFICATION

**Status:** Diskussions- und Designentwurf (P1) — **keine Implementierungsvorgabe**  
**Referenzen:** Production `8b932585`, Trace `fbbd9bfc`

---

## 1. Ziele der State Machine

1. **Ein** verbindlicher Trading-Fahrplan pro `symbol` + `live_setup_id` (Trade-Generation).
2. **Koordination** bestehender Funktionen (Prepare, Executor, Worker, Lifecycle) — keine neue Order Engine.
3. **Explizite Evidence** vor Exchange-Writes und vor Cancel-on-flat.
4. **Parallele Orders** über unabhängige Order-Substates, nicht über versteckte Side-Effects.
5. **Kompatibel** mit Fixed-Cycle-Prinzipien: `next_required_event`, unexpected handling, duplicate protection.

---

## 2. Hauptzustände (S0–S10, vereinfacht)

| ID | Name | Bedeutung (Diskussion) | Ist-Nähe |
|----|------|------------------------|----------|
| **S0** | IDLE | Kein aktiver REAL-Trade, Setup leer oder abgeschlossen | Kein `real_session_active` |
| **S1** | PREPARED | Preview/Prepared-Linien, noch kein Exchange-Entry | PREPARED overlays, `PREP_ENTRY_ONLY` |
| **S2** | ENTRY_PENDING | Entry submitted/accepted, Long noch nicht bestätigt | `EXCHANGE_ACCEPTED`, pending entry session |
| **S3** | LONG_CONFIRMED | Long-Position evidenzbasiert offen | `ORDER_CONFIRMED` + Position confirm ACTIVE |
| **S4** | HEDGE_PENDING | Initial-Hedge-Order live, Short noch nicht Ziel | `HEDGE_PENDING_TRIGGER` / SUBMITTING |
| **S5** | HEDGE_CONFIRMED | Initial-Hedge-Ziel erfüllt (ggf. partial als Substate) | `HEDGE_FILLED` / PARTIALLY |
| **S6** | PARTIAL_TP_PENDING | Erste Partial-TP-Order aktiv | `TP_ACTIVE` / SUBMITTING |
| **S7** | PARTIAL_TP_CONFIRMED | Erster TP-Anteil gefüllt | `TP_FILLED` / PARTIALLY |
| **S8** | HEDGE_CYCLE_ACTIVE | Close Rest / Re-Hedge / dynamische Exits innerhalb Scope | `CLOSE_REST_*`, `REHEDGE_*` |
| **S9** | EXIT_RECONCILIATION | Flat/Terminal/externer Exit wird verifiziert | Flat reconcile, `ENTRY_POSITION_FLAT_RECONCILED` |
| **S10** | COMPLETED | Trade terminal, Session geschlossen oder read-only | Terminal outcomes |

**Hinweis:** S4–S8 können zeitlich **überlappen** (parallele Orders). Der Hauptzustand beschreibt die **dominante Phase**; Detail über Order-Substates.

---

## 3. Order-Substates (parallel, pro `order_map` Ref)

Jeder Eintrag in `order_map` (z. B. `live_entry`, hedge open, partial tp, close rest, rehedge) führt einen eigenen Substate:

| Substate | Semantik |
|----------|----------|
| **SUBMITTING** | Request gesendet, keine stabile Exchange-Antwort |
| **ACCEPTED** | Exchange hat Order registriert (New/Untriggered) |
| **UNTRIGGERED** | Conditional/Stop nicht getriggert |
| **PARTIALLY_FILLED** | Teilausführung |
| **FILLED** | Terminal fill |
| **AMEND_PENDING** | Amend unterwegs, Preis/Qty/Trigger unbestätigt |
| **CANCEL_PENDING** | Cancel angefordert |
| **CANCELED** | Terminal canceled |
| **REJECTED** | Terminal rejected |
| **UNKNOWN** | Reconcile/Timeout — keine weiteren Writes bis Klärung |

**Mapping Ist:** Lifecycle-Konstanten in `hlm_hedge_lifecycle_v1.py` sind feiner granular; Migration mappt diese auf Substates + Hauptphase.

---

## 4. Events (eingehend)

| Klasse | Beispiele |
|--------|-----------|
| **Operator** | PREPARE, START_REAL, Drag-Release, Manual Reset |
| **Exchange REST** | Submit response, Amend response, Position list, Open orders |
| **WS Fast** | Execution.fast (Qty/Price-Hint) |
| **WS Full** | Execution.linear (Fee, positionIdx) |
| **WS Order** | Order status lifecycle |
| **WS Position** | Position snapshot |
| **Timer** | Reconcile tick, pending REST retry, worker periodic |
| **System** | Restart, session reload, stale revision |

---

## 5. Zentraler Positionszustand (normativ, Design)

**Autoritative Komponente (Ziel):** Ein **Position Authority Service** (logisch — zunächst Orchestrierung um bestehende Funktionen):

1. `hlm_live_real_execution_v1.reconcile_positions` (REST-Rohdaten)
2. `hlm_reconcile_positions_normalize_v1.normalize_reconcile_positions_bundle` (strukturierte Qty)
3. `hlm_hedge_cancel_position_confirm_v1.resolve_long_position_for_hedge_tick` (Policy + Session-Proof)

**Klassifikation:**

| Zustand | Definition |
|---------|------------|
| **CONFIRMED_ACTIVE** | REST-Normalize oder WS-Position + konsistente Session; `long_qty > 0` |
| **CONFIRMED_FLAT** | REST-Normalize `long_qty == 0` **und** kein Session-Fill-Proof-Widerspruch **oder** autoritativer Exit-Fill |
| **UNKNOWN** | Pending hedge + zero long, oder Reconcile `ok=False` mit pending context |
| **STALE** | Session behauptet Fill, REST/Accounting zeigen 0 ohne Exit-Evidence |
| **READ_FAILED** | REST `_get` fehlgeschlagen / Exception — **nicht** als Flat interpretieren |
| **CONFLICTING** | Accounting vs REST vs Session widersprechen sich oberhalb Toleranz |

**Norm (Design):**

- `accounting.long_qty == 0` → **Hinweis**, kein alleiniger Flat-Nachweis.
- `fetch_positions` → `[]` nach REST-Fehler → **READ_FAILED** oder **UNKNOWN**, nicht CONFIRMED_FLAT.

---

## 6. Verbindliche Regeln (Draft)

1. **Kein Exchange-Write** ohne `(Hauptstate, Substate)`-Freigabe und Gate-Flags (`real_execution_armed`, hedge gate, scope).
2. **Cancel opening hedge** nur wenn Position Authority `CONFIRMED_FLAT` oder expliziter Policy-Pfad (P1HF-H) — Rehedge-Pfad an dieselbe Policy koppeln (Migration).
3. **Unexpected WS Fill:** Quarantine + kein State-Advance ohne Operator/Reconcile (Fixed-Cycle-Analog).
4. **AMEND während Fill:** AMEND_PENDING blockiert konkurrierende Amends auf dieselbe Order-Ref.
5. **Session persist:** nur durch State-Machine-Persister; Felder `hedge_lifecycle_p1hfg` / `entry_submit_status` aus einem Snapshot abgeleitet.

---

## 7. Koordination bestehender Module (Rolle)

| Modul | Rolle unter State Machine |
|-------|---------------------------|
| `HlmLiveRealExecutor` | **Effector** — führt autorisierte REST-Writes aus |
| `hlm_live_order_prepare_v1` | **Planner** — erzeugt Prepare-Bodies, keine Writes |
| `process_p1hfg_tick` | **Phase driver** S4–S8 (wird zu „dispatch authorized intents“) |
| `hlm_autonomous_worker_v1` | **Scheduler** — weckt Ticks, liefert Probes (keine eigene Positionswahrheit) |
| `hlm_worker_engine_v1` | **Accounting effector** — Ledger nur nach Merge-Regeln |
| `hlm_live_ws_entry_fill_v1` | **Entry evidence** — WS → wake / promote |
| `hlm_hedge_cancel_position_confirm_v1` | **Position policy** — Cancel-Freigabe |

---

## 8. Debug Trace Bindung

Jeder autorisierte Übergang emittiert (bereits teilweise in `fbbd9bfc`):

- `positions_rest_chain`, `cancel_position_assessment`, `ws_entry_match`, `accounting_apply`, `cancel_path`

State Machine fügt logische Felder hinzu: `main_state`, `order_substate`, `transition_id`, `evidence_bundle_hash` (Design; Implementierung später).

---

## 9. Abgrenzung

- Keine Änderung der **Trading-Strategie** (50% Hedge, Partial TP, Close Rest, Re-Hedge Mathematik).
- Keine neuen Runtime-Module in P1.
- Cancel-Evidence-Kandidaten **nicht** als Production-Wahrheit übernehmen, bis merge-freigegeben.