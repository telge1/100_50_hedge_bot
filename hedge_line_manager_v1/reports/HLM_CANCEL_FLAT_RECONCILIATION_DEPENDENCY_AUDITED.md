# HLM_CANCEL_FLAT_RECONCILIATION_DEPENDENCY_AUDITED

**Scope:** Read-only audit · **Candidate:** `6cc5bd75` · **Production ref:** `8b932585`  
**Verdict:** Freeze Punkt 3 (**„keine zirkuläre Abhängigkeit“**) ist im **Code-Callgraph** korrekt, aber im **Lifecycle-Datenmodell** besteht eine **logische Sackgasse** zwischen Hedge-Cancel-Gate und Flat-Reconcile. Deployment aus diesem Grund **weiterhin nicht** durch diese Analyse freigegeben.

---

## 1. Befunde des Reviewers — Bestätigung

| Befund | Audit |
|--------|--------|
| **1** Mapped opening hedge bei Long=0 nur mit `ENTRY_POSITION_FLAT_RECONCILED` cancelbar | **Bestätigt** in `entry_flat_reconciled_for_hedge_cancel` + `resolve_long_position_for_hedge_tick` (`pending_hedge` → `allow_hedge_open_cancel: true` nur wenn `flat_proof`). |
| **2** `assess_flat_release_eligibility` blockiert bei `open_total > 0` | **Bestätigt** — jede offene Order (inkl. untriggered Hedge-Conditional) verhindert Release; `entry_open_matches` ist zusätzlich, nicht ersatzweise. |
| **3** `test_d_*` setzt `ENTRY_POSITION_FLAT_RECONCILED` im Fixture | **Bestätigt** — beweist Cancel-Batch-Mechanik, **nicht** Worker-Kette Long-Exit → Hedge offen → Flat. |

---

## 2. Fachliche Trennung (Pflicht)

| Konzept | Zweck | Autoritative Quelle | Typischer Disk-Trigger |
|---------|--------|---------------------|-------------------------|
| **Positionsbestätigung (Trading)** | Darf P1HF-H einen Hedge-Cancel **ausführen**? | REST `reconcile_positions` (fail-closed), optional Worker-Hint; **nicht** allein Accounting | `allow_hedge_open_cancel`, `long_position_state` |
| **Session-Freigabe (Lifecycle)** | Setup/Drawing/REAL-Session **terminal** freigeben | `ENTRY_POSITION_FLAT_RECONCILED` nach `reconcile_flat_position_lifecycle_session` | `real_session_active: false`, Ownership-Release |

`6cc5bd75` **verknüpft** diese Ebenen: Trading-Cancel bei mapped hedge verlangt den **Session-Freigabe-Status**, obwohl Freigabe einen **leeren Orderbuch-Snapshot** voraussetzt — der Hedge selbst ist noch ein Open Order.

---

## 3. Rekonstruierte Kette (Soll-Lifecycle)

```mermaid
sequenceDiagram
    participant EX as Exchange
    participant W as Worker Tick
    participant FR as Flat Reconcile
    participant P1 as process_p1hfg_tick
    participant CB as execute_open_hedge_cancel_batch

    Note over EX: Long Fill
    EX->>W: WS fill promoted
    P1->>EX: Hedge Create write
    Note over EX: External Long Exit
    EX->>W: Positions 0/0 REST
  Note over EX: Hedge conditional still Untriggered
    W->>FR: maybe_flat_reconcile (optional early)
    FR-->>W: blocked open_orders_remain
    W->>P1: periodic tick
    P1->>P1: resolve_long_position
    alt 6cc5bd75 pending hedge
        P1-->>W: allow cancel only if FLAT_RECONCILED on disk
        Note over P1,FR: FLAT not set while hedge open
        P1-->>W: BLOCK cancel (STALE/UNKNOWN)
    else intended order
        P1->>CB: cancel hedge (REST long=0 proven)
        CB->>EX: cancel write
        W->>FR: flat reconcile (book clean)
        FR->>FR: ENTRY_POSITION_FLAT_RECONCILED
    end
```

### Schritt-für-Schritt (Dateireferenzen)

1. **Long Fill → Hedge Create** — unverändert Baseline `2d61be56` / `process_p1hfg_tick` mit long > 0.
2. **Externer Long Exit** — Exchange `long_qty=0`; Session typischerweise weiter `entry_submit_status=ORDER_CONFIRMED`, `order_map` enthält Hedge-Ref, `hedge_lifecycle_p1hfg` z. B. `HEDGE_PENDING_TRIGGER`.
3. **Worker Tick** — `process_real_worker_tick` (`hlm_live_real_worker_bridge_v1.py`): optional `maybe_flat_reconcile_at_worker_tick` **vor** P1HF-H.
4. **Flat Reconcile (early)** — `needs_flat_position_lifecycle_reconcile` true bei `ORDER_CONFIRMED` + `real_session_active`; `assess_flat_release_eligibility`: Positions 0/0 **aber** `open_orders_remain` wenn Hedge noch auf dem Buch → **kein** `ENTRY_POSITION_FLAT_RECONCILED`.
5. **P1HF-H Cancel-Pfad** — `long_qty<=0` → `resolve_long_position_for_hedge_tick`:
   - `mapped_opening_hedge_pending` **true**
   - `recent_confirmed_long_fill_evidence` **true** (ORDER_CONFIRMED + Lifecycle)
   - `entry_flat_reconciled_for_hedge_cancel` **false**
   - → **`POSITION_STALE`**, `allow_hedge_open_cancel: false` (fill_proof-Zweig)
6. **Hedge Cancel** — wird **nicht** ausgeführt.
7. **Terminal / Flat** — Flat kann erst laufen, wenn **keine** Open Orders (`open_total==0`); Hedge-Cancel wäre Voraussetzung — **Zirkel**.

### Logische Abhängigkeit vs. Freeze-Punkt 3

| Freeze-Formulierung | Tatsächlich |
|---------------------|------------|
| „Cancel ruft Flat nicht auf“ | **Ja** — keine Aufrufkante `execute_open_hedge_cancel_batch` → `reconcile_flat_*`. |
| „Keine zirkuläre Abhängigkeit“ (lifecycle-fachlich) | **Nein** unter `6cc5bd75` — **Cancel erfordert Status**, den **Flat nur nach leerem Buch** setzen darf, während **Hedge genau dieses Open Order** ist. |

---

## 4. Vergleich `c561deab` vs. `6cc5bd75` (gleicher Exit-Fall)

| State | `c561deab` | `6cc5bd75` |
|-------|------------|------------|
| REST long=0, `ORDER_CONFIRMED`, mapped hedge pending | `session_long && pending` → **Block** (STALE) | `fill_proof && pending` → **Block** (STALE) |
| REST long=0, **kein** `session_long`, mapped hedge pending | **Allow cancel** (g29-Loch) | Ohne `FLAT_RECONCILED` → **Block** (UNKNOWN) |
| REST long=0, hedge weg, `FLAT_RECONCILED` gesetzt | Allow (kein pending) | Allow mit `flat_proof` |

`6cc5bd75` schließt das g29-Loch, erzeugt aber die **Sackgasse** für den **ehrlichen** Fall „Long wirklich zu, Session noch ORDER_CONFIRMED, Hedge offen“, sofern Flat nicht **vor** dem Hedge durch einen anderen Mechanismus gesetzt wird.

---

## 5. `execute_open_hedge_cancel_batch` und `position_assess=None`

### Gate-Logik (Auszug)

```python
if position_assess is not None and not position_assess.get("allow_hedge_open_cancel"):
    ... skipped_writes, blocked ...
# position_assess is None → gate skipped → cancel writes allowed
```

### Produktive Aufrufer (REAL / automatisch)

| Aufrufer | `position_assess` | Automatischer Cancel ohne Assessment? |
|----------|-------------------|--------------------------------------|
| `process_p1hfg_tick` (`hlm_hedge_execution_v1.py`) | **Immer** `pos_assess` nach `resolve_long_position_for_hedge_tick` | **Nein** — Tick ruft Batch nur nach Assess; blockierte Pfade kein Write. |
| `process_rehedge_coordination_tick_v1` (`hlm_live_rehedge_coordination_v1.py`) | **Seit 6cc5bd75** immer `resolve_*` | **Nein** auf Coordination-Pfad. |
| Tests / direkte Batch-Calls | Oft `None` | Nur isolierte Tests / Legacy-Safety-Tests — **nicht** Worker-Bridge. |

**Schluss REAL automatic path:** Kein aktueller Worker-Pfad ruft Batch mit `position_assess=None` auf. **Defense-in-depth-Lücke:** Batch selbst kann bei `None` noch schreiben (z. B. künftige Caller, manuelle API).

**Ohne gültige Positionsbestätigung:** Unter `6cc5bd75` blockiert `resolve_*` fast alle Fälle mit mapped hedge + fill proof; **automatischer Cancel ohne REST-bestätigtes Flat** tritt im REAL-Pfad **nicht** auf — im ehrlichen Exit-Fall ist das Problem **Über-Blockierung** (kein Cancel), nicht Unter-Blockierung.

---

## 6. Tests — Lifecycle-Nachweis-Lücke

| Test | Was bewiesen wird | Was fehlt |
|------|-------------------|-----------|
| `test_d_confirmed_flat_still_cancels` / `test_confirmed_long_flat_still_cancels` | Cancel bei vorgegebenem `FLAT_RECONCILED` | Schritt Flat durch Exchange-Snapshot + `open_orders_remain` |
| `test_g29_periodic_stale_zero_long_blocks_cancel` | False-flat blockiert | — |
| `test_hlm_p1hec_flat_position_reconcile_v1` | `open_orders_remain` bei `open_orders_total=1` | Kombination mit mapped hedge + ORDER_CONFIRMED |
| `test_hlm_p1hfh_hedge_execution_safety_v1::test_d_*` | Batch ohne `position_assess` | Kein Gate |

**Akzeptanzkriterium Review:** Künstliches `ENTRY_POSITION_FLAT_RECONCILED` im Fixture **genügt nicht** als Vollchain-Beweis — **bestätigt**.

---

## 7. Minimaler Recovery-Vorschlag (keine Implementierung)

Ziel: **g29-Recurrence geschlossen** halten, **ohne** Cancel an `ENTRY_POSITION_FLAT_RECONCILED` zu koppeln.

1. **Zwei Gates trennen (kleinster Diff)**
   - `allow_hedge_open_cancel` bei `pending_hedge`: **true** nur wenn  
     `executor` REST **ok** ∧ `rest_long==0` ∧ **nicht** false-flat (z. B. bestehende STALE-Regeln: fill_proof + REST0 **ohne** widersprüchlichen Hint/History; WS/REST-Konflikt fail-closed).
   - `ENTRY_POSITION_FLAT_RECONCILED`: **unverändert** nur via `reconcile_flat_position_lifecycle_session` nach leerem Buch (hedge bereits gecancelt).

2. **`entry_flat_reconciled_for_hedge_cancel` aus Cancel-Authorize entfernen**  
   Flat-Status nur für Session-Release / Drawing / Dedup behalten, nicht für Trading-Cancel.

3. **Batch härtung (eine Zeile Verhalten)**  
   Bei `allow_exchange_writes` und REAL-Pfad: `position_assess is None` → **blocked** (fail-closed), nicht optional gate.

4. **Regression (neu, ohne Fixture-Flat-Preset)**  
   Isolierter Worker-Test: Fill → hedge in `order_map` → Mock REST 0/0 + open hedge row → `process_p1hfg_tick` → **1 cancel write** → zweiter Tick Mock leeres Buch → `reconcile_flat_*` → `FLAT_RECONCILED`.

5. **Dokumentation Freeze**  
   Punkt 3 künftig unterscheiden: **Call-Zirkel** vs. **Status-Zirkel**.

---

## 8. Checkpoint

| Item | Value |
|------|--------|
| Status | `HLM_CANCEL_FLAT_RECONCILIATION_DEPENDENCY_AUDITED` |
| Candidate audited | `6cc5bd75` |
| Circular dependency (logical) | **YES** — Cancel authorize ↔ Flat release via `ENTRY_POSITION_FLAT_RECONCILED` + `open_orders_remain` |
| Circular dependency (call graph) | **NO** |
| `position_assess=None` REAL auto-cancel | **No current path**; batch API still permissive |
| Deployment | **Not approved** (per this audit) |

**Referenzen:** `1c16683a` · `2d61be56` · `c561deab` · `8b932585` · `6cc5bd75`