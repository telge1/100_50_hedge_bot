# HLM P1B — Deploy Preflight Checkpoint

| Field | Value |
|-------|-------|
| UTC | 2026-12-03T17:05:00Z (local audit) |
| Git HEAD (candidate) | `245c4a5f` → P1B commit pending |
| Tag P1A post | `HLM_CENTRAL_ENGINE_P1A_POST` → `49032cba` |
| Tag P1A recovery base | `HLM_P1A_RECOVERY_BASE_20261203` → `daadb8f6` |
| Pool baseline | `stable-pool-runtime-browser-verified-20261202` (unchanged) |

## Ports / processes (audit)

| Port | PID | CWD | Role |
|------|-----|-----|------|
| 3000 | **2183445** | `spread_recovery_hedge_short_dev/dashboard` | **systemd `dashboard.service` MainPID** |
| 3002 | 1629228 | `spread_hlm_integration_dev/dashboard` | uvicorn dev |
| 3003 | 2269368 | `bybit_order_execution_lab` | Order Lab (unchanged) |
| — | 1554351 | `spread_hlm_rebuild_dev/dashboard` | extra app.py (not :3000) |

`:3000` health **200**. Lab `:3003` health requires dashboard cookie (expected).

**Deploy gap:** MainPID started **before** P1A/P1B; running code loaded at process start — **`systemctl --user restart dashboard.service` required** after operator approval to load P1B.

## REAL arming on production :3000 (verified `/proc/2183445/environ`)

| Variable | Value |
|----------|-------|
| `HLM_LIVE_PREVIEW_ENABLED` | **1** |
| `HLM_LIVE_USER_REAL_ARMED` | **1** |
| `HLM_LIVE_REAL_WRITES` | **1** |
| `HLM_PRIVATE_READ_ENABLED` | **1** |
| `HLM_LIVE_V1_POLICY` | **1** |
| `HLM_SIM_ENABLED` | **1** |

**REAL writes are ENABLED** on production :3000 — personal tests only; no Cursor exchange writes.

## Read-only exchange (DOGEUSDT)

- Positions: ok, 0 rows returned in this snapshot
- Open orders: ok, 0 rows

## Git hygiene

- `.worktrees/` removed from index (`6de0767c`); `.gitignore` lists `.worktrees/`

## Approved restart (operator only — not run by Cursor)

```bash
systemctl --user daemon-reload   # only if drop-ins changed
systemctl --user restart dashboard.service
# verify per DASHBOARD_RESTART.md
```

## Status tag (post-deploy)

`HLM_CENTRAL_ENGINE_P1B_DEPLOY_PREFLIGHT_PASS`