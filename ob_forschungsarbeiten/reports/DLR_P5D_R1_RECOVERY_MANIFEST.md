# DLR-P5D-R1 — Full Recovery Checkpoint Manifest

**Status:** `DLR_P5D_R1_RECOVERY_CHECKPOINT_WITH_LIMITATIONS`  
**Date:** 2026-11-29  

## Repository state (before → after)

| Repo | Prior HEAD | Recovery HEAD | Branch |
|------|------------|---------------|--------|
| `pools+ob+delta_bot` | `6cf36153` | `9ce818c1` | `pools-ob-delta-bot` |
| `orderbook_analyse` | `dbcb240a` | `8b428f2e` | `research/episode1-wall-defense-proven-v1` |

**Shared remote:** both clones use `git@github.com:telge1/100_50_hedge_bot.git`.

### Tag / branch limitations

- Remote tag `recovery/pre-market-activity-20261129` **already existed** (`f0eb7252`); **not overwritten**. Main checkout uses **`recovery/pools-ob-delta-bot-pre-market-activity-20261129`** → `9ce818c1`.
- Remote `feature/market-activity-indicator-v1` points to collector recovery `8b428f2e`. Main uses **`feature/market-activity-indicator-v1-pools-ob-delta-bot`** → `9ce818c1`.

## Commits (main)

1. `d55bc785` — Commit A: dashboard + OB bridge (108 files).
2. `b2820433` — Commit B: DLR P0–P5C research (300 files, incl. `src/dlr_p3a/pass_day.py`, frozen config, P5 audits).
3. `996232e3` — Commit C: tools + `backtester/ob200_*` (23 files).

## Commits (collector)

1. `8b428f2e` — OI liquidation collector + OB1000 symbol/tick configs (no secrets in diff).

## Recovery tag

- `recovery/pre-market-activity-20261129` → points to final recovery commit on each repo (source only).

## Feature branch

- `feature/market-activity-indicator-v1` from recovery tag (local + remote).
- Optional worktree: `pools+ob+delta_bot-market-activity` (isolated implementation tree).

## Production deployment note

**Live dashboard processes observed:** `spread_recovery_hedge_short_dev` (`app.py`, PIDs ≠ this repo checkout).  
**Live collector:** `orderbook_v2_live --mode ram-only` via `spread_recovery_hedge_short_dev/.venv` → `orderbook_analyse` install.

Canonical secured source: **`pools+ob+delta_bot/backtester/short/dashboard`**. Parity with the spread-recovery runtime is **not automatically guaranteed** — compare hashes after restart when switching deployments.

## Staging manifests (paths)

- Commit A: `/tmp/commit_a_manifest.txt` (108 entries).
- Commit B: `/tmp/commit_b_manifest.txt` (300 entries).
- Commit C: `/tmp/commit_c_manifest.txt` (23 entries).

### Commit A exclusions

- `research_charts/user_data/*`
- `live_micro_lld_v2_ch_test/**` (CH import checkpoint JSON trees)
- `forensic_runs/`, `*.bak`, rollback dirs

### Commit B exclusions

- `data/raw/`, `data/processed/`, `*.parquet`, audit `*.zip`
- Charts PNGs under `charts/`

## Consciously excluded from Git

- `results/**` (~49k generated backtest outputs at repo root)
- `ob_forschungsarbeiten/data/raw/dlr_p4/**` (30 OB zips + trades, ~1.7 GiB)
- `ob_forschungsarbeiten/results/dlr_p4/days/*.parquet`, aggregate parquets
- `live_micro_lld_v2_ch_test/*_history/**`
- `dashboard_users.yaml`, `.env`, node_modules, logs, locks, PIDs
- Collector: `data/orderbook_raw_shadow/`, `obfull_research_engine/`, bundles

## External data dependencies (not in Git)

| Asset | Local path |
|-------|------------|
| P4 DOGE OB200 archives (30d) | `ob_forschungsarbeiten/data/raw/dlr_p4/orderbook/DOGEUSDT_YYYY-MM-DD_ob200.data.zip` |
| P4 trades | `ob_forschungsarbeiten/data/raw/dlr_p4/trades/DOGEUSDTYYYY-MM-DD.csv.gz` |
| P4 day parquets | `ob_forschungsarbeiten/results/dlr_p4/days/` (regenerate via pipeline) |
| ClickHouse credentials | env / `clickhouse_config` (not committed) |

## Tests (post-commit)

- Dashboard: `tests/test_ob_full_lifecycle.py`, `tests/test_ob1000_on_demand_bridge.py` — **14 passed**
- DLR: `tests/dlr_p4/test_pipeline.py` — **20 passed**

## Secret scan

- Staged diffs: no API keys / private keys in Commits A–C or collector commit (test references to `CLICKHOUSE_PASSWORD` excluded in unit test only).

## Restore instructions

```bash
git clone git@github.com:telge1/100_50_hedge_bot.git
cd 100_50_hedge_bot
git checkout pools-ob-delta-bot
git checkout recovery/pre-market-activity-20261129
# Restore raw P4 archives from offline backup into ob_forschungsarbeiten/data/raw/dlr_p4/
```

Collector:

```bash
git clone git@github.com:telge1/100_50_hedge_bot.git orderbook_analyse  # same remote
git checkout research/episode1-wall-defense-proven-v1
git checkout recovery/pre-market-activity-20261129
```

## P5D readiness (DOGE 2026-10-27 … 2026-11-25)

- 30/30 OB archives on disk; replay via `src/dlr_p3a/pass_day.py`; M1 via `src/dlr_p4/features.py`; frozen params in `configs/dlr_p4_frozen_validation_config.json`.
- Planned cache: `ob_forschungsarbeiten/results/dlr_p5d/` (not created).
- Disk: ~130 GiB free on `/` (86% used).