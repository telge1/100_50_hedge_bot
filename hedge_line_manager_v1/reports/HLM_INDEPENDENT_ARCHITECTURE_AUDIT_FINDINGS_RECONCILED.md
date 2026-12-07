# HLM_INDEPENDENT_ARCHITECTURE_AUDIT_FINDINGS_RECONCILED

**Reference baseline (production):** `8b932585`  
**Trace branch:** `feature/hlm-full-e2e-debug-trace`  
**Method:** Independent GitHub architecture audit + passive trace coverage mapping (no proven incident root cause claimed).

## Finding 1 — REST failure → apparent flat

**Code (baseline):** `order_manager._get` may return `None`; `fetch_positions` → `[]`; `HlmLiveRealExecutor.reconcile_positions` → `ok=True`; normalize may yield `long_qty=0`.

**Trace reconciliation (passive):**
- `bybit_transport` — HTTP status, raw body preview, Bybit `retCode`/`retMsg`, exceptions
- `bybit_method_return` — `_get`/`_post` return is `None`
- `fetch_positions_return`, `positions_rest_chain`
- `reconcile_positions_outcome`, `positions_normalize`
- Test: `test_hlm_execution_trace_root_cause_v1.py::test_rest_none_empty_ok_true_flat_normalize_chain`

**Incident g26/g29:** Historical logs must show this chain; trace enables reconstruction — **not** proof that this caused g26/g29 without dated evidence.

## Finding 2 — Separate WS processing paths

**Code:** Fast entry matching (`hlm_live_ws_entry_fill_v1`) vs worker accounting (`hlm_worker_engine_v1`, `hlm_execution_merge_v1`).

**Trace:**
- `ws_entry_match` — order-id fallback, verdict, quarantine
- `ws_merge_status` — `pending_full`, `duplicate`, `ignored`
- `ws_ownership_verdict`, `accounting_apply` — ledger before/after
- RAW at `enqueue_ws_message` (receive) + worker engine ingest (accounting path)
- Test: `test_fast_entry_accepts_order_id_fallback_worker_rejects_missing_link`

**g26/g29:** Compare `ws_entry_match` exec ids vs `accounting_apply` for same `exec_id` — divergence is observable, not automatically causal.

## Finding 3 — Periodic worker zero defaults

**Code:** `promoted_long_qty` resets to `0`; bridge hints only when `long_qty > 0`.

**Trace:** `worker_position_probe` — promoted qty, probe result, `confirmed_long_qty`, `worker_position_long_hint`.

## Finding 4 — Additional cancel path

**Code:** `hlm_live_rehedge_coordination_v1` — `long_qty` from accounting only → `execute_open_hedge_cancel_batch`.

**Trace:** `cancel_path` with `path_id=rehedge_coordination_accounting_long_zero` vs `p1hfh_hedge_execution`.

## Finding 5 — Session persistence

**Code:** `save_real_session` full-document write.

**Trace:** `session_saved` — before/after snapshots, `stale_overwrite_risk` when `previous.updated_at > new.updated_at`. No incident demonstrated.

## Status

Findings integrated into ORIGINAL LONG ZERO root-cause investigation via FULL/STANDARD trace events only. Trading behavior unchanged on trace branch.