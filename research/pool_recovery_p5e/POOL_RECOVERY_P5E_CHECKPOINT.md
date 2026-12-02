# POOL-RECOVERY-P5E — Stable Production Freeze (Browser-Verified)

**Status:** `POOL_RECOVERY_P5E_RUNTIME_FROZEN`  
**Date:** 2026-12-02  
**Documentation commit:** `3d0a77a5b298719e93415dabe1ca063381ea07ee` (tag `stable-pool-runtime-browser-verified-20261202`)  
**Branch:** `feature/ema-touch-structure-v2`

---

## 1. Binding baseline (this checkpoint supersedes runtime ops only)

| Layer | Reference | Role |
|-------|-----------|------|
| **Current production pool runtime (binding)** | Tag **`stable-pool-runtime-browser-verified-20261202`** | Operator-verified fast pools + systemd :3000 + full env |
| Application code (pools + HLM) | **`5af36a0c`** | HLM P11F; pool modules unchanged since P5B docs (`fc0687d4`) |
| Pool performance code lineage | **`96e9a83f`** | Phase-5S batch, lifetime resume, cold subprocess |
| MC-LOAD UX tag | **`stable-mc-load-p4j`** → `eb9a8edb` | Older; does not include full Phase-5S stack |
| Env recovery docs | **`14b15f14`**, `research/pool_recovery_p4/` | P4 root-cause (manual start / missing env) |
| Systemd runbook | **`fc0687d4`**, `DASHBOARD_RESTART.md`, `AGENTS.md` | P5B canonical restart |

**Do not revert pool load path to `eb9a8edb` only** — that tag predates the verified batch + resume stack.

---

## 2. Operator verification (2026-12-02)

| Check | Result |
|-------|--------|
| Pools in browser | **PASS** (operator statement, P5E) |
| systemd `dashboard.service` | **active**, MainPID **2041460** |
| `:3000` listener | PID **2041460** only |
| Orphan manual `:3000` / partial-env `app.py` | **none** (2038058 absent at freeze) |
| REAL execution | **disabled** (no `HLM_LIVE_REAL_WRITES` / `HLM_LIVE_USER_REAL_ARMED` in `/proc/$MAINPID/environ`) |
| Exchange writes | **0** |
| Ports **3001** / **3002** | untouched |

---

## 3. Runtime environment (required on production :3000)

Sanitized snapshot: `hedge_line_manager_v1/reports/recovery_checkpoints/pool_recovery_p5e_freeze_20261202T185309Z/runtime_env_sanitized.txt`

**Must be set:**

- `PYTHONPATH` (4 roots: repo, `dashboard`, `pools+ob+delta_bot`, `backtester/short`)
- `POOLS_OB_DELTA_BOT_ROOT`, `HISTORICAL_LMV2_BATCH_READER=1`
- `PHASE5S_COMPACT_BATCH_LOADER=1`, `PHASE5S_MEMBER_PREFILL_REUSE_ENABLED=1`, `PHASE5S_MEMBER_PREFILL_LOW_COPY_ENABLED=1`, `PHASE5S_BATCH_PREFILL_DIRECT_LOOKUP=1`
- `RESEARCH_PANE_GZIP_ENABLED=1`, `OB_V3_ON_DEMAND_ENABLE=true`
- HLM: `HLM_SIM_ENABLED`, `HLM_LIVE_PREVIEW_ENABLED`, `HLM_LIVE_V1_POLICY`, `HLM_PRIVATE_READ_ENABLED`, `HLM_CANONICAL_POOLS_ROOT`, `HLM_SIM_USER_DATA_DIR`

**Must remain unset:** `HLM_DEV_MODE`, `HLM_LIVE_REAL_WRITES`, `HLM_LIVE_USER_REAL_ARMED`, `HLM_LIVE_MOCK_EXECUTION`

**systemd:** `systemd_snapshot/` in this directory (unit + drop-ins; no credentials).

---

## 4. Executed code path (do not change without explicit pool recovery task)

| Component | Module |
|-----------|--------|
| Window API lifecycle | `pd1_landscape_viewer_v1/api.py` — cache → resume → `run_cold_window` subprocess |
| Cold build | `window_build_process_v1.py`, `window_build_subprocess_v1.py` |
| Builder | `historical_window_v1.py` |
| Batch prefill | `historical_window_batch_v1.py`, `phase5s_member_prefill_reuse_v1.py` |
| CH batch reader | `research_charts/historical_pool_state_batch_reader_v1.py` |
| Response cache | `window_response_cache_v1.py` |

---

## 5. Performance snapshot (journal, PID 2041460)

| Scenario | Evidence |
|----------|----------|
| DOGE canonical cold metadata | digest `74c2121f9da0a726`, 726 pools, `batch_active=True`, prefill **~15.5s**, warm **~7ms** wall |
| Lifetime resume (5m roll) | `batch_active=False`, sub-second server builds on cache miss deltas |

Samples: `hedge_line_manager_v1/reports/recovery_checkpoints/pool_recovery_p5e_freeze_20261202T185309Z/window_trace_samples.txt`

---

## 6. Canonical restart (only)

```bash
systemctl --user restart dashboard.service
```

Full checklist: repo root [`DASHBOARD_RESTART.md`](../../DASHBOARD_RESTART.md) + [`AGENTS.md`](../../AGENTS.md).

After restart: verify pools in browser + `[window_trace]` warm path + env on MainPID.

**Forbidden:** `kill` + `nohup python app.py` with partial env on :3000.

---

## 7. Agent constraint

Future **HLM / chart / orderbook** work must **not** modify pool load modules listed in §4 unless the user opens a dedicated pool-recovery change. Prefer systemd-only deploys.

---

## 8. Token

`POOL_RECOVERY_P5E_RUNTIME_FROZEN`