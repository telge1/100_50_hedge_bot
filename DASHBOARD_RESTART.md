# Production Dashboard (Port 3000) — Canonical Restart

**Status:** Binding for Cursor agents and operators (**POOL-RECOVERY-P5E** — browser-verified stable pool runtime).

## Canonical command (required)

Production **Port 3000** must run only via the **user** systemd unit:

```bash
systemctl --user restart dashboard.service
```

Reload unit definitions only after editing the unit or drop-ins:

```bash
systemctl --user daemon-reload
```

## Post-restart verification (required after every deploy)

```bash
systemctl --user is-active dashboard.service
MAINPID=$(systemctl --user show dashboard.service -p MainPID --value)
ss -ltnp | rg ':3000'
curl -sS -o /dev/null -w 'health=%{http_code}\n' http://127.0.0.1:3000/api/health
```

Confirm the listener PID equals `MainPID` and that `/proc/$MAINPID/environ` includes at minimum:

- `PYTHONPATH`, `POOLS_OB_DELTA_BOT_ROOT`, `HISTORICAL_LMV2_BATCH_READER=1`
- `PHASE5S_COMPACT_BATCH_LOADER`, `PHASE5S_MEMBER_PREFILL_*`, `PHASE5S_BATCH_PREFILL_DIRECT_LOOKUP`
- `RESEARCH_PANE_GZIP_ENABLED`, `OB_V3_ON_DEMAND_ENABLE`
- `HLM_SIM_ENABLED`, `HLM_CANONICAL_POOLS_ROOT`, `HLM_SIM_USER_DATA_DIR`
- `HLM_LIVE_PREVIEW_ENABLED`, `HLM_LIVE_V1_POLICY`, `HLM_PRIVATE_READ_ENABLED`

**Must remain unset** on production :3000: `HLM_DEV_MODE`, `HLM_LIVE_REAL_WRITES`, `HLM_LIVE_USER_REAL_ARMED`, `HLM_LIVE_MOCK_EXECUTION`.

After restart, confirm **pools load correctly in the browser** (operator spot-check).

Spot-check journal on canonical DOGE window (optional): digest `74c2121f…`, warm `wall_ms` ~5ms, cold build metadata `batch_active=True` when present.

Confirm **no** extra `app.py` on :3000: `pgrep -af 'python app.py'` must show only MainPID for `:3000`.

## Forbidden for Production :3000

- `kill` + `nohup … python app.py` with a partial `env` (HLM-only tuple)
- `/etc/systemd/system/dashboard.service` (system-wide; obsolete)
- A second concurrent `app.py` on port 3000

## HLM-only environment changes

Add or change flags only via drop-in:

`~/.config/systemd/user/dashboard.service.d/hlm-live-p7-production.conf`

Then `daemon-reload` + `restart dashboard.service`.

## Emergency fallback

If user systemd is unusable:

`research/pool_recovery_p4/scripts/dashboard_emergency_manual_fallback.sh`

That script prefers systemd; manual branch exports the **full** pool + HLM flag set.

## References

- **Binding pool baseline:** `research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md` (tag `stable-pool-runtime-browser-verified-20261202`)
- Historical: `research/pool_recovery_p4/POOL_RECOVERY_P4_CHECKPOINT.md`
- Unit: `~/.config/systemd/user/dashboard.service` + `dashboard.service.d/*.conf`
- **Do not** touch ports **3001** / **3002** when restarting production :3000.

## Pool code freeze (agents)

Do **not** change pool load modules (`pd1_landscape_viewer_v1` window build path, Phase-5S batch reader, lifetime resume) during HLM/chart/orderbook tasks unless the user explicitly requests a pool-recovery change. Application pool code frozen at **`5af36a0c`** relative to this baseline.