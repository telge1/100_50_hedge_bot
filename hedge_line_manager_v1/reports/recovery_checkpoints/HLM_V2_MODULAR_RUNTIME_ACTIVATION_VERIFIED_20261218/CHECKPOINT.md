# HLM V2 modular runtime activation (tech verify)

**Status:** `HLM_V2_MODULAR_RUNTIME_ACTIVATION_VERIFIED`  
**Date:** 2026-12-18  
**Code ref:** `hlm-v2` @ **`fd3e9c8d`**  
**Production port:** `:3000` only (`dashboard.service` MainPID after restart)

## Pre-activation: stale session cleanup

- **REST (authoritative):** DOGEUSDT long/short `0`, open orders `0` (Order + StopOrder).
- **`hlm-test-live`:** `recover_flat_real_session_operator` → `ENTRY_POSITION_FLAT_RECONCILED`, `real_session_active=false`, `actual_exchange_writes=0`.
- **`hlm-dogeusdt-baee881d-live`:** PA refreshed from REST; `reconcile_flat_position_lifecycle_session` (safe-reset shape, `strict_entry_fill_proof=False`, `executor=None`) → flat released, `actual_exchange_writes=0`.

Backups under `hlm_live_real_exec_v1/backups/pre_flat_position_reconcile_*` preserved (no accounting history deleted).

## Runtime activation (tech verify)

**Systemd backup:** `systemd_backup_pre_activation/` in this checkpoint (19 drop-ins + post-edit modular + `zzzzz` overlay).

**Effective flags (MainPID after restart):**

| Variable | Value |
|----------|--------|
| `HLM_V2_ISOLATED_PRIVATE_WS_WORKER` | **1** |
| `HLM_V2_BYBIT_REST_PORT` | **1** |
| `HLM_PRIVATE_READ_ENABLED` | **1** |
| `HLM_LIVE_REAL_WRITES` | **0** |
| `HLM_LIVE_USER_REAL_ARMED` | **0** |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** |

Overlay: `zzzzz-hlm-v2-modular-runtime-activation-tech-verify-20261218.conf` (disarms `zzzz-hlm-v2-real-activation.conf` for tech verify).

## Verification

- `/api/health` → 200, single listener on `:3000`.
- `private_ws_readiness.overall` → **READY**, one `heartbeat_connection_instance_id`.
- Worker ledger DOGEUSDT → **0/0**; no `real_session_active` on flat-reconciled session files.
- No errors in recent `journalctl -u dashboard.service` slice (post-restart).

## Rollback

1. `systemctl --user stop dashboard.service` (operator)
2. Restore drop-ins from `systemd_backup_pre_activation/`
3. Remove `zzzzz-hlm-v2-modular-runtime-activation-tech-verify-20261218.conf` if re-arming REAL
4. `systemctl --user daemon-reload && systemctl --user restart dashboard.service`

**REAL trading:** remains disarmed until separate personal test approval.