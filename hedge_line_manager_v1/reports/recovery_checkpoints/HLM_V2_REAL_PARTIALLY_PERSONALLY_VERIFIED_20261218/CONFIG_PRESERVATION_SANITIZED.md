# F2 — REAL configuration preservation (sanitized for Git)

**Full byte copy (local only, may contain operator-specific paths):**  
`/home/telgenbuescher/backups/hlm-v2-real-partially-verified-freeze-20261218T092510Z/config/systemd/`  
**Manifest:** `manifests/config_20261218T092510Z.sha256`

**No service restart performed. No drop-in edits.**

## Changes since chart backup config (`20261218T06:37` UTC)

Compared to chart backup `config.sha256`:

| Change | Detail |
|--------|--------|
| **REAL activation** | Active `zzzz-hlm-v2-real-activation.conf` present (was disabled-only snapshot at chart backup) |
| **DISARM overlay** | Active `zz-hlm-unified-controlled-deploy-disarm.conf` **not** in current drop-in dir (historical `.disabled_*` copies retained) |
| **Re-arm audit** | New `zz-hlm-unified-controlled-deploy-disarm.conf.disabled_20261218T080435Z_real_rearm` |

## Effective runtime flags (names only — from `systemctl --user show dashboard.service -p Environment`)

**REAL / execution (effective, post-drop-in merge):**

- `HLM_LIVE_REAL_WRITES=1`
- `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_AUTONOMOUS_OBSERVE_ONLY=0`
- `HLM_HEDGE_EXECUTION_ENABLED=1`
- `HLM_CLOSE_REST_EXECUTION_ENABLED=1`
- `HLM_REHEDGE_EXECUTION_ENABLED=1`
- `HLM_PARTIAL_TP_NATIVE_AMEND=1` (and related native amend flags from drop-ins)
- `HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION=1`

**Chart / preview / trace:**

- `HLM_LIVE_PREVIEW_ENABLED=1`
- `HLM_SIM_ENABLED=1`
- `HLM_EXECUTION_TRACE_MODE=FULL`
- `HLM_V2_BYBIT_REST_PORT=1`

**Paths (non-secret):**

- `PYTHONPATH` → production `src/`, project root, `dashboard/`, pool roots (see local unit)
- `HLM_LIVE_REAL_EXEC_DATA_DIR` → `.../user_data/hlm_live_real_exec_v1`
- `HLM_OBSERVABILITY_LOG_ROOT` → `.../user_data/hlm_observability_v1`

**Secrets:** API keys, tokens, and credentials are **not** copied into this checkpoint. Exchange API configuration is referenced only via existing drop-in file names on the operator host.

## DISARM reference (for recovery restore default)

Chart-recovery baseline used unified DISARM drop-in. For post-restore safety, operators should restore **DISARMED** `zz-hlm-v2-modular-runtime.conf` values (`HLM_LIVE_REAL_WRITES=0`, `HLM_LIVE_USER_REAL_ARMED=0`, `HLM_AUTONOMOUS_OBSERVE_ONLY=1`) and **remove or disable** `zzzz-hlm-v2-real-activation.conf` until separately re-authorized.

## Active drop-in inventory (file names)

See local freeze `config/systemd/dashboard.service.d/` — includes `hlm-partial-tp-native-amend.conf`, `hlm-dynamic-rehedge.conf`, `hlm-v2-observability-v1.conf`, `zz-hlm-v2-modular-runtime.conf`, `zzzz-hlm-v2-real-activation.conf`, and historical `.disabled_*` DISARM/rearm snapshots.