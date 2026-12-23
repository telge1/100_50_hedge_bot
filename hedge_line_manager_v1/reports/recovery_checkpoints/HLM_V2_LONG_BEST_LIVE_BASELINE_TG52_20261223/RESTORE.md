# RESTORE — HLM_V2_LONG_BEST_LIVE_BASELINE_TG52 (full runtime)

## Authority tags

| Tag | Role |
|-----|------|
| `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223` | Hybrid HLM checkpoint (287 modules + f35 supplements) |
| `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_FULL_RUNTIME_20261223` | **Full executable production source** incl. bec3a1b3 residual + template-linked chart JS |

**Branch:** `recovery/hlm-v2-long-best-live-baseline-20261223`

**Operator gates (mandatory):** exchange flat · no open orders · no active session · **DISARMED** · pre-restore byte backup of current production tree · explicit production authorization. **Do not** auto-restore.

## Full runtime restore (DISARMED)

1. Record current production SHA manifests (`pre_restore_runtime.sha256`) from live disk.
2. Disable REAL: rename `zzzz-hlm-v2-real-activation.conf` per prior checkpoints; `systemctl --user daemon-reload`.
3. Fetch tags:
   ```bash
   git fetch origin tag HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_FULL_RUNTIME_20261223
   ```
4. Restore **entire verified executable tree** from tag (not only the 7-path byte-deploy subset):
   ```bash
   git checkout HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_FULL_RUNTIME_20261223 -- \
     src/hlm \
     dashboard/research_charts \
     dashboard/static/js/research \
     dashboard/app.py \
     dashboard/templates/research_charts.html \
     dashboard/templates/partials/nav.html \
     dashboard/static/research_trp/pane.html
   ```
5. Verify (native `sha256sum -c`, run from repository root):
   ```bash
   sha256sum -c hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223/manifests/full_executable_production_runtime.sha256
   sha256sum -c hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223/manifests/cumulative_byte_deploy_authority.sha256
   ```
6. `systemctl --user restart dashboard.service` only after operator deploy approval (`DASHBOARD_RESTART.md`).
7. Post-restart: health 200 · served `research_charts.js` / `hlm_hedge_manager_v1.js` hashes · REAL flags 0 until explicit re-arm.

## Manifests

| File | Paths | Format |
|------|-------|--------|
| `manifests/full_executable_production_runtime.sha256` | **773** executable sources | `hash␠␠path` (strict) |
| `manifests/cumulative_byte_deploy_authority.sha256` | 7 operator byte-deploy paths | strict |
| `manifests/served_javascript_inventory.sha256` | served :3000 audit (reference) | — |

See `RUNTIME_FILE_CLASSIFICATION.md` for excluded test JS and absent `dash_path_shim_v1.js` template reference.

## Session / ledger

Do **not** restore `runtime_state_local/` JSON onto a newer trade. Restore **source bytes only**; reconcile exchange separately before re-arm.

## Rollback

Re-apply `pre_restore_runtime.sha256` bytes or checkout prior tag `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223` / combined deploy manifests under `HLM_V2_COMBINED_PRODUCTION_DEPLOYMENT_DISARMED_20261223/`.