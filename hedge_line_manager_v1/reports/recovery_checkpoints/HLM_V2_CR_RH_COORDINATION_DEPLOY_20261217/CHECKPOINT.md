# HLM V2 Close Rest / Re-Hedge coordination — DISARMED production deploy

**Status:** `HLM_V2_CR_RH_COORDINATION_DEPLOYED_DISARMED_OPERATOR_TEST_PENDING`  
**Classification:** DISARMED byte-deploy — operator REAL acceptance **pending**

## Candidate authority

| Field | Value |
|-------|--------|
| Commit | `f05eb416847337f763d757fe0e22fe37951d0de8` |
| Branch | `recovery/hlm-v2-cr-rh-coord-correction-20261217` |
| Dev recovery tag | `recovery-post-hlm-v2-coordinator-cr-rh-align-20261217T1325Z` |
| Scope | Seven integration + modular files (Close Rest / Re-Hedge coordination) |

## Production runtime

| Field | Value |
|-------|--------|
| Root | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Deploy UTC | 2026-12-17T13:45Z (local orchestration) |
| MainPID (post) | `3171887` |
| Health | `GET /api/health` → **200** |

## Mixed runtime preservation

- **GOLDEN six** (`HLM_V2_GOLDEN_CHART_BASELINE_PERSONALLY_VERIFIED_20261217`): **unchanged** — all six manifest SHA256 **PASS** on production disk post-deploy.
- **REAL partial baseline** (`HLM_V2_REAL_TRADING_BASELINE_PARTIALLY_PERSONALLY_VERIFIED_20261217`): chart/runtime layer preserved; seven coordination files advanced to `f05eb416`.

## Manifests

| Artifact | Path |
|----------|------|
| Seven-file **before** | `manifests/deploy_runtime_seven_before.sha256` |
| Seven-file **candidate** (post-deploy production) | `manifests/deploy_runtime_seven_candidate.sha256` |
| Production file backup | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/backups/hlm-v2-cr-rh-coord-seven-predeploy-20261217T1345Z` |
| Systemd drop-in backup | `systemd_dropins/` |
| TG5 evidence preservation (pre-reset copy) | `evidence_preservation/` |

## Operational DISARM

- Disabled: `zzzz-hlm-v2-real-activation.conf` → `…disabled_20261217T1345Z_cr_rh_deploy`
- Enabled: `zz-hlm-unified-controlled-deploy-disarm.conf` (from `…disabled_real_arm`)
- MainPID effective: `HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`, `HLM_AUTONOMOUS_OBSERVE_ONLY=1`

## Session hygiene

- **SAFE RESET SETUP** for `DOGEUSDT` / `hlm-dogeusdt-baee881d-live` after exchange-flat gate (archives under `hlm_safe_reset_archive_v1/`).
- Pre-reset TG5 session + e2e trace copied to `evidence_preservation/` (read-only).

## Rollback

```bash
PROD=/home/telgenbuescher/projects/spread_recovery_hedge_short_dev
BACKUP=$PROD/dashboard/backups/hlm-v2-cr-rh-coord-seven-predeploy-20261217T1345Z
CKPT=$PROD/../git_worktrees/hlm-modular-v2-dev/hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_CR_RH_COORDINATION_DEPLOY_20261217
# Or use BACKUP + manifests/deploy_runtime_seven_before.sha256 from this checkpoint in the V2 worktree.
systemctl --user stop dashboard.service
(cd "$BACKUP" && sha256sum -c "$CKPT/manifests/deploy_runtime_seven_before.sha256" --prefix "$BACKUP/" 2>/dev/null || \
  for f in dashboard/research_charts/*.py src/hlm/core/state_machine/snapshot_derive.py src/hlm/core/trading_manager/*.py; do install -D "$BACKUP/$f" "$PROD/$f"; done)
systemctl --user start dashboard.service
```

Restore REAL activation only with separate operator approval (re-enable `zzzz-hlm-v2-real-activation.conf`, disable unified disarm drop-in, `daemon-reload`, restart).

## Out of scope (unchanged limitations)

Dual-flat orphan cleanup; dynamic LONG TP / SHORT SL manual amend defects; multi-cycle ELC authority; Close Rest construction; resize test contract.