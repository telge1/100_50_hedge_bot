# PRODUCTION FULL RECOVERY — 2026-12-03

**Status:** `PRODUCTION_FULL_RECOVERY_CHECKPOINT_VERIFIED`  
**Production code tag:** `stable-production-charts-hlm-real-ready-20261203` → **`802fb925`**  
**Runtime (unchanged this task):** MainPID **2183445**, port **3000**  
**Operator acceptance:** Charts + pools + HLM P12C prep; **personal REAL test not started**

---

## 1. Operator-verified behavior (2026-12-03)

| Area | Result |
|------|--------|
| Pools build completely | PASS (operator) |
| Hline tool activates immediately | PASS |
| Hlines appear immediately, no flicker | PASS (P6 @ `cb97377c`) |
| Tool sync | PASS (P2 @ `1c36b9a1`) |
| Symbol drawing clear fast | PASS (P2 @ `802fb925`) |
| Center ⟲ | PASS (P8D @ `40ccb98a`, P8B @ `c7b8ca71`) |
| HLM P12C | Complete; REAL arm drop-in present |

**REAL flags active on :3000 (document only — do not auto-enable on future recoveries):**

- `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_LIVE_REAL_WRITES=1`

**Exchange writes at checkpoint:** **0** (no REAL session; no recovery restart performed).

---

## 2. Repository audit

### 2.1 Primary — `spread_recovery_hedge_short_dev`

| Field | Value |
|-------|--------|
| Path | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Branch | `feature/ema-touch-structure-v2` |
| **Production HEAD** | `802fb925330275aa97d1e929040471245b7a23a0` |
| Remote | `git@github.com:telge1/100_50_hedge_bot.git` |
| Remote branch HEAD | `802fb925` (verified `git ls-remote`) |
| Working tree | Clean except `?? .worktrees/` (not used by production) |
| ExecStart CWD | `.../spread_recovery_hedge_short_dev/dashboard` |

**Import path order (production `PYTHONPATH`):**

1. `.../spread_recovery_hedge_short_dev`
2. `.../spread_recovery_hedge_short_dev/dashboard`
3. `.../pools+ob+delta_bot`
4. `.../pools+ob+delta_bot/backtester/short`

**TRP (drawings engine):** `dashboard/research_charts/boundary.py` → `TRP_ROOT=/home/telgenbuescher/projects/trading_research_platform`

### 2.2 Pools / OB root — `pools+ob+delta_bot`

| Field | Value |
|-------|--------|
| Path | `/home/telgenbuescher/projects/pools+ob+delta_bot` |
| Branch | `pools-ob-delta-bot` |
| HEAD (local) | `3df7bbf21321ff4b8cb5cbdcf9f203b57889bb7d` |
| Remote HEAD | `3df7bbf` (synced) |
| **Pool freeze tag** | `stable-pool-runtime-browser-verified-20261202` → **`3d0a77a5`** (on both remotes) |
| Working tree | **Dirty** — local dev edits under `backtester/short/dashboard/` (see §6) |

Production dashboard code is served from **spread_recovery** first; dirty **pools+ob** tree is **not** required for this verified :3000 state.

### 2.3 Trading Research Platform — `trading_research_platform`

| Field | Value |
|-------|--------|
| Path | `/home/telgenbuescher/projects/trading_research_platform` |
| Branch | `main` |
| HEAD | `7696363eb95960bd51e10c319228e35a4ffd4e66` |
| Remote | `git@github.com:telge1/trading_research_platform.git` |
| Remote HEAD | `7696363` (synced) |

### 2.4 Canonical order / pool artifact tree — `orders_hlm_dev`

| Field | Value |
|-------|--------|
| Path | `/home/telgenbuescher/projects/orders_hlm_dev` |
| Git | **None** (filesystem snapshot only) |
| Env | `HLM_CANONICAL_POOLS_ROOT` |

### 2.5 Drawing / chart commit chain (spread_recovery)

| Tag / phase | SHA | Notes |
|-------------|-----|--------|
| Pool P5E freeze | `3d0a77a5` | `stable-pool-runtime-browser-verified-20261202` |
| Chart P8B centering | `c7b8ca71` | `stable-hlm-chart-centering-browser-verified-20261202` |
| P4B hline order | `185fec0c` | |
| P8D ⟲ instant | `40ccb98a` | |
| P2 tool sync | `1c36b9a1` | |
| P6 persist | `cb97377c` | |
| **P2 symbol clear + checkpoint** | **`802fb925`** | **`stable-production-charts-hlm-real-ready-20261203`** |

**GitHub restorable:** `git archive 802fb925` contains P2 JS helpers (`applyOptimisticSymbolClear`, etc.) — verified read-only.

---

## 3. Local changes & stashes (spread_recovery)

| Item | Assessment |
|------|------------|
| `stash@{0}` `p4a-temp` | **Reports only** (3× `hedge_line_manager_v1/reports/*.md`); **not** production code — **do not apply blindly** |
| `stash@{1}` `p7d-merge-stash` | Historical merge; leave intact |
| `stash@{2}` P5 cache busters | Historical; leave intact |

**pools+ob+delta_bot** uncommitted diff: dev/workbench (`drawings.json`, `research_charts.js`, EOD JS) — **not** part of production :3000; **not committed** (avoid blind commit).

---

## 4. Recovery tags (do not move old tags)

| Tag | Commit | Role |
|-----|--------|------|
| `stable-pool-runtime-browser-verified-20261202` | `3d0a77a5` | Pool runtime freeze (unchanged) |
| `stable-hlm-chart-centering-browser-verified-20261202` | `c7b8ca71` | Chart centering freeze (unchanged) |
| **`stable-production-charts-hlm-real-ready-20261203`** | **`802fb925`** | **This checkpoint — full charts + delete + HLM REAL-ready code** |

---

## 5. Runtime snapshot (production :3000)

**Checkpoint bundle:** `hedge_line_manager_v1/reports/recovery_checkpoints/production_full_recovery_20261203T114500Z/`

| Artifact | Purpose |
|----------|---------|
| `systemd_snapshot_dashboard.service` | User unit |
| `systemd_dropins/*.conf` | Pool Phase-5S, gzip, OB on-demand, HLM live + **REAL arm** |
| `runtime_env_proc_2183445.txt` | Full process environ (no secrets in file) |
| `pip_freeze_sha256_997fc2fb.txt` | Python deps fingerprint (`sha256` of freeze list) |
| `production_runtime.txt` | MainPID + HEAD |

**Interpreter:** `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/.venv/bin/python`

**Canonical restart only:** `systemctl --user restart dashboard.service` — see `DASHBOARD_RESTART.md`, `AGENTS.md`.

### Required environment (merged unit + drop-ins)

- `PYTHONPATH` (4 roots, see §2.1)
- `POOLS_OB_DELTA_BOT_ROOT`, `HISTORICAL_LMV2_BATCH_READER=1`
- `PHASE5S_COMPACT_BATCH_LOADER=1`, `PHASE5S_MEMBER_PREFILL_REUSE_ENABLED=1`, `PHASE5S_MEMBER_PREFILL_LOW_COPY_ENABLED=1`, `PHASE5S_BATCH_PREFILL_DIRECT_LOOKUP=1`
- `RESEARCH_PANE_GZIP_ENABLED=1`, `OB_V3_ON_DEMAND_ENABLE=true`
- HLM: `HLM_SIM_ENABLED=1`, `HLM_LIVE_PREVIEW_ENABLED=1`, `HLM_LIVE_V1_POLICY=1`, `HLM_PRIVATE_READ_ENABLED=1`, `HLM_CANONICAL_POOLS_ROOT`, `HLM_SIM_USER_DATA_DIR=.../hlm_sim_prod_v1`
- **REAL (P12C):** `HLM_LIVE_USER_REAL_ARMED=1`, `HLM_LIVE_REAL_WRITES=1`

### Persistent data (local — not in git)

| Path | Content |
|------|---------|
| `dashboard/research_charts/user_data/drawings.json` | Workspace drawings |
| `dashboard/research_charts/user_data/indicator_settings.json` | Indicators |
| `dashboard/research_charts/user_data/hlm_sim_prod_v1/` | HLM sim state |
| `dashboard/research_charts/user_data/hlm_live_*` | HLM live aux |

Back up these directories separately before any recovery exercise.

### ClickHouse (secrets off-repo)

- Loader: `dashboard/research_charts/clickhouse_config.py`
- Default credential **file path** (local): `Signal_Generator_Ralf/signal_generator_stoch_waves/.env` — **never commit**
- Override keys: `CLICKHOUSE_*`, `RESEARCH_CLICKHOUSE_DATABASE`, etc.

---

## 6. Pool performance (frozen — no rebuild)

Reference: `research/pool_recovery_p5e/POOL_RECOVERY_P5E_CHECKPOINT.md`

| Mechanism | Env / module |
|-----------|----------------|
| Batch reader | `HISTORICAL_LMV2_BATCH_READER=1`, `historical_pool_state_batch_reader_v1.py` |
| Phase-5S compact loader | `PHASE5S_COMPACT_BATCH_LOADER=1` |
| Member prefill reuse | `PHASE5S_MEMBER_PREFILL_REUSE_ENABLED=1` |
| Low copy | `PHASE5S_MEMBER_PREFILL_LOW_COPY_ENABLED=1` |
| Direct lookup | `PHASE5S_BATCH_PREFILL_DIRECT_LOOKUP=1` |
| Lifetime resume / cold subprocess | `pd1_landscape_viewer_v1/api.py`, `window_build_subprocess_v1.py` |
| Window cache | `window_response_cache_v1.py` |
| Gzip | `RESEARCH_PANE_GZIP_ENABLED=1` |

**P5E / P6B reference timings (journal, DOGE canonical window):**

- Cold: `batch_active=True`, prefill **~10–15 s**, UI warnings **~9–22 s** possible on cold
- Warm: wall **~5–7 ms** (`window_trace_samples.txt` in P5E bundle)
- Post-logout 401 on pool window: documented `PRODUCTION_REGRESSION_P2_POOL_401.md` (session, not pool code)

---

## 7. Ports & orphans

| Port | PID | Role |
|------|-----|------|
| 3000 | 2183445 | Production dashboard (this checkpoint) |
| 3001 | 1554351 | Separate `app.py` (untouched) |
| 3002 | 1629228 | Separate `app.py` (untouched) |

---

## 8. Machine-readable manifest

`research/production_recovery_20261203.json`

---

## 9. Recovery procedure (summary)

Full steps: **`RECOVERY_RESTORE_20261203.md`**

**Before restore:** snapshot current state; verify no REAL session / positions / open orders; **disable REAL arm** unless operator explicitly re-enables.

**Code restore:** `git checkout stable-production-charts-hlm-real-ready-20261203` (or `802fb925`) on `feature/ema-touch-structure-v2`; TRP @ `7696363`; pools remote `3df7bbf` or pool tag `3d0a77a5` ancestry as needed.

**Never:** `kill` + `nohup` on :3000; pool cache purge; unsolicited REAL arm.

---

## 10. Gap close (2026-12-03 final)

### orders_hlm_dev

- Git worktree of `pools+ob+delta_bot` @ **`f911d2ce`** (`feature/hedge-line-manager-orders-v1`), remote verified.
- Production uses: `price_tick.py`, `reconcile.py` via `HLM_CANONICAL_POOLS_ROOT`; `config.py` / `credentials.py` via `POOLS_OB_DELTA_BOT_ROOT` (byte-identical at audit).
- Detail: `research/orders_hlm_production_imports_20261203.json`
- Local code mirror: `…/local_data_backup/orders_hlm_snapshot/` (on disk; not in Git payload).

### pools+ob dirty tree

- **Conclusion:** `:3000` does **not** import uncommitted pools dashboard deltas (`spread_recovery` shadows first on `PYTHONPATH`).
- Detail: `research/pools_ob_dirty_import_audit_20261203.json`

### Persistent data backup

- Path: `hedge_line_manager_v1/reports/recovery_checkpoints/production_full_recovery_20261203T114500Z/local_data_backup/`
- Git: `README.md` + `SHA256SUMS.txt` only (no drawing payloads on GitHub).
- Restore steps: `local_data_backup/README.md`

## 11. Known limitations

- REAL armed on :3000 by design for upcoming test — recovery defaults should **strip** `hlm-live-p12-real-ready.conf` until operator acceptance.
- pools+ob local dirty tree unrelated to verified production (do not commit blindly).
- ClickHouse and Bybit credentials remain operator-local.
- Stash `p4a-temp` is documentation-only drift.
- **Operator-local:** full `local_data_backup/*` file copies (restore from disk + SHA256SUMS).