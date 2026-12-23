# LONG best live baseline TG52 — evidence index (Git-safe)

**Tag:** `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223`  
**Runtime authority:** hybrid production disk @ 2026-12-23 (TG51 live trade observed; session retired to **TG52**)

## DEV_VERIFIED / deployment checkpoints (repository)

| Checkpoint | Role |
|------------|------|
| `HLM_V2_COMBINED_PRODUCTION_DEPLOYMENT_DISARMED_20261223/` | R1 `f35a099d` byte deploy + supplements |
| `HLM_V2_TG50_FUNCTIONAL_FIX_DEV_VERIFIED_20261223/` | TG50 trio `e3e64f03` DEV_VERIFIED |
| `HLM_V2_TG50_PRODUCTION_RUNTIME_RECONCILIATION_20261223/` | Mixed-runtime reconcile |
| `HLM_V2_TG50_PRODUCTION_REAL_REARM_20261223/` | REAL armed, manual START ready |
| `HLM_V1_CUMULATIVE_PRODUCTION_DEPLOY_DISARMED_20261212/deploy_file_list.txt` | Historical 30-path cumulative list |

## RCA / live observation (repository)

| Path | Role |
|------|------|
| `hedge_line_manager_v1/reports/log_audit_TG50_20261223/` | TG50 plan, DEV finalization, harness STOP |
| `hedge_line_manager_v1/reports/log_audit_TG52_20261223/00_TG52_COMPLETE_LIVE_RCA_REPORT.md` | TG51 live trade + TG52 idle RCA |

## Runtime manifests (this checkpoint)

| File | Role |
|------|------|
| `manifests/full_hlm_runtime_production_disk.sha256` | **287** `hlm_*` modules + 2 chart JS (production disk) |
| `manifests/cumulative_byte_deploy_authority.sha256` | Operator **7-path** byte-deploy authority |
| `manifests/served_javascript_inventory.sha256` | :3000 served JS (inventory only) |

## Local-only (not in Git)

| Path | Role |
|------|------|
| `runtime_state_local/` | Sanitized `runtime_state_summary.json`, MainPID `HLM_*` flags, systemd drop-in snapshot |

## Functional tests (references)

TG50: Node suites + pytest documented in `05_TG50_FUNCTIONAL_FIX_DEV_VERIFIED_FINALIZATION.md`. Browser E2E **not** complete.