# HLM_CENTRAL_STATE_SNAPSHOT_P3_CANDIDATE_READY

**Zielstatus:** `HLM_CENTRAL_STATE_SNAPSHOT_P3_CANDIDATE_READY`  
**Branch:** `feature/hlm-state-machine-p3`  
**Basis:** `de866fa6` (P2 development checkpoint)  
**Implementation baseline:** `3a7f472a` (P2C minimal patch)  
**Regression:** **353 passed** (341 + 12 P3), 13 deselected  
**Deploy / Restart / Live Writes:** Nicht freigegeben

---

## Zentraler State Snapshot

| Komponente | Pfad | Rolle |
|------------|------|--------|
| Snapshot-Ableitung S0–S10 | `dashboard/research_charts/hlm_central_state_snapshot_v1.py` | Deterministische `hlm_main_state` + `hlm_order_substates` aus Position Authority, Accounting, `hedge_lifecycle_p1hfg`, Entry-Status, Pending Intent |
| Dual-Write | `apply_central_state_snapshot_dual_write` | Additive Session-Felder; `hlm_legacy_main_state_hint` nur für Trace-Vergleich |
| Pending Intent | Schema `p3_pending_intent_v1` | Vorbereitet (`action_id`, `status`); **keine** neue Order-Autorisierung |

**Regeln (Auszug):** ACK ≠ Fill (S2); Partial Entry bleibt S3; Re-Hedge-Preplacement in S6; Close Rest in S8 nur nach bestätigtem Partial-TP; Long=0/Short>0 → S9, nie S10; unresolved `pending_intent` blockiert S10.

---

## Zentraler Session Writer

| Änderung | `hlm_live_real_store_v1.py` |
|----------|-----------------------------|
| Atomar | `.json.tmp` + `os.replace` |
| Serialisiert | `threading.Lock` pro Setup-Pfad |
| `state_revision` | Monoton; Strict-Modus via `HLM_SESSION_REVISION_STRICT=1` |
| Dual-Write Migration | Bei veralteter In-Memory-Revision: Catch-up + `session_revision_stale_catch_up` im Trace (kein stilles Überschreiben ohne Markierung) |
| `mutate_real_session` | Ein Lock über Load → Mutate → Save |

Trace: `trace_session_persist` erweitert um `central_state_dual_write` und `session_revision_stale_catch_up` (FULL).

---

## Wiederverwendete Funktionen / Quellen

- `merge_lifecycle` / Lifecycle-Konstanten — `hlm_hedge_lifecycle_v1.py`
- `initial_hedge_qty` — `hlm_hedge_targets_v1.py`
- `pending_entry_session_active` — `hlm_live_pending_entry_v1.py`
- `CONFIRMED_ACTIVE` / `CONFIRMED_FLAT` — `hlm_position_authority_v1.py`
- `get_long_exit_evidence` — `hlm_long_exit_evidence_v1.py` (S9)
- `save_real_session` — einziger Persistenzpfad (erweitert, nicht dupliziert)

---

## Verbleibende Legacy-Zustände

| Legacy | Weiterhin maßgeblich für Trading |
|--------|----------------------------------|
| `hedge_lifecycle_p1hfg` (`hedge_state`, `tp_state`, `first_tp_done`, …) | Ja |
| `entry_submit_status` | Ja |
| `persist_lifecycle` direkt in Executors | Ja |
| `hlm_legacy_main_state_hint` | Nein (nur Dual-Write-Vergleich) |

---

## Entfernung ab P4 / P5 (geplant)

| Phase | Entfernung / Umbau |
|-------|-------------------|
| **P4** | Trading-Entscheidungen über `hlm_trade_coordinator_v1`; Legacy-Hinweis optional entfallen |
| **P5** | Direkte Lifecycle-Mutation außerhalb Coordinator; Accounting-only Cancel-Pfade; ggf. striktes Revision-Enforcement ohne Catch-up |

---

## Tests

`research_charts/tests/test_hlm_central_state_snapshot_p3_v1.py` (12 Fälle)  
Regression-Bundle: `hlm_run_regression_bundle.sh` ergänzt.

---

## Netto-Codeänderungen (Überblick)

Neu: `hlm_central_state_snapshot_v1.py`, P3-Tests, dieser Report.  
Geändert: `hlm_live_real_store_v1.py`, `hlm_execution_trace_v1.py`, Regression-Bundle.

---

## Commit SHA

**`fcc8a557`** — `feature/hlm-state-machine-p3`