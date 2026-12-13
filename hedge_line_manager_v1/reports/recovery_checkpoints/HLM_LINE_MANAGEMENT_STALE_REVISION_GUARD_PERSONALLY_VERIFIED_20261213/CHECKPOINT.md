# HLM line management — personally verified after stale revision render guard (2026-12-13)

## Binding freeze status

**`HLM_LINE_MANAGEMENT_STALE_REVISION_GUARD_PERSONALLY_VERIFIED_20261213`**

**Immutable functional candidate (frozen — do not retag):** `263e6f3b7cd26bbc97dd46ae2a6146080d003e62`

**Scope:** Prepared-local **chart line dragging**, Trading Box price coherence, and stale-preview UI rejection on production **:3000** — **not** REAL execution.

## Preserved unrelated baselines (unchanged)

| Role | Ref |
|------|-----|
| Direct Line Commit personal freeze (DLC core bytes) | `HLM_DIRECT_LINE_COMMIT_PERSONALLY_VERIFIED_20261213` → `e6e32f6e` |
| REAL functional baseline (frozen) | `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` → `0bc51292` |
| Pool runtime freeze | `stable-pool-runtime-browser-verified-20261202` |

## Production runtime at personal verify

| Field | Value |
|-------|--------|
| Functional candidate (stale guard + cumulative lineage) | `263e6f3b7cd26bbc97dd46ae2a6146080d003e62` |
| Production MainPID | **1164514** (unchanged through static deploys; no restart for stale guard) |
| Symbol | DOGEUSDT (`hlm-dogeusdt-baee881d-live`) |

### Cumulative line-management lineage (deploy sequence)

| Layer | Deploy checkpoint / tag | Candidate / note |
|-------|---------------------------|------------------|
| Direct Line Commit (Python P1 surface + coordinator) | `HLM_DIRECT_LINE_COMMIT_PERSONALLY_VERIFIED_20261213` | `e6e32f6e` — 10 DLC Python modules unchanged on disk vs that freeze |
| Close Rest Trading Box integration | `HLM_CLOSE_REST_TRADING_BOX_PERSISTENT_LINE_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | Close Rest stack + `hlm_live_service_v1.py` / `hlm_live_setup_reset_state_v1.py` on production |
| RESET epoch prepared-local drag | `HLM_CLOSE_REST_DRAG_EPOCH_FIX_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | `82f5c515` — `research_charts.js` + prior `hlm_hedge_manager_v1.js` / template epoch |
| Stale revision render guard | `HLM_STALE_REVISION_RENDER_GUARD_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | `263e6f3b` — `hlm_hedge_manager_v1.js` early-return + HLM cache token |

### Runtime SHA256 manifests

| Manifest | Content |
|----------|---------|
| `deploy_runtime_production_cumulative_lineage.sha256` | **24 paths** — 21 Python + `hlm_hedge_manager_v1.js` + `research_charts.js` + `research_charts.html` on production disk |
| `protected_pool_runtime.sha256` | Frozen pool load modules (`pd1_exact_origin_density_research_v1.js`, `mc_load_diag_v1.js`) |

On-disk recoverable backups: `production_runtime_backup/` (full copy of all manifest paths).

Static cache tokens at verify:

- `hlm_hedge_manager_v1.js?v=hlm-stale-revision-render-guard-20261213`
- `research_charts.js?v=hlm-close-rest-drag-epoch-fix-20261213`

## Personal operator verification

Evidence: `evidence/personal_browser_verification_operator_20261213.json`

Operator confirmed (browser, after stale revision render guard deploy):

- Chart line dragging works correctly.
- Trading Box / chart price coherence during drag (no stale-revision UI regression).
- Session used new HLM cache bust token.

**Persisted preview at freeze** (copy: `evidence/persisted_state/DOGEUSDT_hlm-dogeusdt-baee881d-live_preview.json`):

| Field | Value |
|-------|--------|
| revision | **14** |
| preview_id | `hlm-prev-c5f825ebc399f94d` |

Configured trigger prices (exchange, from persisted preview):

| Line | Price |
|------|-------|
| Hedge Open | **0.0479** |
| Partial TP (close 25) | **0.04784** |
| Re-Hedge | **0.0478** |
| Close Rest offset % | **-0.3** |

## Automated regression (at freeze)

`evidence/focused_automated_regression_at_freeze.txt`

Includes stale-render Node guard, PLMA queue VM, safe-reset lifecycle, and PLMA frontend/node tests.

## Outstanding — not part of this freeze

| Topic | Document |
|-------|----------|
| 4 PLMA pytest failures (backend epoch + RC contract) | `evidence/plma_pytest_outstanding_failures_20261213.txt` |
| REAL execution verification | `evidence/real_execution_verification_outstanding_20261213.txt` — **not claimed** |

## DISARMED production gates

`evidence/flat_preflight_at_personal_verify.json` — flat positions, zero open orders, no REAL session at snapshot time.

## Recovery procedure

1. Confirm exchange flat and DISARMED flags before any runtime restore.
2. Restore bytes from `production_runtime_backup/` and verify with `sha256sum -c deploy_runtime_production_cumulative_lineage.sha256` against production root.
3. Pool modules: verify `protected_pool_runtime.sha256` only — **do not change** pool paths without explicit pool task.
4. Production restart only via `systemctl --user restart dashboard.service` when required (not needed for static lineage restore).

## Regression guard (future line-management deploys)

```bash
./hedge_line_manager_v1/tools/hlm_canonical_production_byte_deploy_preflight_v1.sh \
  --candidate-sha 263e6f3b7cd26bbc97dd46ae2a6146080d003e62 \
  --authorized-sha 263e6f3b7cd26bbc97dd46ae2a6146080d003e62 \
  --checkpoint hedge_line_manager_v1/reports/recovery_checkpoints/HLM_LINE_MANAGEMENT_STALE_REVISION_GUARD_PERSONALLY_VERIFIED_20261213/CHECKPOINT.md \
  --manifest-sha256 hedge_line_manager_v1/reports/recovery_checkpoints/HLM_LINE_MANAGEMENT_STALE_REVISION_GUARD_PERSONALLY_VERIFIED_20261213/deploy_runtime_production_cumulative_lineage.sha256
```

## Lineage tags (reference)

| Tag | Role |
|-----|------|
| `HLM_STALE_REVISION_RENDER_GUARD_DEPLOYED_DISARMED_FOR_PERSONAL_BROWSER_TEST_20261213` | DISARMED static deploy authorization |
| **`HLM_LINE_MANAGEMENT_STALE_REVISION_GUARD_PERSONALLY_VERIFIED_20261213`** | **This personal verify freeze** (`263e6f3b`) |