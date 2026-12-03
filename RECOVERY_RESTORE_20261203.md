# Restore guide — stable-production-charts-hlm-real-ready-20261203

Short procedure to return to the **2026-12-03** verified production stack.

## Before you start

1. **Snapshot** current git SHAs, `drawings.json`, `hlm_sim_prod_v1/`, and `~/.config/systemd/user/dashboard.service.d/`.
2. Check **no active REAL session**, **no open positions**, **no open orders** (Bybit read via existing HLM tooling).
3. For a safe code-only recovery, **temporarily disable REAL execution:**
   - Rename or remove `~/.config/systemd/user/dashboard.service.d/hlm-live-p12-real-ready.conf`
   - `systemctl --user daemon-reload`
4. **Actual exchange writes must stay 0** during restore unless operator explicitly starts REAL.

## 1. Restore repositories

```bash
# Primary dashboard + HLM integration
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
git fetch origin
git checkout feature/ema-touch-structure-v2
git checkout stable-production-charts-hlm-real-ready-20261203
# equals 802fb925

# Trading research platform (drawings / indicators)
cd /home/telgenbuescher/projects/trading_research_platform
git fetch origin && git checkout main && git pull --ff-only

# Pools root (import path; freeze reference 3d0a77a5)
cd /home/telgenbuescher/projects/pools+ob+delta_bot
git fetch origin && git checkout pools-ob-delta-bot && git pull --ff-only
# Do not apply uncommitted local edits unless you know you need them
```

**orders_hlm_dev:** worktree @ `f911d2ce` on `feature/hedge-line-manager-orders-v1` (same remote as `100_50_hedge_bot`). Or restore `local_data_backup/orders_hlm_snapshot/` to `/home/telgenbuescher/projects/orders_hlm_dev/research/manual_long_box_live_sync_v1/order_settings/` after verifying SHA256.

**Workspace / HLM JSON:** see `hedge_line_manager_v1/reports/recovery_checkpoints/production_full_recovery_20261203T114500Z/local_data_backup/README.md` (checksum file `SHA256SUMS.txt`).

## 2. Python environment

```bash
/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/.venv/bin/pip install -r requirements.txt
# Compare pip freeze to hedge_line_manager_v1/reports/recovery_checkpoints/production_full_recovery_20261203T114500Z/pip_freeze_sha256_997fc2fb.txt
```

## 3. systemd (only if drop-ins were changed)

```bash
# Compare drop-ins to checkpoint copy:
# hedge_line_manager_v1/reports/recovery_checkpoints/production_full_recovery_20261203T114500Z/systemd_dropins/
systemctl --user daemon-reload   # only after editing unit files
```

## 4. Restart production dashboard

```bash
systemctl --user restart dashboard.service
```

**Forbidden:** `kill` + `nohup python app.py` on port 3000.

## 5. Verify

```bash
systemctl --user is-active dashboard.service
MAINPID=$(systemctl --user show dashboard.service -p MainPID --value)
ss -ltnp | rg ':3000'
curl -sS -o /dev/null -w 'health=%{http_code}\n' http://127.0.0.1:3000/api/health
```

Confirm MainPID matches `:3000` listener and environ includes pool + HLM flags (see `PRODUCTION_RECOVERY_20261203.md`).

**Browser:** pools load, hline draw, clear, ⟲ center — same as operator acceptance.

## 6. REAL re-enable (operator only)

Only after successful browser acceptance:

- Restore `hlm-live-p12-real-ready.conf` if removed
- `daemon-reload` + `restart dashboard.service`
- Re-run HLM preflight; confirm writes policy with operator