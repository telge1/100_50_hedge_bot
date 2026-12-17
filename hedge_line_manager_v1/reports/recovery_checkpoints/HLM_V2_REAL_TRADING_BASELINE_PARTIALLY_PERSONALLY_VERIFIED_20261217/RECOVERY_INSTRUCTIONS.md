# Recovery instructions — REAL TG5 partial baseline

## 1. Reproduce production runtime bytes (no deploy implied)

1. Production root: `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev`.
2. Verify GOLDEN six files:
   ```bash
   cd "$PROD_ROOT"
   sha256sum -c path/to/manifests/deploy_runtime_golden_six.sha256
   ```
   Or copy staged bytes from:
   `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_OWNERSHIP_CORRECTION_DISARMED_DEPLOY_READY_FOR_OPERATOR_APPROVAL/deploy_artifacts/`
3. Verify integration layer:
   ```bash
   cd "$PROD_ROOT"
   sha256sum -c path/to/manifests/production_integration_research_charts_hlm.sha256
   sha256sum -c path/to/manifests/production_modular_src_hlm.sha256
   ```
4. Restore from predeploy backup if regressing chart deploy only:
   `dashboard/backups/hlm-v2-ownership-correction-mixed-predeploy-20261217T101712Z`

## 2. Effective execution configuration (non-secret)

Captured in archive `HLM_V2_REAL_ACTIVATION_FAULT_ARCHIVE_20261217T1142Z/systemd_backup/`:

- `zz-hlm-v2-modular-runtime.conf` — `PYTHONPATH`, coordinator enforcement, default DISARMED flags.
- REAL activation drop-in (historical): `HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`, hedge/close-rest/re-hedge execution enabled.

**Current MainPID env must be read at recovery time** — do not assume DISARMED.

## 3. Prohibited automatic actions

- Do **not** copy `user_data/hlm_live_real_exec_v1/*.json` from backups into a live armed dashboard without operator review.
- Do **not** run RESET / REAL START / deploy / `systemctl restart` as part of this checkpoint restore.
- Do **not** treat Git checkout of `feature/hlm-modular-v2-v1` HEAD as restoring TG5 production bytes.

## 4. Investigation pointers

- Trace: `dashboard/research_charts/user_data/hlm_execution_trace_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_e2e_execution_trace.jsonl` (TG5 window `2026-12-17T11:42`–`11:52Z` UTC).
- Audit: `../HLM_V2_REAL_ACTIVATION_FAULT_ARCHIVE_20261217T1142Z/audit/` (sanitized samples only in repo).