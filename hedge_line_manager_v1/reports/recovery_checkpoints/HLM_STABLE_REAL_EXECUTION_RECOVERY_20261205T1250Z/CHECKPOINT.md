# Local runtime bundle — `HLM_STABLE_REAL_EXECUTION_RECOVERY_20261205T1250Z`

**Capture (UTC):** 2026-12-05 ~12:50Z · **no restart** · **no exchange writes**

| Item | Value |
|------|--------|
| Recovery tag (git) | `stable-hlm-real-execution-lifecycle-20261205` |
| HEAD | `6bb31954` |
| Code deploy fix | `1929e31f` |
| Deploy doc | `43f2a238` |
| MainPID | **2813828** |
| Health | `http://127.0.0.1:3000/api/health` → **200** |

## Files in this directory

| File | Purpose |
|------|---------|
| `production_runtime_snapshot.txt` | systemd, listeners, health |
| `runtime_env_sanitized.txt` | `/proc/2813828/environ` (secrets redacted) |
| `systemd_unit_merged_head.txt` | `systemctl --user cat dashboard.service` (truncated) |
| `systemd_dropins/*.conf` | copy of effective drop-ins |
| `state_sha256.txt` | `drawings.json` + `indicator_settings.json` (spread + pools roots) |
| `hlm_sim_state_sha256.txt` | optional HLM sim state hashes (if present) |
| `hlm_worker_status_snapshot.json` | copy of `user_data/hlm_worker/status.json` |
| `git_head.txt` | full commit at capture |

## Restore pointer

Canonical instructions: `../HLM_STABLE_REAL_EXECUTION_RECOVERY_CHECKPOINT.md`

**Do not** blindly restore session/order JSON over live exchange state.