# HLM_STATE_MACHINE_SPECIFICATION

**Status:** P1B Review Corrected (Design only — **Implementation NOT approved**)  
**Referenzen:** Production `8b932585`, Trace `fbbd9bfc`, Architecture checkpoint `fbfeeb8e`

---

## 1. Ziele der State Machine

1. **Ein** verbindlicher Trading-Fahrplan pro `symbol` + `live_setup_id` + `trade_generation` + `state_revision`.
2. **Koordination** bestehender Funktionen — keine neue Order Engine, **keine Payload-Änderungen** in P1B.
3. **Coordinator** autorisiert Exchange-**Writes**; **Accounting** verarbeitet bestätigte Exchange-Fills unabhängig davon.
4. **Position Authority** liefert **Fakten + Evidence**; Coordinator entscheidet Cancel/Flat/Writes (kein Legacy-Sonderpfad P1HF-H).
5. Fixed-Cycle-Disziplin: unexpected fill, duplicate protection, pending REST reconcile.

---

## 2. Hauptzustände (S0–S10)

Übergeordneter Fahrplan; **Write-Autorisierung** erfolgt über **konkrete Order-Substates + Pending Operations**, nicht über eine unbestimmte „dominante Phase“.

| ID | Name | Eintrittsregel (Design) |
|----|------|------------------------|
| **S0** | IDLE | Kein aktiver REAL-Trade; alle relevanten Orders terminal oder abwesend |
| **S1** | PREPARED | Preview/Prepared; kein offenes REAL-Entry |
| **S2** | ENTRY_PENDING | Entry-Order Substate ∉ {FILLED, CANCELED, REJECTED}; Long noch nicht **CONFIRMED_ACTIVE** |
| **S3** | LONG_CONFIRMED | Position Authority **CONFIRMED_ACTIVE** (Long); Entry-Rest kann noch offen sein (Partial Entry) |
| **S4** | HEDGE_PENDING | Initial-Hedge-Order Substate aktiv (SUBMITTING…UNTRIGGERED/PARTIAL) |
| **S5** | HEDGE_CONFIRMED | Hedge-Zielqty **vollständig** per Fill-Evidence (Substate FILLED oder cum ≥ target) |
| **S6** | PARTIAL_TP_PENDING | Partial-TP-Mechanismus aktiv (trading-stop / gebundene Order); Ziel-TP-Qty noch nicht vollständig gefüllt |
| **S7** | PARTIAL_TP_COMPLETE | **Vorgesehene** Partial-TP-Menge vollständig bestätigt (siehe §4) — nicht „irgendein Teilfill“ |
| **S8** | HEDGE_CYCLE_ACTIVE | Close Rest und/oder Re-Hedge Substates aktiv (parallel erlaubt) |
| **S9** | EXIT_RECONCILIATION | Long-Exit-Signal; Flat noch nicht **CONFIRMED_FLAT** oder Orders unklear |
| **S10** | COMPLETED | **CONFIRMED_FLAT** + bereinigte Orders + keine unbekannten Pending Actions |

**Deterministische Ableitung:** `hlm_main_state` = f(Order-Substates, Position Authority, Pending Operations) — feste Prioritätsregel in `HLM_STATE_TRANSITION_MATRIX.md` §G.

---

## 3. Verbindliche Order-Semantik (Side / Idx / Payload-Ist)

Kanonische **Trading-Richtung** (Short-Hedge-Modell). WS-Fill-Validierung und Matrix müssen dieselbe Semantik verwenden.

| Action (`hlm_setup_actions_v1`) | Side | positionIdx | Leg-Richtung | Endpoint (Ist-Prepare) | reduceOnly | closeOnTrigger | triggerBy | TIF / orderType |
|-----------------------------------|------|-------------|--------------|-------------------------|------------|----------------|-----------|----------------|
| **MAIN_LONG_OPEN** | Buy | 1 | Long **öffnen** | `POST /v5/order/create` | false | false | — | Limit **GTC** oder Market |
| **MAIN_LONG_CLOSE** | Sell | 1 | Long **schließen** | `POST /v5/position/trading-stop` oder Exit-Adapter | true | kontextabh. | LastPrice | Market (Full/Partial TP SL) |
| **HEDGE_OPEN_50** | Sell | 2 | Short **öffnen** | `POST /v5/order/create` | false | false | LastPrice | Conditional **Market**, **IOC** |
| **HEDGE_CLOSE_25** | Buy (Fill) | 2 | Short **schließen** (Partial) | `POST /v5/position/trading-stop` Partial TP | via TP API | — | LastPrice (tpTriggerBy) | tpOrderType Market |
| **HEDGE_CLOSE_REST** | Buy | 2 | Short **schließen** (Rest) | `POST /v5/order/create` | **true** | **true** | LastPrice | Conditional Market IOC |
| **RE_HEDGE_50** | Sell | 2 | Short **öffnen** (nach CR) | wie HEDGE_OPEN_50 | false | false | LastPrice | Conditional Market IOC |

**triggerDirection (Bybit, Ist-Builder):**

| Aktion | Schema `trigger_direction` | Bybit `triggerDirection` |
|--------|---------------------------|---------------------------|
| HEDGE_OPEN_50 / RE_HEDGE_50 (Typisch Short-Stop unten) | `down` | **2** (falling) |
| HEDGE_OPEN_50 / RE_HEDGE_50 (up) | `up` | **1** (rising) |
| HEDGE_CLOSE_REST (auto) | — (fixed prepare) | **1** (rising) — `short_close_buy_stop_market_conditional` |
| HEDGE_CLOSE_25 Partial TP | `down` | takeProfit auf Short-Position (kein separates conditional create) |

**Referenz-Code (nur Dokumentation):** `order_engine/payload_builders.py`, `hlm_live_conditional_prepare_v1.py`, `hlm_live_close_rest_prepare_v1.py`.

**Korrektur P1B:** Partial-TP-Fill in WS ist **Buy, positionIdx=2** (Short reduzieren) — **nicht** „Sell reduce“.

---

## 4. ACK, Partial Fill und Full Fill (strikt getrennt)

| Begriff | Bedeutung | Darf nicht verwechselt werden mit |
|---------|-----------|-----------------------------------|
| **REST ACK** | Order auf Exchange registriert (`retCode=0`, orderId) | Fill |
| **ORDER_ACCEPTED / UNTRIGGERED** | Order lebt, qty offen | PARTIALLY_FILLED |
| **PARTIAL_FILL** | `0 < cum_exec_qty < target_qty` | S7 / `first_tp_done` / Close-Rest-Freigabe |
| **FULL_FILL (Order)** | `cum_exec_qty ≥ target_qty` für diese Order | PARTIAL_FILL |
| **POSITION_CONFIRMED** | Authority: REST+WS konsistent für Positionsgröße | Accounting-Snapshot |

### 4.1 Partial TP und `first_tp_done` (Ist vs Ziel-Semantik)

**Ist-Code (`hlm_hedge_execution_v1.py`):** setzt `first_tp_done` u. a. nach TP-Submit-ACK — **semantisch missverständlich** (Submit ≠ Fill).

**Ziel-Spezifikation (P1B):**

- **`partial_tp_target_qty`** = `first_hedge_partial_tp_qty(filled_hedge_qty)` (50% der initial gefüllten Hedge-Menge).
- **`partial_tp_filled_qty`** = Summe bestätigter Buy-Fills (idx=2) für Partial-TP-Action.
- **S7 / `partial_tp_complete`** nur wenn `partial_tp_filled_qty ≥ partial_tp_target_qty` (WS Full + REST optional korroborieren).
- **Close Rest** (`process_automatic_close_rest_v1`) nur wenn `_confirmed_partial_tp_fill(...)` true — d. h. **nicht** allein durch TP-ACK oder beliebigen Teilstück.

### 4.2 Re-Hedge Preplacement (bestehende Strategie, separat modellieren)

- Re-Hedge-Order kann **vor** Close-Rest-Fill **platziert** sein (Preplacement) — **Overhedging-Risiko**: zusätzliche Short-Exposure wenn CR noch nicht gefüllt und RH bereits getriggert.
- **Keine** automatische Exposure-Korrektur ohne Operator-Freigabe (Design).
- Coordinator modelliert **RH_PREPLACED** vs **RH_ACTIVE_FILL** unabhängig von S7; Freigabe von CR/RH-Writes gemäß Matrix §F.

**Offene Strategieentscheidung (nicht erfunden):** Exakter Zeitpunkt der RH-Preplacement-Freigabe relativ zu TP — Ist in `hlm_live_rehedge_gate_v1` / Coordination; SM dokumentiert nur Evidence-Anforderungen.

---

## 5. Position Authority (verbindlich)

### 5.1 Rollentrennung

| Komponente | Rolle |
|----------|--------|
| **Position Authority** | Sammelt REST-Rohdaten, Normalisierung, WS-Position, Session-Metadaten → **Evidence Bundle** |
| **Trade Coordinator** | Liest Evidence → **erlaubt/verbietet** Exchange-Writes und Cancel-Pfade |

**Nicht zulässig:** Alternative Cancel-Autorisierung nur weil Legacy-P1HF-H-Pfad (`process_p1hfg_tick`) anders prüft als Rehedge (`accounting long≤0`).

### 5.2 Evidence-Regeln (normativ)

| Regel | Inhalt |
|-------|--------|
| R1 | REST-Transport-Fehler → **READ_FAILED** oder **UNKNOWN** — **niemals CONFIRMED_FLAT** |
| R2 | `accounting.long_qty == 0` → **Hinweis nur**, kein Flat-Nachweis |
| R3 | **CONFIRMED_FLAT** erfordert: aktuelle **valide** REST-Positionsbestätigung (`long_qty==0`) **und** (WS Long-Exit-Fill **oder** reconciled exit proof **oder** terminal entry outcome) |
| R4 | **STALE / CONFLICTING** blockiert Cancel-on-flat und neue Opening-Writes bis Reconcile |

### 5.3 Recovery bei verpasstem WS

1. Periodic / tick-getriebene **REST position list** (bestehend `reconcile_positions`).
2. Abgleich mit `order_map`, offenen Orders, Accounting-Fills (kein Freeze).
3. Wenn REST zeigt Long=0 und Exit-Order/Fills in History → Coordinator darf S9/S10 vorbereiten.
4. Wenn REST READ_FAILED → Remain S9, **no cancel**, retry mit Backoff (Trace: `positions_rest_chain`).

### 5.4 Bestehende `resolve_long_position_for_hedge_tick`

Wird **nicht ungeprüft** als Authority übernommen. P2 extrahiert Fakten in Authority-Bundle; Coordinator implementiert **eine** Cancel-Policy. Until then: Ist-Verhalten Production `8b932585` unverändert.

---

## 6. Accounting und Exchange-Ereignisse

- **Entfernt (Design):** `accounting_frozen`, SM-Token-Pflicht für Ledger-Apply.
- **Regel:** Bestätigte Exchange-Fills (WS Full oder reconciled REST) **immer** in Merge/Ledger verarbeiten — auch bei Hauptzustand UNKNOWN oder Unexpected Fill.
- **Unklare Ownership:** Quarantine-Liste mit vollem Trace (`ws_ownership_verdict`); **kein** stilles Verwerfen.
- **SM blockiert:** unzulässige **Writes**, nicht die **Verarbeitung** tatsächlicher Fills.

---

## 7. Entry Partial Fill und Entry Cancel (Beispiel)

**Szenario:** Planned Long **500**, gefüllt **400**, Entry-Rest **100** offen.

| Event | Position Authority | Hauptzustand | Verboten |
|-------|-------------------|--------------|----------|
| Partial fill 400 | CONFIRMED_ACTIVE, long=400 | S3 (Long confirmed; entry substate PARTIAL) | S0/S1 ohne Flat-Nachweis |
| Cancel entry rest 100 | REST: long=400, entry order CANCELED | S3 (bleibt) | IDLE wegen „Cancel“ allein |
| Hedge open | long=400 bestätigt | S4 erlaubt wenn Policy | Hedge auf 500 planen ohne Qty-Anpassung — **Operator-Strategieentscheidung** |

**Hedge-Zeitpunkt bei Partial Entry:** Wenn Ist-Policy nicht eindeutig aus Code/Runbook belegt → **OFFENE STRATEGIEENTSCHEIDUNG** (nicht in SM erfinden). Coordinator verlangt dokumentierte Policy-Flag.

---

## 8. Parallele Order-Zustände und Operationen

Pro `order_map` Ref:

| Dimension | Felder |
|-----------|--------|
| **Order lifecycle substate** | SUBMITTING … FILLED / CANCELED / … |
| **Pending operation** | none \| submit \| amend \| cancel (max one in flight) |
| **Quantities** | `target_qty`, `cum_filled_qty`, `remaining_qty` |
| **Identity** | `order_id`, `order_link_id`, `action`, generation |

**Fill während AMEND_PENDING oder CANCEL_PENDING:** sofort verarbeiten; `cum_filled_qty` aktualisieren; Pending-Operation mit neuem Exchange-Truth reconciliieren.

**Terminal-Regel:** FILLED/CANCELED/REJECTED ist **terminal** — spätere ACK darf Substate **nicht** reaktivieren (nur UNKNOWN-Reconcile mit Beweis).

---

## 9. Session Persistence und Action Identity

| Feld | Zweck |
|------|--------|
| `trade_generation` | Neuer Trade nach S10 |
| `state_revision` | Monoton pro erfolgreicher Session-Mutation |
| `mutation_serial` | Single-writer Queue pro setup |
| `pending_intent` | Vor Exchange-Write persistent: `action_id`, action, semantics hash, prep idempotency_key |

**Restart:** Keine blinde Wiederholung von `pending_intent` — zuerst open orders + positions reconcile; dann fortsetzen oder intent verwerfen mit Trace.

**Single writer:** Alle `save_real_session` über einen Hook (Phase 3 Migration); atomar write temp+rename.

---

## 10. COMPLETED (S10) — harte Bedingungen

- Position Authority **CONFIRMED_FLAT**
- Keine relevanten Orders in non-terminal UNKNOWN
- Kein `pending_intent` ohne Reconcile
- Coordinator-Freigabe für Session-Abschluss

---

## 11. Debug Trace

Unverändert `fbbd9bfc`; P1B ergänzt semantische Felder in Spec: `partial_tp_target_qty`, `partial_tp_filled_qty`, `action_id`, `state_revision`.

---

## 12. Abgrenzung

Keine Implementierung, keine Payload-Änderungen, keine Strategieparameter-Änderung ohne Freigabe. Cancel-Evidence-Kandidaten nicht mergen.