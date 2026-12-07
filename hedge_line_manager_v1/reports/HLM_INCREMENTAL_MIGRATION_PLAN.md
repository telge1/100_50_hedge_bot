# HLM_INCREMENTAL_MIGRATION_PLAN

**Prinzip:** Schrittweise; jeder Schritt behält **260+** Regression-Tests grün (Trace-Baseline `fbbd9bfc`); **kein Big Bang**.  
**P1C (aktuell):** Gezielte Strategie-Klarstellungen in Docs — **kein Code**, **Implementation NOT approved**.  
**Production:** bleibt `8b932585` bis explizite Merge-Freigaben.

---

## Phase 0 — Abgeschlossen (Trace only, Branch `feature/hlm-full-e2e-debug-trace`)

- Passive E2E + Root-Cause Trace (`fbbd9bfc`)
- Architecture Audit Findings dokumentiert
- Regression bundle: **260 passed** (Baseline für alle späteren Phasen)
- **Kein** Production-Merge

---

## Phase 1 — Specification & Read Model (kein Runtime-Modul)

**Deliverables:** Report-Suite P1C — `HLM_STATE_MACHINE_SPECIFICATION_P1C_FINAL_STRATEGY_CLARIFIED`

| Task | Outcome |
|------|---------|
| Freeze S0–S10 + Order-Substates + Pending Ops | P1B sign-off pending |
| Binding order semantics (§3 Spec) + Matrix WS fix | Done in docs |
| ACK vs Fill vs `first_tp_done` Ist/Ziel | Documented |
| Single cancel evidence path (no P1HF-H vs rehedge split) | Matrix §F |
| Remove `accounting_frozen` from design | Spec §6 |
| Trace event checklist per matrix row | Align with `fbbd9bfc` |

**Risiko:** 0 (read-only)

---

## Phase 2 — Position Authority & REST semantics (minimal code, fail-closed)

**Scope:** Nur Interpretation — **keine** Strategieänderung.

1. Wrapper `hlm_position_authority_v1.py` (thin): `reconcile_positions` + normalize + WS/session hints → **Evidence Bundle** (keine Write-Entscheidung)
2. Transport-Fehler: `READ_FAILED` / `UNKNOWN` — **niemals** CONFIRMED_FLAT bei leerem Erfolg nach `_get` None
3. `process_rehedge_coordination_tick_v1`: Cancel nur nach **dieselbe** Coordinator-Policy wie `execute_open_hedge_cancel_batch`
4. Missed-WS recovery: dokumentierter REST reconcile tick (Spec §5.3)
5. Tests: erweitern `test_hlm_execution_trace_root_cause_v1` + position confirmation tests

**Gate:** Kein Deploy ohne **260+** grün + Trace-Repro REST failure chain.

---

## Phase 3 — State snapshot (session schema additive)

1. Additive Felder: `hlm_main_state`, `hlm_order_substates`, `trade_generation`, **`state_revision`**, **`pending_intent`** (`action_id`)
2. `persist_lifecycle` / entry status **abgeleitet** aus Snapshot (dual-write period)
3. Single session writer helper — alle `save_real_session` durchlaufen Hook (pass-through zuerst); atomar temp+rename

**Gate:** Dual-write Vergleich in FULL Trace (old vs new snapshot).

---

## Phase 4 — Coordinator (orchestriert, ersetzt keine Executor-Logik)

1. `hlm_trade_coordinator_v1` — `(session, event, authority_bundle) -> list[AuthorizedIntent]`
2. `process_p1hfg_tick` ruft Coordinator vor Writes
3. Worker ledger: **confirmed fills always apply**; SM blockiert nur unauthorized **writes** (P1B §6)

**Gate:** **Shadow mode** — Coordinator entscheidet parallel, Writes noch von Alt-Logik (log only); vollständige isolierte Abnahme vor Enforcement.

---

## Phase 5 — Enforcement

1. Writes blockiert wenn Coordinator nicht autorisiert (feature flag)
2. Remove direkte Lifecycle-Mutation außerhalb Coordinator
3. Deprecate accounting-only cancel paths

**Gate:** E2E harness + live audit checklist; Production Rollout separat; **260+** regression.

---

## Branch-Strategie

| Branch | Inhalt |
|--------|--------|
| `main` / production | `8b932585` |
| `feature/hlm-full-e2e-debug-trace` | Trace only (`fbbd9bfc`) |
| `feature/hlm-state-machine-architecture-p1` | P1/P1B docs |
| Exit/Cancel Evidence | **Nicht** in State-Machine-Branch mischen |
| Zukünftig `feature/hlm-state-machine-p2` | Von production + cherry-pick trace |

---

## Rollback

Jede Phase hinter Feature-Flag / Env:

- `HLM_POSITION_AUTHORITY_ENFORCE=0|1`
- `HLM_TRADE_COORDINATOR_SHADOW=1`
- `HLM_EXECUTION_TRACE_MODE` unabhängig

---

## Erfolgskriterien (gesamt)

1. Ein Trace pro Trade rekonstruiert: Main State + Substates + Evidence + `action_id`
2. REST outage → kein silent CONFIRMED_FLAT
3. Partial TP ACK ≠ S7; Close Rest nur nach confirmed partial TP fill (Zielverhalten)
4. **260+** Regression tests + keine ungeplanten Exchange-Writes in CI
5. Strategie-Parameter unverändert
6. Trace candidate **`fbbd9bfc`** erhalten auf Trace-Branch

---

## Explizit nicht in Migration

- Neue Order Engine
- Payload-Änderungen (P1B: docs only)
- Chart/Pools/Indikator-Änderungen
- Merge nicht deployter Cancel-Evidence ohne Product-Freigabe
- Production Restart/Deploy in P1–P3
- Automatische Exposure-Korrektur bei RH over-hedge ohne Operator