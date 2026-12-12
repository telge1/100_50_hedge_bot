# Cross-Lock shared execution identity accounting (2026-12-12)

**Parent runtime baseline:** `49569960`  
**Pre-change tag:** `recovery-pre-hlm-cross-lock-shared-exec-accounting-20261212T1305Z` → `49569960`

## Problem

Bybit Cross-Lock pass-through emits **one `execId`** on **two** physical rows (`orderId` differs). Legacy external recovery deduped on `execId` alone, so the second leg was skipped while the first remained on the ledger (production: SHORT leg applied, LONG leg missing → ledger **125 / 0**).

## Correction (narrow)

Module: `dashboard/research_charts/hlm_worker_external_position_closure_v1.py`

- **Exchange exec identity** unchanged in audit fields (`exchange_exec_id` / REST `execId`).
- **Ledger application identity** for Cross-Lock legs: `{execId}#xl#{orderId}:{positionIdx}`.
- **Legacy compatibility:** existing production SHORT leg kept `execution_id == execId` — recognized via `external_physical_leg_applied`.
- **Fees:** incremental Cross-Lock leg books **0** fee when an identical `execFee` was already booked on a sibling leg of the same `execId` (echoed pass-through fee, not double-counted).
- **Ordinary** external rows: still dedupe on `execId` only.
- **Persistence:** `merge_operator_attributed_external_closures` + `persist_external_closure_session_evidence`; `recover_attributed_external_position_closures` persists session after applications.

## Production recovery procedure (post-deploy of this fix, disarmed)

1. Flags unchanged (`REAL_WRITES=0`, `PRIVATE_READ=1`, observe-only).
2. `merge_operator_attributed_external_closures(session, rows, operator=…)` — three verified tg20 rows (owned TP already on ledger; include missing Cross-Lock LONG attribution only if not yet applied).
3. `recover_attributed_external_position_closures` → expect **6** fills, ledger **0 / 0** (SHORT leg skipped as `physical_leg_complete`).
4. `recover_historical_session_retirement_operator` when assessments pass.
5. No manual JSON edits; no exchange writes.

## Verification

- `test_hlm_cross_lock_production_ledger_compat_v1.py` — actual **5-fill** production ledger → **6-fill** flat.
- `test_hlm_tg20_external_closure_historical_retirement_v1.py` — shared `execId` fixtures updated; **9 passed** focused.

## Deploy delta vs `49569960`

Single runtime file: `dashboard/research_charts/hlm_worker_external_position_closure_v1.py` (SHA256 at post-commit manifest).