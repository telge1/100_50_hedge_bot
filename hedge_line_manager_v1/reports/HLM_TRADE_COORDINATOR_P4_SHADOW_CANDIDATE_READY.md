# HLM_TRADE_COORDINATOR_P4_SHADOW_CANDIDATE_READY

**Zielstatus:** `HLM_TRADE_COORDINATOR_P4_SHADOW_CANDIDATE_READY`  
**Branch:** `feature/hlm-state-machine-p4`  
**Basis:** `59b27429` (P3 development checkpoint)  
**Regression baseline:** 359 passed → **368 passed**, 13 deselected  
**Deploy / Restart / Live Writes / Enforcement:** Nicht freigegeben (Shadow only)

---

## Zentrale Entscheidungsfunktion

| Komponente | Datei | Rolle |
|------------|-------|-------|
| `evaluate_trade_coordinator` | `research_charts/hlm_trade_coordinator_v1.py` | Einzige P4-Entscheidungsfunktion: leitet `S0`–`S10` aus `build_central_state_snapshot`, Accounting, Lifecycle, Position Authority, Open-Order-Book und `pending_intent` ab; liefert `primary_next_action`, `allowed_actions`, `blocked_actions`. **Keine Exchange-Writes** (`writes_performed_by_coordinator` immer 0). |
| `compare_coordinator_shadow` | gleich | Vergleicht Coordinator-Primary mit inferierter Legacy-Primary (`aligned` / `mismatch`). |
| `run_trade_coordinator_shadow_for_p1hfg` | gleich | Hook für `process_p1hfg_tick`: Coordinator + Vergleich → `legacy_out["trade_coordinator_shadow"]` + Trace. |

**Env:** `HLM_TRADE_COORDINATOR_SHADOW` (Default `1` = aktiv); `0` schaltet Shadow aus.

---

## Zuordnung zu bestehenden Order-Funktionen (Legacy bleibt ausführend)

| Coordinator-Aktion | Legacy-Ausführung (unverändert) |
|--------------------|----------------------------------|
| `MAIN_LONG_OPEN` | Entry-Pending / Pending-Entry-Pfade (`hlm_live_pending_entry_v1`, Worker-Bridge) |
| `HEDGE_OPEN_50` | `process_p1hfg_tick` → `submit_hedge_fn` / Hedge-Line-Submit |
| `HEDGE_CLOSE_25` | `process_p1hfg_tick` → `submit_tp_fn` / Partial-TP-Bind |
| `RE_HEDGE_50` | `process_automatic_rehedge_v1` (nach TP-ACK) + `process_rehedge_coordination_tick_v1` |
| `HEDGE_CLOSE_REST` | `process_automatic_close_rest_v1` |
| `OPENING_HEDGE_CANCEL` | `plan_open_hedge_cancels` / `execute_open_hedge_cancel_batch` + P2 Cancel-Authorization |
| `REHEDGE_QTY_AMEND` / `CLOSE_REST_CANCEL` | `process_rehedge_coordination_tick_v1` |

Coordinator **entscheidet nur**; P5 kann diese Pfade schrittweise durch Coordinator-Enforcement ersetzen.

---

## Shadow-Vergleich

| Mechanismus | Umsetzung |
|-------------|-----------|
| Integration | `hlm_hedge_execution_v1._attach_p1hfg_trade_coordinator_shadow` auf **allen** `process_p1hfg_tick`-Returns (Gate-off, Preview-Skip, Position/Cancel-Blöcke, Hauptpfad). |
| Legacy-Inferenz | `infer_legacy_primary_action_from_p1hfg_out` aus `hedge_events`, `tp_events`, `close_rest`, `rehedge_coordination`, `hedge_cancel`. |
| Trace | `trace_trade_coordinator_shadow` → Event `trade_coordinator_shadow` (FULL-Trace-kompatibel). |

---

## Sicherheitsregeln (im Coordinator abgebildet)

- ACK ≠ Fill: `S4` → `WAIT`; Re-Hedge in `S6` nur mit `partial_tp_ack_without_fill`, Close-Rest in `S7` nur mit `partial_tp_fill_confirmed`.
- Authority UNKNOWN/STALE/CONFLICTING blockiert Write-Aktionen.
- `pending_intent` blockiert dieselbe Aktion (keine Doppel-Order).
- `S9`: Opening-Hedge-Cancel nur mit nutzbarer Position Authority + gültigem Open-Order-Book (P2-Policy).
- `S10`: keine neuen Orders; Eligibility-Konflikt → `WAIT` mit Grund.

---

## Abweichungen / bekannte Shadow-Mismatches

- Legacy wählt oft **erste ausgeführte** Sub-Aktion pro Tick (z. B. TP + automatisches Re-Hedge in einem Tick); Coordinator liefert **eine** Primary gemäß Matrix — Vergleich markiert `legacy_allowed_but_not_primary`, wenn Legacy ∈ `allowed_actions`.
- Re-Hedge-/Close-Rest-Koordination in `S8` kann mehrere erlaubte Aktionen haben; Primary ist Close-Rest-orientiert; Legacy-Inferenz kann Re-Hedge-Amend priorisieren.
- Keine Shadow-Hook auf isoliertem `process_rehedge_coordination_tick_v1`-Worker-Einstieg (nur über P1HFG-Tick-Return sichtbar); optionaler P5-Hook.

---

## Legacy-Pfade für P5-Entfernung (Kandidaten)

1. Verstreute „nächster Schritt“-Guards in `process_p1hfg_tick` (Hedge/TP-State-Branches), sobald Coordinator enforced.
2. Doppelte Eligibility für Close-Rest vs. Partial-TP-Fill (Legacy + Snapshot) → eine Coordinator-Quelle.
3. Ad-hoc `opening_writes_blocked` / Blocker-Listen, die Matrix-duplizieren.
4. `infer_legacy_primary_action_from_p1hfg_out` entfällt, wenn Legacy nicht mehr autonom entscheidet.

**Nicht anfassen in P4:** Order Engine, Session-Store, Strategie-Preview, Chart/Pool.

---

## Tests

`research_charts/tests/test_hlm_trade_coordinator_p4_shadow_v1.py` (9 Fokusfälle):

- Matrix: S3 hedge open, S5 partial TP, S6 re-hedge nach TP-ACK + Close-Rest deny, S7 Close-Rest nach Fill, S9 cancel, S10 block.
- `pending_intent` duplicate block.
- Isolierter P1HFG-Tick mit Shadow-Payload, 0 Coordinator-Writes.
- Shadow mismatch sichtbar (`compare_coordinator_shadow`).

Bundle: `hedge_line_manager_v1/tools/hlm_run_regression_bundle.sh` — **368 passed**.

---

## Commit

**`d3ab5bc2`** — `feature/hlm-state-machine-p4`