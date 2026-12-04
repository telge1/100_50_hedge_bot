# HLM P1HFL-D — REAL hedge dispatch + position normalization

**Status:** `HLM_P1HFLD_REAL_HEDGE_DISPATCH_AND_POSITION_NORMALIZATION_PASS`  
**Includes:** P1HFL-C audit report, P1HFL-B UI (prior commit `b2e3c957`), dispatch fixes, monitor path correction.

## Fixes

1. **Priority WS promotion** — `hlm_autonomous_worker_v1.py`: authorized P1HFG hedge tick runs when `skip_heavy_lifecycle` (hedge-dispatch-only worker path; reuses promoted long qty probe).
2. **Position normalize** — `hlm_reconcile_positions_normalize_v1.py` + `hlm_hedge_execution_v1.py` fail-closed on unknown shapes.
3. **Nested setup lock** — `hlm_live_worker_queue_v1.py` uses `RLock` so hedge submit can run inside autonomous reconcile.
4. **`resolve_preview_line`** — optional kwargs + `submit_line_order` call fixed (blocked live hedge submit).
5. **Execution faults** — `hlm_worker_execution_fault_v1.py` + audit `execution_fault` events.
6. **Monitor** — `hlm_p1hfl_live_hedge_audit_monitor.sh` → `hlm_live_real_audit_v1/*_live_real_audit.jsonl`.

## Regression

`test_hlm_p1hfld_real_hedge_dispatch_v1.py` — E2E priority WS → P1HFG → CentralOrderOperations (fake `_post`), single hedge create g17 / 400 / 200 @ 0.05567.

Full bundle: **131 passed** (118 legacy + 13 P1HFL-D).