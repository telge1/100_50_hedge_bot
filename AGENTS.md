# Agent instructions (spread_recovery_hedge_short_dev)

## Pool runtime baseline (binding)

- **Tag:** `stable-pool-runtime-browser-verified-20261202`
- **Doc:** [research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md](research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md)
- Pool application code at **`5af36a0c`** (HLM P11F); do not alter pool load path / Phase-5S / lifetime-resume modules without an explicit user pool-recovery task.
- Historical tags: `stable-mc-load-p4j` (`eb9a8edb`), pool checkpoint commit `96e9a83f`, P4 docs `14b15f14`.

## Production dashboard (port 3000)

When a task requires restarting the production research dashboard on **port 3000**:

1. **Only** use: `systemctl --user restart dashboard.service` (after `daemon-reload` if unit/drop-ins changed).
2. **Never** use `kill` + `nohup ../.venv/bin/python app.py` with a partial environment for production :3000.
3. After restart, verify: `systemctl --user is-active`, MainPID matches `:3000` listener, `/api/health` → 200, required env vars present (see `DASHBOARD_RESTART.md`), **pools in browser**, no orphan `app.py` holding RAM without owning `:3000`.
4. Do **not** stop or restart listeners on **3001** or **3002** unless the user explicitly asks.
5. HLM runtime flag changes for production: edit `~/.config/systemd/user/dashboard.service.d/` only — not ad-hoc `export` on manual starts.
6. Emergency: `research/pool_recovery_p4/scripts/dashboard_emergency_manual_fallback.sh` (full env; systemd preferred).

Full detail: [DASHBOARD_RESTART.md](DASHBOARD_RESTART.md).

## HLM REAL / exchange writes

Do not set `HLM_LIVE_REAL_WRITES`, `HLM_LIVE_USER_REAL_ARMED`, or mock execution on production :3000 unless the user explicitly arms REAL trading.