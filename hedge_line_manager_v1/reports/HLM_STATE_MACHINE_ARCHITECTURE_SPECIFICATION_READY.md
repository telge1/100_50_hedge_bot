# HLM_STATE_MACHINE_ARCHITECTURE_SPECIFICATION_READY

**Phase:** READ-ONLY Architecture & Design **P1B Review Corrected**  
**Zielstatus:** `HLM_STATE_MACHINE_SPECIFICATION_P1B_REVIEW_CORRECTED`  
**Datum:** 2026-03-27 (P1B update)  
**Architecture checkpoint (pre-P1B):** `fbfeeb8e`  
**Production-Basis:** `8b932585`  
**Trace-Candidate:** `fbbd9bfc` (separater Branch, nicht Production)

**Implementation approval:** **NOT YET GRANTED** — Architecture direction accepted; docs corrected per independent review.

---

## Zielstatus

| Kriterium | Status |
|-----------|--------|
| Fixed Cycle Analyse | ✅ `HLM_CURRENT_ARCHITECTURE.md` §3 |
| HLM Vollinventar | ✅ `HLM_CURRENT_ARCHITECTURE.md` §2–§6 |
| State Machine Spec (S0–S10 + Order substates) | ✅ P1B `HLM_STATE_MACHINE_SPECIFICATION.md` |
| Binding order semantics (6 actions + WS) | ✅ Spec §3 + Mapping §0 |
| ACK / Partial / Full Fill separation | ✅ Spec §4, Matrix §A/C |
| Position Authority vs Coordinator | ✅ Spec §5, Mapping §7, Matrix §F |
| No `accounting_frozen` / ledger block | ✅ Spec §6, Migration Phase 4 |
| Entry partial fill + cancel rest | ✅ Spec §7, Matrix §A/D |
| TP / CR / RH event-order matrix | ✅ Matrix §B |
| Session `state_revision` + `action_id` | ✅ Spec §9, Matrix §E |
| Transition template (full columns) | ✅ Matrix header + §A |
| Migrationsplan (260+ baseline, shadow coordinator) | ✅ `HLM_INCREMENTAL_MIGRATION_PLAN.md` |
| Funktionale Codeänderungen | ❌ Keine (P1B) |
| Neue Runtime-Module | ❌ Keine (P1B) |
| Exchange-Writes / Deploy / Restart | ❌ Keine |

---

## P1B Review Corrections (summary)

1. **Order-Semantik:** `WS_TP_FILL` = **Buy, positionIdx=2** (hedge partial close); six actions documented with Ist payload fields.
2. **Fill vs ACK:** S7 only after full partial-TP target; `first_tp_done` Ist misuse documented; Close Rest gated on fill evidence.
3. **Position Authority:** Facts only; one cancel-on-flat evidence; no accounting=0 flat; missed-WS recovery.
4. **Accounting:** Process confirmed fills always; SM blocks writes only.
5. **Parallel substates + pending ops:** Main state derivation §Matrix G; no dominant-phase write auth.
6. **Over-hedge RH preplacement:** Documented; no auto correction without operator.

---

## Deliverables (Pfade)

| Dokument |
|----------|
| [HLM_CURRENT_ARCHITECTURE.md](./HLM_CURRENT_ARCHITECTURE.md) |
| [HLM_STATE_MACHINE_SPECIFICATION.md](./HLM_STATE_MACHINE_SPECIFICATION.md) |
| [HLM_STATE_TRANSITION_MATRIX.md](./HLM_STATE_TRANSITION_MATRIX.md) |
| [HLM_ORDER_FUNCTION_MAPPING.md](./HLM_ORDER_FUNCTION_MAPPING.md) |
| [HLM_INCREMENTAL_MIGRATION_PLAN.md](./HLM_INCREMENTAL_MIGRATION_PLAN.md) |

Verwandt (bereits auf Trace-Branch):

- `HLM_INDEPENDENT_ARCHITECTURE_AUDIT_FINDINGS_RECONCILED.md`
- `HLM_ROOT_CAUSE_DEBUG_TRACE_DEPLOYMENT_CANDIDATE_READY.md`

---

## Review-Hinweise

1. **S0–S10** bleiben Fahrplan; Write-Auth aus **Order-Substate + Pending Operation + Evidence** (P1B).
2. **Offene Strategieentscheidungen** sind in Matrix §B gelistet — nicht in SM erfunden.
3. **g26/g29 Root Cause** bleibt evidence-basiert über Trace `fbbd9bfc`.
4. Cancel-Evidence-Kandidaten **nicht** in diesen Branch gemischt.

---

## Nächster Schritt (nach Implementierungsfreigabe)

Phase 2 `feature/hlm-state-machine-p2` gemäß Migration Plan — Position Authority Wrapper, weiterhin ohne Strategieänderung.