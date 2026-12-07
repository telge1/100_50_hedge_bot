# HLM_P6_INTEGRATED_STATE_MACHINE_ACCEPTANCE_VERIFIED

**Zielstatus:** `HLM_P6_INTEGRATED_STATE_MACHINE_ACCEPTANCE_VERIFIED`  
**Branch:** `feature/hlm-state-machine-p6`  
**Basis:** `01c1a286` (P5 enforcement candidate)  
**Implementation anchor:** `3469f1b0` (P5 coordinator enforcement)  
**Regression:** **381 passed**, 13 deselected (375 baseline + 6 P6)  
**Production deploy / restart:** Nicht Teil dieses Checkpoints (Operator separat)

---

## P6 Lückenschluss — Enforcement & Intent

| Thema | Umsetzung |
|-------|-----------|
| Long Entry | `real_session.start` → Coordinator `MAIN_LONG_OPEN` vor `submit_prepared_order`; Entry-Limit-Amend → `ENTRY_LIMIT_AMEND` |
| Chart Trigger Amends | `ORDER_TRIGGER_AMEND` in `native_partial_tp_trigger_amend`, `native_hedge_trigger_amend` |
| Pending Intent | `mutate_real_session` atomische Reservation; `HlmPendingIntentPersistError` / `HlmPendingIntentConflictError` bei Enforcement |
| Kein Silent Fail | Persist-Fehler blockieren Autorisierung; Finalize wirft bei Enforcement bei Patch-Fehler |
| Konkurrenz | Unbekannte / fremde `action_id` werden nicht überschrieben |
| Finalize | `action_id`-gebunden via `pending_intent_action_id` |
| S1/S0 Entry | `MAIN_LONG_OPEN` wenn vorbereitet und kein Entry-ACK inflight |
| Coordinator Version | `p6_acceptance_v1` |

Feature Flag unverändert: `HLM_TRADE_COORDINATOR_ENFORCEMENT` (Default `0`).

---

## Kontrollierte Write-Pfade (vollständige P6-Liste)

P5-Pfade plus:

- `MAIN_LONG_OPEN` — `hlm_live_real_session_v1` (REAL Start)
- `ENTRY_LIMIT_AMEND` — `execute_main_entry_limit_amend`
- `ORDER_TRIGGER_AMEND` — native partial-TP / hedge trigger amend

Alle mit `pending_intent` staging (wenn Enforcement `1`) und action_id-Finalize.

---

## Isolierter E2E (`test_hlm_p6_integrated_state_machine_e2e_v1.py`)

| Test | Nachweis |
|------|----------|
| Intent persist stale | 0 Autorisierung bei `HlmSessionRevisionStaleError` |
| Unknown pending | Kein Overwrite → `HlmPendingIntentConflictError` |
| Pending entry | Kein zweites `MAIN_LONG_OPEN`; `ENTRY_LIMIT_AMEND` erlaubt |
| Long aktiv | Kein `OPENING_HEDGE_CANCEL` in S5 |
| Productive chain | `process_p1hfg_tick` TP + Re-Hedge; S8 Cycle via Coordination; Shadow `p6_acceptance_v1` |
| Chart amend gate | `ORDER_TRIGGER_AMEND` autorisiert bei aktiver Session |

FULL Trace: bestehende `trade_coordinator_shadow` / Session-Persist-Events (kein neues Trace-Schema).

---

## Fehlerfälle (abgedeckt in P5+P6)

Stale Intent → block; Unknown Intent → conflict; Duplicate Open/Cancel-Policy; Coordinator denied → 0 Writes auf Test-Mocks; Session-Revision über `persist_real_session_patch` im Chain-Test.

---

## Legacy vereinfacht / verbleibend

**Reduziert:** Silent `except` auf Intent-Persist (P5) entfernt unter Enforcement.

**Verbleibend:** Worker-Bridge Exit-Sync / Deferred-Hedge außerhalb Coordinator (bewusst); Defense-in-Depth Lifecycle-Blocker bei Enforcement `0`.

---

## Netto-Änderungen

Siehe Commit — Coordinator-Intent-Hardening, Entry/Amend-Gates, P6 E2E-Tests, Bundle-Eintrag.

---

## Commit

**`2155a17a`** — `feature/hlm-state-machine-p6`