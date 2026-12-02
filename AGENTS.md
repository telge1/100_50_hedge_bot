# Agent instructions (spread_recovery_hedge_short_dev)

## Production dashboard (port 3000)

When a task requires restarting the production research dashboard on **port 3000**:

1. **Only** use: `systemctl --user restart dashboard.service` (after `daemon-reload` if unit/drop-ins changed).
2. **Never** use `kill` + `nohup ../.venv/bin/python app.py` with a partial environment for production :3000.
3. After restart, verify: `systemctl --user is-active`, MainPID matches `:3000` listener, `/api/health` → 200, required env vars present (see `DASHBOARD_RESTART.md`).
4. Do **not** stop or restart listeners on **3001** or **3002** unless the user explicitly asks.
5. HLM runtime flag changes for production: edit `~/.config/systemd/user/dashboard.service.d/` only — not ad-hoc `export` on manual starts.
6. Emergency: `research/pool_recovery_p4/scripts/dashboard_emergency_manual_fallback.sh` (full env; systemd preferred).

Full detail: [DASHBOARD_RESTART.md](DASHBOARD_RESTART.md).

## HLM REAL / exchange writes

Do not set `HLM_LIVE_REAL_WRITES`, `HLM_LIVE_USER_REAL_ARMED`, or mock execution on production :3000 unless the user explicitly arms REAL trading.