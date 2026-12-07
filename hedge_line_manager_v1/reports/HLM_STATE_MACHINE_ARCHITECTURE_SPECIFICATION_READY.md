# HLM_STATE_MACHINE_ARCHITECTURE_SPECIFICATION_READY

**Phase:** READ-ONLY Architecture & Design **P1C Final Strategy Clarified**  
**Zielstatus:** `HLM_STATE_MACHINE_SPECIFICATION_P1C_FINAL_STRATEGY_CLARIFIED`  
**Datum:** 2026-03-27 (P1C update)  
**Architecture baseline:** `d127ca03` (P1B)  
**Production-Basis:** `8b932585`  
**Trace-Candidate:** `fbbd9bfc` (separater Branch, nicht Production)

**Implementation approval:** **NOT YET GRANTED** — Architecture direction accepted.

---

## Zielstatus

| Kriterium | Status |
|-----------|--------|
| P1B corrections (semantics, authority, ACK/fill, …) | ✅ `d127ca03` |
| Operator-confirmed Re-Hedge flow (500 DOGE, RH in S6) | ✅ Spec §4.2, Matrix §A/B |
| Flat types: LONG / SHORT / ALL → S10 | ✅ Spec §5.2a, §10, Matrix §G |
| Hedge partial: S4 until target full | ✅ Spec §2, Matrix §A/G |
| Exit: Sell idx=1 only for long exit | ✅ Spec §3, Matrix §A |
| S10 guards (no S0/S1; TP visible with RH preplace) | ✅ Matrix §G |
| Funktionale Codeänderungen | ❌ Keine (P1C) |
| Exchange-Writes / Deploy / Restart | ❌ Keine |

---

## P1C Änderungen (gezielt)

1. **Re-Hedge:** Nach TP bind → RH sofort in **S6**; CR nach vollem TP; CR-first → RH amend 125→250; RH-first → CR cancel. Keine offene RH-Preplacement-Entscheidung.
2. **Flat:** `LONG_CONFIRMED_FLAT`, `SHORT_CONFIRMED_FLAT`, `ALL_POSITIONS_CONFIRMED_FLAT`; S10 nur letzteres.
3. **Offen (nur):** Partial Entry hedge timing; Partial-TP bei Initial-Hedge Partial Fill.

---

## Deliverables (Pfade)

| Dokument |
|----------|
| [HLM_CURRENT_ARCHITECTURE.md](./HLM_CURRENT_ARCHITECTURE.md) |
| [HLM_STATE_MACHINE_SPECIFICATION.md](./HLM_STATE_MACHINE_SPECIFICATION.md) |
| [HLM_STATE_TRANSITION_MATRIX.md](./HLM_STATE_TRANSITION_MATRIX.md) |
| [HLM_ORDER_FUNCTION_MAPPING.md](./HLM_ORDER_FUNCTION_MAPPING.md) |
| [HLM_INCREMENTAL_MIGRATION_PLAN.md](./HLM_INCREMENTAL_MIGRATION_PLAN.md) |

---

## Nächster Schritt (nach Implementierungsfreigabe)

Phase 2 gemäß `HLM_INCREMENTAL_MIGRATION_PLAN.md` — Position Authority Wrapper, ohne Strategieänderung.