# HLM V2 P5C.1 — DashboardReadonlyRestTransport positions bundle contract (DEV verified)

**Baseline:** `118d6af4`  
**Recovery pre-change tag:** `recovery-pre-hlm-p5c1-rest-adapter-contract-20261221T1715Z`  
**Scope:** Adapter validates readonly `long`/`short` bundle via `normalize_reconcile_positions_bundle` before transport envelope; no canonical parser change.

## Root cause

After payload-shape fix, filtering non-dict legs and defaulting missing `long`/`short` to `[]` allowed `ok=True` bundles with incomplete data to parse as `confirmed_flat`.

## Verification

| Check | Result |
|-------|--------|
| `test_hlm_p5c1_dashboard_readonly_rest_transport_positions_v1.py` | 8 PASS |
| Mandatory 115-test regression (worker OFF) + P5C.1 | **123 PASS** (local `battery_run.log`, gitignored) |

Independent operator verification required before next phase. No deploy or REAL activation.

## Rollback

`git checkout recovery-pre-hlm-p5c1-rest-adapter-contract-20261221T1715Z`