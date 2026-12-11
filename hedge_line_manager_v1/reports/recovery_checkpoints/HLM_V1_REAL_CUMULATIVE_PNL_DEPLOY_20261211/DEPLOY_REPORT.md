# HLM V1 REAL cumulative P&L — controlled isolated deployment

**Status:** `HLM_V1_REAL_CUMULATIVE_PNL_DEPLOYED_PERSONAL_VERIFICATION_PENDING`  
**Deployed functional tree:** `7f501e54364f9f38e1ce2af9b58cb7b4cf7e1bdd` (`7f501e54`)  
**Verification:** `HLM_V1_REAL_CUMULATIVE_PNL_STATUS_ENRICHMENT_VERIFIED` (37 tests)  
**Date (UTC):** 2026-12-11

---

## Production revision (before)

| Item | Value |
|------|--------|
| Inferred running code (process uptime) | Baseline era — MainPID **275824** since **2026-12-10 20:20** (no restart between personal REAL verify and this deploy) |
| Documented personal REAL baseline commit | `0bc512921e5fec1934159dabde467fc3e5766864` |
| Pre-deploy recovery tag | `recovery-pre-hlm-cumulative-pnl-deploy-production-20261211T0933Z` → `0bc51292` |

Production **:3000** loads Python/templates/static from:

`/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard`

(systemd `WorkingDirectory`; unchanged.)

---

## Development HEAD (preserved)

| Item | Value |
|------|--------|
| Branch | `hlm-real-chart-sync-long-exit-cleanup` |
| **Git HEAD (unchanged)** | `10c4606143e6f1401c76aeabeafed04cce6a7e35` |
| origin branch | `10c46061` (P2/P3/P3A commits retained on branch; **not** deployed) |

**Not deployed:** `c4f9468a` (P2 Cooperative Yield), `20a660f8` (P3 audit), `32b68e48` (P3A position-probe refresh).

---

## Isolation mechanism (authorized architecture)

1. **Did not** move branch HEAD or checkout `7f501e54` as HEAD.
2. **Did not** reset/stash/clean untracked development files.
3. Materialized candidate on disk only:

   ```bash
   git checkout 7f501e54364f9f38e1ce2af9b58cb7b4cf7e1bdd -- .
   rm -f dashboard/research_charts/hlm_setup_cooperative_yield_v1.py
   ```

4. `systemctl --user restart dashboard.service` (canonical production restart).

**Note:** Untracked P2/P3/P3A **test/doc** files from `10c46061` may remain on disk; they are **not** part of the `7f501e54` runtime import graph. Cooperative-yield **production module** removed.

**Resume P3A development on disk:** `git checkout HEAD -- .` (restores branch file versions; requires separate production deploy decision before restart).

---

## Candidate diff summary (`0bc51292` → `7f501e54`)

| Area | Files / commits |
|------|------------------|
| Trading panel UI + cumulative P&L frontend | `d60d5b68`, `ac868db0`, `b9c05c70`, `2b2b76ee` — `research.css`, `hlm_hedge_manager_v1.js`, `research_charts.html` |
| REAL open P&L status enrichment | `7f501e54` — `hlm_live_real_open_pnl_v1.py`, `hlm_live_real_status_v1.py`, `hlm_position_authority_v1.py` |
| P1 telemetry correction | `a2650c1e` — `serialized_setup_lock_wait_ms` true ms (`hlm_http_request_timing_v1.py`, amend timing paths) |
| Amend latency RCA/docs only | `67849325`, `eac706cf`, research reports |
| Baseline checkpoint docs | `66b04696` — HLM_V1_REAL_FUNCTIONAL_BASELINE docs |

**Excluded from candidate (proved absent at `7f501e54`):** `hlm_setup_cooperative_yield_v1.py`, P3A worker-bridge yield paths, pending-amend latch integration.

---

## Exchange safety preflight

Read-only: `hedge_line_manager_v1/tools/hlm_deploy_flat_preflight_snapshot_v1.py`

| Check | Pre-deploy | Post-deploy |
|-------|------------|-------------|
| long/short flat | 0 / 0 | 0 / 0 |
| open orders | 0 | 0 |
| REAL session disk | false | false |
| pending entry | false | false |
| worker online / WS auth | yes | yes |
| **preflight_ok** | **true** | **true** |

**Actual Bybit writes:** 0 (deploy + verification).

---

## Focused tests (materialized tree, mock paths)

28 passed:

- `test_hlm_live_real_open_pnl_v1.py`
- `test_hlm_trading_panel_ui_redesign_v1.py`
- `test_hlm_native_amend_latency_telemetry_v1.py`
- `test_hlm_cumulative_pnl_format_v1.py`

---

## Production after deploy

| Item | Value |
|------|--------|
| MainPID | **401294** (was **275824**) |
| `/api/health` | 200 |
| Port 3000 | MainPID listener |
| Ports 3001 / 3002 | unchanged (PIDs **1554351** / **1629228**) |
| `hlm_live_real_open_pnl_v1.py` SHA256 | matches `git show 7f501e54:…` |
| `hlm_setup_cooperative_yield_v1.py` | **absent** |
| `hlm_live_real_worker_bridge_v1.py` | no cooperative_yield imports |
| REAL flags | unchanged (`HLM_LIVE_REAL_WRITES=1`, `HLM_LIVE_USER_REAL_ARMED=1`, etc.) |
| Frontend cache | `research.css?v=hlm-pnl-direction-visual-polish-20261211`, `hlm_hedge_manager_v1.js?v=hlm-direction-cumulative-pnl-ui-20261211` |

**Not personally verified:** Live open-position P&L on cards (account flat; status auth required for browser API).

---

## Recovery

| Tag | Points to |
|-----|-----------|
| Pre-production rollback tree | `recovery-pre-hlm-cumulative-pnl-deploy-production-20261211T0933Z` → `0bc51292` |
| Deployed verification | `recovery-hlm-v1-real-cumulative-pnl-deployed-20261211T0945Z` → `7f501e54` |
| Enrichment verify | `recovery-hlm-real-open-pnl-status-enrichment-verified-20261211T0815Z` → `7f501e54` |

**Rollback (operator):** materialize `0bc51292` (or pre-deploy tree) with `git checkout 0bc51292 -- .`, restart `dashboard.service` when exchange flat and authorized.

**Frozen tag note:** Local `HLM_V1_REAL_FUNCTIONAL_BASELINE_PERSONALLY_VERIFIED_20261210` resolves to `27497c8e` (not moved in this deploy).

---

## Limitations

- P&L updates follow existing **`/api/research/hlm/status`** refresh cadence (not each WS mark tick).
- Production filesystem at **`7f501e54`** while **Git HEAD** remains **`10c46061`** — intentional isolation; document dirty tree for developers.
- Active-position cumulative P&L browser verification still **pending** (flat account).