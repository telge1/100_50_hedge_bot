# POOL-RECOVERY-P4 — Final Recovery Checkpoint

**Status:** `POOL_RECOVERY_P4_CHECKPOINT_SECURED`  
**Date:** 2026-12-02  
**Production application commit (runtime code):** `8348d2c66e2f9924bbb1ebf22ced3eff72f02446` (`8348d2c6`)  
**Branch:** `feature/ema-touch-structure-v2`

---

## 1. Root cause (P1–P3 summary)

Historical Exact Origin pools failed in the browser (`Pools: Loading…` / `Error`, `window load failed`) because the manual Port-3000 process **did not inherit** the Phase-5S batch reader environment from `dashboard.service`. Cold window builds exceeded the 240s middleware timeout while ClickHouse data and digests remained valid.

**Fix:** Canonical restart via `systemctl --user` and HLM production drop-in `hlm-live-p7-production.conf` so pool performance flags and HLM preview flags apply together.

---

## 2. Browser verification (operator)

**Pools in browser:** **CONFIRMED PASS** (operator statement after P3).

**Not auto-marked PASS:** Single/Multi exhaustive UI, OPI, ATR, orderbook tiles, drawings, full HLM SIM/LIVE UX matrix — verify separately when needed.

---

## 3. Server verification snapshot (P3, pre-P4)

| Check | Result |
|-------|--------|
| DOGE cold window 2026-11-29 … 2026-11-30, 5m PD1 | `batch_active=True`, **726** pools, digest `74c2121f9da0a726` |
| Cold wall time | ~14s (vs. prior ~240s timeout / ~888s lifetimes without batch) |
| Warm cache (in-process) | ~5ms |
| SOL / LIT spot checks | `batch_active=True` |
| REAL execution | **disabled** (`HLM_LIVE_USER_REAL_ARMED` / `HLM_LIVE_REAL_WRITES` unset) |
| Exchange writes | **0** (no journal evidence) |
| Ports 3001 / 3002 | untouched |

---

## 4. Canonical production start (required)

**Binding runbook (agents):** repo root [`DASHBOARD_RESTART.md`](../../DASHBOARD_RESTART.md) + [`AGENTS.md`](../../AGENTS.md).

After any intentional dashboard restart on **Port 3000**:

```bash
systemctl --user daemon-reload   # only after editing unit or drop-ins
systemctl --user restart dashboard.service
```

Verify:

```bash
systemctl --user is-active dashboard.service
curl -sS http://127.0.0.1:3000/api/health
ss -ltnp | awk '/:3000 /'
```

**Do not** start Production :3000 with bare `nohup python app.py` unless systemd is unavailable (see emergency script in `scripts/`).

### Why

Manual HLM restarts historically set preview/SIM variables but **omitted** pool batch flags, reproducing the P1 regression.

---

## 5. Effective environment (merged unit + drop-ins)

See `systemd_snapshot/` in this directory (mirror of `~/.config/systemd/user/` at checkpoint time).

**Pool performance (required):**

- `HISTORICAL_LMV2_BATCH_READER=1`
- `PHASE5S_COMPACT_BATCH_LOADER=1`
- `PHASE5S_MEMBER_PREFILL_REUSE_ENABLED=1`
- `PHASE5S_MEMBER_PREFILL_LOW_COPY_ENABLED=1`
- `PHASE5S_BATCH_PREFILL_DIRECT_LOOKUP=1`
- `RESEARCH_PANE_GZIP_ENABLED=1`
- `OB_V3_ON_DEMAND_ENABLE=true`

**HLM production (P3 drop-in, no REAL):**

- `HLM_SIM_ENABLED=1`
- `HLM_LIVE_PREVIEW_ENABLED=1`
- `HLM_LIVE_V1_POLICY=1`
- `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_CANONICAL_POOLS_ROOT=/home/telgenbuescher/projects/orders_hlm_dev`
- `HLM_SIM_USER_DATA_DIR=…/dashboard/research_charts/user_data/hlm_sim_prod_v1`

**Must remain unset on production :3000:**

- `HLM_LIVE_MOCK_EXECUTION`, `HLM_LIVE_USER_REAL_ARMED`, `HLM_LIVE_REAL_WRITES`
- `HLM_LIVE_ARMED`, `HLM_EXIT_LIVE_ARMED`, `HLM_WORKER_ALLOW_ORDER_WRITES`
- `HLM_DEV_MODE`

---

## 6. HLM restarts without losing pool flags

1. **Always** use `systemctl --user restart dashboard.service` for Production :3000.
2. Keep drop-ins under `dashboard.service.d/`; especially `hlm-live-p7-production.conf`.
3. If a runbook uses a one-liner `env … nohup python app.py`, replace it with systemd (or use `scripts/dashboard_emergency_manual_fallback.sh` which includes **all** flags).
4. After restart, spot-check journal: `[window_trace] … batch_active=True` on a cold DOGE window.

---

## 7. Off-host backup (P3 tarball)

Additional copy: `/home/telgenbuescher/backups/pool_recovery_p3_20261202T174929/` (unit, drop-ins, pre-restart env snapshot). Not in git.

---

## 8. Related recovery tags (historical)

| Tag | Role |
|-----|------|
| `stable-mc-load-p4j` | MC-LOAD baseline (`eb9a8edb`) |
| `stable-mc-pool-p9-20261126` | Pool frontend checkpoint |
| `stable-pool-hlm-runtime-recovery-20261202` | **This checkpoint** — runtime env + recovery docs |

---

## 9. Token

`POOL_RECOVERY_P4_CHECKPOINT_SECURED`