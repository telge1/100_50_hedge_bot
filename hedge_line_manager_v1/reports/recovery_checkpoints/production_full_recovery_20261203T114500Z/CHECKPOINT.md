# production_full_recovery_20261203T114500Z

Runtime snapshot for tag **`stable-production-charts-hlm-real-ready-20261203`** (`802fb925`).

| Item | Value |
|------|--------|
| MainPID | 2183445 |
| Port | 3000 |
| Production HEAD | 802fb925 |
| Recovery docs | `PRODUCTION_RECOVERY_20261203.md`, `RECOVERY_RESTORE_20261203.md` |
| JSON | `research/production_recovery_20261203.json` |

Contents of this directory:

- `systemd_snapshot_dashboard.service` — user unit copy
- `systemd_dropins/*.conf` — merged environment fragments
- `runtime_env_proc_2183445.txt` — `/proc/$PID/environ` at checkpoint
- `pip_freeze_sha256_997fc2fb.txt` — venv package list
- `production_runtime.txt` — short index

No secrets added intentionally. ClickHouse credentials remain in operator-local `.env`.