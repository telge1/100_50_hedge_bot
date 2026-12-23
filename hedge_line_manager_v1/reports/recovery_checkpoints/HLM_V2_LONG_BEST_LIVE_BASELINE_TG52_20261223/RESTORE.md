# RESTORE — HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223

## Authority

| Item | Value |
|------|--------|
| **Recovery tag** | `HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223` |
| **Recovery branch** | `recovery/hlm-v2-long-best-live-baseline-20261223` |
| **TG50 Git anchor** | `e3e64f033cc8ad69735f4301ee36dccba679684c` |
| **Supplement anchor** | `f35a099db510774a292ea005adab1f8a8f0f998c` (10 modules + `hlm_dashboard_state_events_v1.py`) |
| **Production disk match** | All **287** `dashboard/research_charts/hlm_*.py` + 2 chart JS verified vs manifests |

## Runtime manifests

1. `manifests/full_hlm_runtime_production_disk.sha256` — full HLM module inventory on production disk at checkpoint.
2. `manifests/cumulative_byte_deploy_authority.sha256` — operator byte-deploy subset (7 paths).
3. Prior supplements preserved in tree: TG46 accounting/bridge modules per `f35a099d` bytes where production disk matched R1.

## Restore order (DISARMED)

1. **Exchange safety:** flat, no open orders, no active session — same gates as deploy preflight.
2. **DISARM** production :3000 (`zzzz-hlm-v2-real-activation.conf` disabled per `DASHBOARD_RESTART.md`).
3. **Checkout recovery tag** (or branch tip) into production worktree **or** byte-restore from manifest:
   ```bash
   git fetch origin tag HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223
   git checkout HLM_V2_LONG_BEST_LIVE_BASELINE_TG52_20261223 -- <paths from cumulative_byte_deploy_authority.sha256>
   ```
4. Verify: `sha256sum -c manifests/cumulative_byte_deploy_authority.sha256` (from checkpoint dir) against production root.
5. **Optional full module verify:** `sha256sum -c manifests/full_hlm_runtime_production_disk.sha256`
6. `systemctl --user daemon-reload && systemctl --user restart dashboard.service` — **only after operator deploy authorization**.
7. Confirm `/api/health` 200, served JS hashes, `HLM_LIVE_REAL_WRITES=0` until explicit re-arm.

## Service / config dependencies

- User unit: `~/.config/systemd/user/dashboard.service` + `dashboard.service.d/*.conf`
- Trace FULL: `hlm-state-machine-p6-trace-enforcement.conf`
- Pool env: per `DASHBOARD_RESTART.md` (do not manual `nohup` on :3000)
- REAL activation: `zzzz-hlm-v2-real-activation.conf` — **off** for DISARMED restore

## Session / ledger

- **Do not** copy `runtime_state_local/` session/ledger files onto a newer trading state.
- Use local summary only for audit. Restore **code bytes** from Git/manifest; reconcile live exchange separately before re-arm.

## Verification before re-arm

- `hlm_deploy_flat_preflight_snapshot_v1.py` → `preflight_ok: true`
- `ensure_private_ws(DOGEUSDT)` → `overall: READY`
- Clean-start gate not blocked
- Cumulative manifest `sha256sum -c` PASS

## Rollback of this checkpoint

Return to prior recovery tag documented in `HLM_V2_TG50_PRODUCTION_REAL_REARM_20261223` or R1 `f35a099d` combined deploy manifests under `HLM_V2_COMBINED_PRODUCTION_DEPLOYMENT_DISARMED_20261223/`.