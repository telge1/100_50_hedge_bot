# TG30 accounting final integration verification (isolated DEV)

**Candidate:** `e794f95318d2a8b9ffeb5a95782fcd7059fb7287`  
**Verdict:** **PASS**  
**Date:** 2026-12-20  
**Mode:** Isolated DEV — no production, no REAL writes, no application code changes in this step.

## Lifecycle exercised (production code paths)

1. `reconcile_flat_position_lifecycle_session` — exchange **0/0**, worker ledger **500/250** → `FLAT_EXCHANGE_FLAT_ACCOUNTING_RECOVERY_PENDING`, **tg=30**, `ledger_residual_qty`.
2. `maybe_finalize_flat_accounting_recovery_at_worker_tick` — REST-shaped TG30 closes via `P5IncidentFakeOM` (production exec IDs/prices/fees) + **operator attributions** (no auto-foreign attribution).
3. `recover_attributed_external_position_closures` inside finalize → ledger **0/0**.
4. `_apply_flat_session_release` → `ENTRY_POSITION_FLAT_RECONCILED`, **tg=31**, `terminal_entry_records`, worker ledger retired (**0 fills on disk**).

Machine-readable: [FINAL_INTEGRATION_VERIFICATION_20261220.json](./FINAL_INTEGRATION_VERIFICATION_20261220.json)

## TG30 production exec IDs (all four present pre-retire)

| execId | Role |
|--------|------|
| `cd0492c8-0498-544a-b8c2-e31c78becb44` | Long entry 500 @ 0.04936 |
| `ad463f90-a023-58a6-91d5-a044f8d849be` | Hedge 250 @ 0.04945 |
| `f5c1d332-64d1-5bfe-8016-43b7ffb0cee8` | Short SL close 250 @ 0.04944 |
| `3befd6f9-543b-52a1-8e34-f7251b6ffe37` | Long CreateByClosing 500 @ 0.04938 |

## Economics (canonical worker ledger replay, not hand-cleared)

- **fees_paid:** `0.04075088` (sum of TG30 production fee refs)
- **realized_gross_pnl:** `0.01250000`
- **Dedupe:** repeat `recover_attributed_external_position_closures` → fill count unchanged (**4**)

## Run

```bash
cd dashboard && PYTHONPATH="../src:.:.." python3 \
  ../hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG30_ACCOUNTING_COMPLETION_20261220/run_tg30_final_integration_verify.py
```