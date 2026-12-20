# HLM V2 TG28-A — reconcile position classification correction

**Baseline:** `754021e1` (production TG28 RCA)  
**Mode:** CONTROLLED — dev verification only (no production deploy)

## Root cause (proven)

`HlmLiveRealExecutor.reconcile_positions` passed production `fetch_positions_read_result` **list** rows through unchanged. Trace counted `long_row_count=len(list)` and `short_row_count=0`, while `_qtys_from_reconcile` only reads `{ok, long[], short[]}` bundles → **short_qty=0** → false `short_size_zero` on exit drag @ 13:06:03.751 UTC.

Position Authority already uses `normalize_reconcile_positions_bundle` (same parser as `hlm.positions.reconcile_normalize`).

## Correction

Always normalize fresh REST read via `normalize_reconcile_positions_bundle`; emit canonical `{ok, symbol, long[], short[]}` on success; fail closed on normalize errors (no fake flat).

## Evidence

See `VERIFICATION_EVIDENCE.txt` in this directory.