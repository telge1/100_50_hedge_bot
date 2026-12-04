# HLM Hedge Development — Open Prerequisites (not implemented)

**Status:** planning only — **no code in P1HE-GM**  
**Context:** Entry lifecycle frozen per `HLM_ENTRY_LIFECYCLE_FREEZE.md`. Items below are **required before** full hedge automation beyond entry limit lifecycle.

## 1. Fast fill recognition

- Detect partial/full fills on entry and hedge legs without blocking the entry hot path.
- Reconcile fill state with session `order_map` and position snapshots.
- **Not implemented** in `757911fd`.

## 2. Fast Execution Listener integration

- Wire existing fast execution listener into LIVE REAL session updates (WS or push path).
- Reduce reliance on REST polling for post-entry state.
- **Not integrated** for HLM entry lifecycle in production.

## 3. Browser-independent worker

- Execution / hedge steps that survive browser tab close (durable worker or service).
- Clear handoff from browser-prepared entry to worker-owned hedge phases.
- **Not deployed** on production :3000.

## 4. Initial hedge open (50%)

- Open opposing hedge at **50%** of defined hedge size after entry fill rules.
- Policy, sizing, and exchange params TBD.
- **Not implemented.**

## 5. Close 25%

- Partial hedge reduction tranche (**25%**).
- **Not implemented.**

## 6. Close rest

- Close remaining hedge exposure per strategy exit.
- **Not implemented.**

## 7. Re-hedge

- Re-establish hedge after partial close or regime change.
- **Not implemented.**

## Dependencies

| Prerequisite | Depends on |
|--------------|------------|
| 50% open | Fill recognition, worker, frozen entry create/amend/cancel |
| 25% / rest close | Position + hedge leg tracking, listener |
| Re-hedge | Prior close paths + guard/session model |

## Explicit non-goals (this document)

- Changing frozen entry paths without defect proof.  
- Live exchange writes from Cursor agents (`HLM_FORBID_LIVE_EXCHANGE_WRITES=1`).