# HLM V1 P6-WS-4 — Authoritative flat reconciliation

## tg18 class defect

Flat prefetch snapshot `0/0/0` authorized retirement while Position Authority held active LONG 500 and owned hedge remained — **fixed** by authority-gated `assess_flat_release_eligibility`, owned-order terminal checks, and worker-tick flat reconcile **after** WS/accounting refresh.

## Rules (summary)

- Physical legs idx 1/2 resolved via Position Authority; explicit zero only when `CONFIRMED_FLAT`.
- Stale zero REST vs active authority → block (`stale_flat_snapshot_conflicts_with_authority` / `position_authority_*_active`).
- Ledger zero is not exchange-flat proof (`accounting_exposure_conflict`).
- Owned non-terminal orders (e.g. Untriggered hedge) block when REST open-order list is incomplete.
- Atomic revalidation + trade_generation guard immediately before release.
- Bridge defers flat reconcile until after WS queue ingest.

## SHORT contract

Same `hlm_live_flat_position_reconcile_v1` + `resolve_direction_ws_contract`; no SHORT-only retirement path.

## Tests

`test_hlm_p6_ws4_authoritative_flat_reconcile_v1.py` + P1HE-C + P6-WS-1/2/3 regressions.