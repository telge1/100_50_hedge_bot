# HLM_INCREMENTAL_MIGRATION_PLAN

**Prinzip:** Schrittweise; jeder Schritt behält 258+ Regression-Tests grün; **kein Big Bang**.  
**P1 (aktuell):** Nur Dokumentation — **kein Code**.  
**Production:** bleibt `8b932585` bis explizite Merge-Freigaben.

---

## Phase 0 — Abgeschlossen (Trace only, Branch `feature/hlm-full-e2e-debug-trace`)

- Passive E2E + Root-Cause Trace (`fbbd9bfc`)
- Architecture Audit Findings dokumentiert
- **Kein** Production-Merge

---

## Phase 1 — Specification & Read Model (kein Runtime-Modul)

**Deliverables:** Diese Report-Suite + Review mit Ops/Strategy.

| Task | Outcome |
|------|---------|
| Freeze S0–S10 + Substates glossary | Sign-off |
| Map every cancel path to matrix row | Finding 4 closed in design |
| Define Position Authority API (function signatures wrapping existing) | Interface doc only |
| Trace event checklist per matrix row | Align with `fbbd9bfc` |

**Risiko:** 0 (read-only)

---

## Phase 2 — Position Authority & REST semantics (minimal code, fail-closed)

**Scope:** Nur Interpretation — **keine** Strategieänderung.

1. Wrapper `hlm_position_authority_v1.py` (thin): ruft `reconcile_positions` + `normalize` + optional session proof; liefert `CONFIRMED_* | READ_FAILED | …`
2. `fetch_positions` / `reconcile_positions` **Outcome** dokumentieren: bei Transport-Fehler `ok=False` oder `positions_source=rest_failed` (verhalten fail-closed, **separate** Freigabe nötig)
3. `process_rehedge_coordination_tick_v1`: Cancel nur nach Authority (gleiche API wie P1HF-H)
4. Tests: erweitern `test_hlm_execution_trace_root_cause_v1` + position confirmation tests

**Gate:** Kein Deploy ohne grünes Bundle + Trace-Repro REST failure chain.

---

## Phase 3 — State snapshot (session schema additive)

1. Additive Felder: `hlm_main_state`, `hlm_order_substates`, `trade_generation` (keine Breaking Changes)
2. `persist_lifecycle` / entry status **abgeleitet** aus Snapshot (dual-write period)
3. Single session writer helper — alle `save_real_session` durchlaufen Hook (pass-through zuerst)

**Gate:** Dual-write Vergleich in FULL Trace (old vs new snapshot).

---

## Phase 4 — Coordinator (orchestriert, ersetzt keine Executor-Logik)

1. `hlm_trade_coordinator_v1` — rein: `(session, event) -> list[AuthorizedIntent]`
2. `process_p1hfg_tick` ruft Coordinator vor Writes
3. Worker ledger apply: Coordinator flag `accounting_frozen` bei UNKNOWN

**Gate:** Shadow mode — Coordinator entscheidet parallel, Writes noch von Alt-Logik (log only).

---

## Phase 5 — Enforcement

1. Writes blockiert wenn Coordinator nicht autorisiert (feature flag)
2. Remove direkte Lifecycle-Mutation außerhalb Coordinator
3. Deprecate accounting-only cancel paths

**Gate:** E2E harness + live audit checklist; Production Rollout separat.

---

## Branch-Strategie

| Branch | Inhalt |
|--------|--------|
| `main` / production | `8b932585` |
| `feature/hlm-full-e2e-debug-trace` | Trace only (`fbbd9bfc`) |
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

1. Ein Trace pro Trade rekonstruiert: Main State + Substates + Evidence
2. REST outage → kein silent CONFIRMED_FLAT
3. Fast match vs accounting divergent → sichtbar in Matrix-Spalte „Failure“
4. 260+ Regression tests + keine ungeplanten Exchange-Writes in CI
5. Strategie-Parameter unverändert

---

## Explizit nicht in Migration

- Neue Order Engine
- Chart/Pools/Indikator-Änderungen
- Merge nicht deployter Cancel-Evidence ohne Product-Freigabe
- Production Restart/Deploy in P1–P3