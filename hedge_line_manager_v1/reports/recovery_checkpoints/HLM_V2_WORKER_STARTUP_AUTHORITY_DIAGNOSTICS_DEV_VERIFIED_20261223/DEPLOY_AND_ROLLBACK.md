# Worker startup-authority diagnostics — deploy and rollback (3 files)

**Candidate marker:** `HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_DEV_VERIFIED_20261223`  
**Diagnostics only** — no guard, trading, or persist behavior changes.  
**Production activation:** separate explicit operator approval (`READY_FOR_OPERATOR_PRODUCTION_DEPLOYMENT_APPROVAL`).

## Pre-deploy verification (read-only)

Confirm **current production disk** (or served tree) still matches **TG52 full-runtime baseline** `23353e0e` for all three paths before overwriting:

| Path | TG52 `full_executable_production_runtime.sha256` hash |
|------|------------------------------------------------------|
| `src/hlm/reconciliation/post_fill_reconcile.py` | `133b9f3a7d8e5e6be7e20811a3a29bbc002929567a7a73b3b6577ef67a1dbef8` |
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | `a6e7fc4386f59d42246f554269b1d7a39a25f888ddbac157bde24bd3a3f8dce9` |
| `dashboard/research_charts/hlm_execution_trace_v1.py` | `683a9321b63b49d39ad454acb4ece107399b577b304e4042916cd4a83bf337f4` |

From repo root:

```bash
sha256sum -c hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223/manifests/full_executable_production_runtime.sha256 --ignore-missing 2>/dev/null | grep -E 'post_fill_reconcile|hlm_live_real_worker_bridge|hlm_execution_trace_v1\.py'
```

Or compare three paths directly with `sha256sum` against the table above.

## Byte deploy (operator window only)

1. Unique **deployment recovery tag** on production git ref (do not move `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_FULL_RUNTIME_20261223` or `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223`).
2. Copy **only** the three files from the DEV_VERIFIED commit checkout (strict manifest):

```bash
MANIFEST=hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_DEV_VERIFIED_20261223/manifests/worker_startup_authority_diagnostics_runtime.sha256
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
git show HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_DEV_VERIFIED_20261223:src/hlm/reconciliation/post_fill_reconcile.py > src/hlm/reconciliation/post_fill_reconcile.py
git show HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_DEV_VERIFIED_20261223:dashboard/research_charts/hlm_live_real_worker_bridge_v1.py > dashboard/research_charts/hlm_live_real_worker_bridge_v1.py
git show HLM_V2_WORKER_STARTUP_AUTHORITY_DIAGNOSTICS_DEV_VERIFIED_20261223:dashboard/research_charts/hlm_execution_trace_v1.py > dashboard/research_charts/hlm_execution_trace_v1.py
sha256sum -c "$MANIFEST"
```

3. Restart production dashboard **only** when operator authorizes: `systemctl --user restart dashboard.service` (full env per `DASHBOARD_RESTART.md`).

**Do not** include tests, reports, or other paths in the same deploy unless separately approved.

## Trace mode for next live measurement

- **Requirement:** `HLM_EXECUTION_TRACE_MODE=FULL` for complete capture of `worker_tick_outcome`, `ws_ingest_only_complete`, and enriched `post_fill_rest_reconcile_started` on the next TG measurement window.
- Production :3000 was observed at **FULL** during final QA (2026-12-23); if lowered to STANDARD, WS-ingest-only ticks lose `ws_ingest_only_complete` diagnostics (DEBUG-only event); full worker ticks still emit `worker_tick_outcome` under STANDARD.

## Rollback

Restore the three TG52 baseline bytes (table above) from tag `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_FULL_RUNTIME_20261223` → commit `23353e0e`, or pre-recovery tag `recovery-pre-hlm-v2-worker-startup-authority-diagnostics-23353e0e-20261223T1050Z`:

```bash
git checkout HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_FULL_RUNTIME_20261223 -- \
  src/hlm/reconciliation/post_fill_reconcile.py \
  dashboard/research_charts/hlm_live_real_worker_bridge_v1.py \
  dashboard/research_charts/hlm_execution_trace_v1.py
```

Verify rollback hashes match the TG52 table, then operator-authorized restart if needed.