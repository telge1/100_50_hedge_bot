# HLM Close Rest Trading Box authority + persistent line — deployment candidate

**Immutable candidate:** `ebcc6592c9ed2f96486b082dcd5ca76e7da30f07`

**Parent DLC baseline:** `HLM_DIRECT_LINE_COMMIT_PERSONALLY_VERIFIED_20261213` → `e6e32f6ee31651f9710e9990316299bdabe7f054`

## Scope

- Trading Box: explicit `planned_long_qty` + `close_rest_offset_pct` (no implicit `-0.3`); START commits operator fields; `validate_close_rest_operator_config` gates `ready_for_start` only (hedge auto-placement ticks unchanged).
- Persistent Close Rest line after Partial TP; Trading Box **CLOSE REST 25%** card; deferred draggable overlay; manual drag submit/amend via `hlm_live_close_rest_manual_drag_v1.py`.

## Focused tests (2026-12-13)

```text
60 passed — close_rest deferred/offset/automatic + DLC p1/p1b/p1c + exit coordination g
```

## Frontend cache

- `hlm_hedge_manager_v1.js?v=hlm-close-rest-trading-box-persistent-line-20261213`

## Verification gaps

- Production browser REAL drag/amend not executed in this checkpoint.
- Byte-deploy not performed (DISARMED dev candidate only).

## Manifest

- `deploy_runtime_cumulative.sha256` (16 runtime paths + DLC sync trio hashes at HEAD pre-commit)