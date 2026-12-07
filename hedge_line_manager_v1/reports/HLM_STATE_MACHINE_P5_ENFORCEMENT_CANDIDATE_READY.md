# HLM_STATE_MACHINE_P5_ENFORCEMENT_CANDIDATE_READY

**Zielstatus:** `HLM_STATE_MACHINE_P5_ENFORCEMENT_CANDIDATE_READY`  
**Branch:** `feature/hlm-state-machine-p5`  
**Basis:** `94a88abb` (P4 shadow checkpoint)  
**Regression baseline:** 368 passed → **375 passed**, 13 deselected  
**Deploy / Restart / Live Writes:** Nicht freigegeben (`HLM_TRADE_COORDINATOR_ENFORCEMENT` Default `0`)

---

## Feature Flag

| Variable | Default | Wirkung |
|----------|---------|---------|
| `HLM_TRADE_COORDINATOR_ENFORCEMENT` | `0` | `1` = Coordinator-Gate vor Exchange-Writes + `pending_intent` staging |
| `HLM_TRADE_COORDINATOR_SHADOW` | `1` | Unverändert parallel (Vergleich / Trace) |

---

## Kontrollierte Write-Pfade (bei Enforcement `1`)

| Aktion | Gate (vor Write) | Legacy-Ausführung |
|--------|------------------|-------------------|
| `HEDGE_OPEN_50` | `p1hfg_hedge_open_submit` | `submit_hedge_fn` |
| `HEDGE_CLOSE_25` | `p1hfg_partial_tp_submit` | `submit_tp_fn` (+ Bind → Re-Hedge im selben Tick) |
| `RE_HEDGE_50` | `automatic_rehedge_submit` | `submit_rehedge_fn` |
| `HEDGE_CLOSE_REST` | `automatic_close_rest_submit` | `submit_close_rest_fn` |
| `OPENING_HEDGE_CANCEL` | `p1hfg_opening_hedge_cancel` | `execute_open_hedge_cancel_batch` (nach P2-Auth) |
| `CLOSE_REST_CANCEL` | `rehedge_coord_close_rest_cancel` | `cancel_close_rest_fn` |
| `REHEDGE_QTY_AMEND` | `rehedge_qty_amend` | `submit_qty_amend_fn` |

`pending_intent` wird vor Write gestaged (`stage_pending_intent_for_write` → Session-Patch wenn Store verfügbar), nach Submit `finalize_pending_intent_from_submit_out` (ACK / unknown / discarded).

---

## Coordinator-Schärfung (Matrix)

- **S2:** Kein `MAIN_LONG_OPEN` bei laufendem Entry-ACK / Pending-Entry.
- **S4:** Kein zweites `HEDGE_OPEN_50`; Primary `WAIT`.
- **S6:** `RE_HEDGE_50` nur nach Partial-TP-ACK **und** `partial_tp_order_bound` (Order-Map / `tp_order_id`).
- **S8:** Szenario A → `CLOSE_REST_CANCEL`; Szenario B → `REHEDGE_QTY_AMEND`; keine pauschale Freigabe aller Cycle-Aktionen.
- **S9:** Cancel nur mit nutzbarer Authority + gültigem Book (P2-Auth bleibt an der Cancel-Batch-Grenze).
- **Primary:** Nicht in `allowed_actions` → `WAIT` (fail-closed).

---

## Entfernte / reduzierte Legacy-Entscheidungen

- P1HFG: Hedge-/TP-Submit ohne Coordinator-Freigabe bei Enforcement (früher rein Lifecycle-Branches).
- P4-S4: optionale zweite Hedge-Open-Freigabe entfernt.
- P4-S8: pauschale Allow-Liste aller Cycle-Aktionen entfernt.

**Unverändert bewusst:** Exchange-Validierung, Ownership, P2-Cancel-Authorization, Prepare/Bind/Reconcile-Module.

---

## Verbleibende Legacy-Pfade

- **Long Entry** (`MAIN_LONG_OPEN`): noch nicht an `hlm_live_pending_entry_v1` / Entry-Worker angebunden — Enforcement dort in Folgephase.
- Shadow-Inferenz `infer_legacy_primary_action_from_p1hfg_out` (nur Diagnose).
- Lifecycle-Blocker in Modulen bleiben als Defense-in-Depth bei Enforcement `0`.

---

## Tests

- `test_hlm_trade_coordinator_p4_shadow_v1.py` — S6 Binding-Update (9).
- `test_hlm_trade_coordinator_p5_enforcement_v1.py` — S2/S4/S8, Duplicate-Block, P1HFG-Tick, Coordination-Cancel (7).

Bundle: **375 passed**.

---

## Netto-Codeänderungen (gegen `94a88abb`)

~648 Zeilen insertions, ~110 deletions über Coordinator, Snapshot-Binding, P1HFG/Re-Hedge/Close-Rest-Pfade und Tests (ohne untracked Workspace-Artefakte).

---

## Commit

**`3469f1b0`** — `feature/hlm-state-machine-p5`