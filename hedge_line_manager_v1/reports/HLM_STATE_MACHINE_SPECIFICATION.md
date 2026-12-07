# HLM_STATE_MACHINE_SPECIFICATION

**Status:** P1C Final Strategy Clarified (Design only — **Implementation NOT approved**)  
**Referenzen:** Production `8b932585`, Trace `fbbd9bfc`, Architecture docs `d127ca03` (P1B)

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
| **S4** | HEDGE_PENDING | Initial-Hedge **Zielqty noch nicht vollständig** gefüllt (Substate PARTIAL oder offen) |
| **S5** | HEDGE_CONFIRMED | Hedge-Zielqty **vollständig** bestätigt (`cum_filled ≥ hedge_target`) — **nicht** bei Teilstück allein |
| **S6** | PARTIAL_TP_PENDING | Partial-TP aktiv; Ziel-TP-Qty noch nicht vollständig gefüllt; **Re-Hedge-Preplacement erlaubt** (P1C); TP-Substate bleibt sichtbar |
| **S7** | PARTIAL_TP_COMPLETE | **Vorgesehene** Partial-TP-Menge vollständig bestätigt (siehe §4) — nicht „irgendein Teilfill“ |
| **S8** | HEDGE_CYCLE_ACTIVE | Close Rest und/oder Re-Hedge Substates aktiv (parallel erlaubt) |
| **S9** | EXIT_RECONCILIATION | Long-Exit-Signal; Flat noch nicht **CONFIRMED_FLAT** oder Orders unklear |
| **S10** | COMPLETED | **`ALL_POSITIONS_CONFIRMED_FLAT`** (Long=0 **und** Short=0 autoritativ) + Orders terminal + keine Unknowns (§5.2a, §10) |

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

**Exit-Fill (P1C):** **MAIN_LONG_CLOSE** bestätigter Fill = **Sell, positionIdx=1**. **Buy, positionIdx=1** ist **kein** Long-Exit (z. B. Entry/Open) — darf Exit-Reconciliation nicht allein triggern.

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

### 4.2 Operator-bestätigte Re-Hedge-Strategie (P1C — verbindlich, Ist unverändert)

Re-Hedge-Linie wird **bewusst ausreichend weit unterhalb** der Partial-TP-Linie platziert. **Keine offene Strategieentscheidung.**

**Referenzablauf (500 DOGE Long):**

| Schritt | Aktion | Menge | Hauptzustand / Hinweis |
|--------|--------|-------|-------------------------|
| 1 | Initial Hedge gefüllt | 250 Short | S5 |
| 2 | Partial TP anlegen | 125 | Prepare |
| 3 | Partial TP Exchange-Platzierung **und Binding** bestätigt | 125 | S6 (`tp`: ACTIVE/gebunden) |
| 4 | **Re-Hedge sofort platzieren** | 125 | **S6** — `RH_PREPLACE` **erlaubt**; **nicht** auf vollständigen Partial-TP-Fill warten |
| 5 | — | — | Close Rest **erst nach** vollständigem Partial-TP-Fill |
| 6 | Nach vollem Partial-TP-Fill | 125 CR erstellen | S7 → S8 |
| 7a | **Close Rest zuerst** gefüllt | — | Vorhandene RH-Order: **Native Qty Amend** 125 → 250 (`hlm_live_rehedge_coordination_v1`) |
| 7b | **Re-Hedge zuerst** gefüllt | — | Vorhandene Close-Rest-Order **canceln**; Terminalstatus bestätigen |

- **S7** = Partial-TP-Ziel vollständig gefüllt (Fill-Evidence). **S6** darf parallel **RH_UNTRIGGERED** führen.
- **Abweichende Fill-Reihenfolgen** (extreme Moves): Logging + Reconciliation; **keine** neue automatische Exposure-Korrektur.

**Partial-TP bei Hedge Partial Fill (Initial):** Wenn Initial-Hedge nur teilweise gefüllt (S4), Zeitpunkt für Partial-TP-Erstellung → **OFFENE STRATEGIEENTSCHEIDUNG** (nur wenn bestehende freigegebene Policy nicht eindeutig belegt).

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
| R1 | REST-Transport-Fehler → **READ_FAILED** oder **UNKNOWN** — **niemals** Flat-Nachweis |
| R2 | `accounting.long_qty == 0` oder `short_qty == 0` allein → **Hinweis nur**, kein autoritativer Flat-Nachweis |
| R3 | **LONG_CONFIRMED_FLAT:** valide REST `long_qty==0` **und** (WS **Sell idx=1** Exit-Fill **oder** reconciled long-exit proof). **Nicht:** terminaler Entry-Outcome allein, wenn zuvor eine Long-Position **tatsächlich gefüllt** war |
| R4 | **SHORT_CONFIRMED_FLAT:** valide REST `short_qty==0` **und** Short-Close-Fills / reconciled short-flat proof |
| R5 | **ALL_POSITIONS_CONFIRMED_FLAT** = R3 **und** R4 gleichzeitig. **Long=0 bei Short>0 darf niemals S10 auslösen** |
| R6 | **STALE / CONFLICTING** blockiert Cancel-on-flat und neue Opening-Writes bis Reconcile |

### 5.2a Flat-Typen vs Hauptzustand

| Evidence-Typ | Verwendung |
|--------------|------------|
| LONG_CONFIRMED_FLAT | S9 Long-Exit abgeschlossen; Hedge-Cancel-Policy; **nicht** S10 allein |
| SHORT_CONFIRMED_FLAT | Short-Lifecycle terminal; **nicht** S10 allein |
| ALL_POSITIONS_CONFIRMED_FLAT | **Einzige** Basis für **S10 COMPLETED** |

### 5.3 Recovery bei verpasstem WS

1. Periodic / tick-getriebene **REST position list** (bestehend `reconcile_positions`).
2. Abgleich mit `order_map`, offenen Orders, Accounting-Fills (kein Freeze).
3. Wenn REST zeigt Long=0 und **Sell idx=1** Exit-Fills / reconciled proof → S9; **S10** erst bei **ALL_POSITIONS_CONFIRMED_FLAT**.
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

**S10 nur bei `ALL_POSITIONS_CONFIRMED_FLAT`:**

1. Long=0 autoritativ bestätigt (**LONG_CONFIRMED_FLAT**).
2. Short=0 autoritativ bestätigt (**SHORT_CONFIRMED_FLAT**).
3. Alle **relevanten** Orders terminal (FILLED / CANCELED / REJECTED — kein ACTIVE/UNKNOWN).
4. Keine **Unknown Orders** (unowned / unreconciled open orders für dieses Setup).
5. Keine ungeklärten **`pending_intent`** / Pending Operations.

**Verboten:** S10 aus **S0 IDLE** oder **S1 PREPARED**; Long=0 allein bei Short>0; Entry-Outcome ohne Positions-/Exit-Evidence nach realer Long-Fill.

---

## 11. Debug Trace

Unverändert `fbbd9bfc`; P1B ergänzt semantische Felder in Spec: `partial_tp_target_qty`, `partial_tp_filled_qty`, `action_id`, `state_revision`.

---

## 12. Abgrenzung

Keine Implementierung, keine Payload-Änderungen, keine Strategieparameter-Änderung ohne Freigabe. Cancel-Evidence-Kandidaten nicht mergen.