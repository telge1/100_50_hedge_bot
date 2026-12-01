# HLM-DEV-RECOVERY — Phase 3 Recovery Report

**Endstatus:** `HLM_DEV_RECOVERY_RESTORED_BROWSER_VERIFICATION_PENDING`  
**Date (UTC):** 2026-12-01  
**No commit/push.** MASTER_PLAN unchanged. F0F/F0G not implemented.

---

## 1. Executive summary

Apache HTTP **503** on `/developer-charts/…` was caused by **no listener on 127.0.0.1:3001**. Recovery restored the canonical dev dashboard on **:3001** with `HLM_DEV_PUBLIC_PREFIX=/developer-charts`. Apache now returns **401** (auth required) instead of **503**. Production **PID 2364395** on **:3000** unchanged. HLM simulation user-data checksums **unchanged** after recovery.

---

## 2. Pre-recovery checkpoint

| Item | Value |
|------|--------|
| Branch | `feature/hlm-recovery-rebuild-v1` |
| HEAD | `ac401c11a05a5d71cb019856bbe90ceaddb87afb` |
| MASTER_PLAN SHA-256 | `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d` |
| Production PID | **2364395** (`spread_recovery_hedge_short_dev/dashboard`) |
| Old dev PID (Gate A) | **133201** on **:3002** |
| Checkpoint dir | `hedge_line_manager_v1/reports/recovery_checkpoints/hlm_dev_recovery_phase3_20261201T073414Z/` |

Checkpoint contents (non-destructive, no overwrites of live data):

- `user_data_hlm_rebuild_snapshot/` — full copy of `dashboard/research_charts/user_data_hlm_rebuild/`
- `manifest.txt`, `git_status.txt`, `git_diff_stat.txt`
- `user_data_sha256_pre.txt`

### Git working tree (summary)

- **25 modified** tracked files (HLM F0A–F0D stack, launcher, templates, JS).
- **Untracked:** F0 tests/reports, `user_data_hlm_rebuild/`, checkpoints, cache, ATR browser tests.

### HLM persistence at checkpoint

| Asset | Path | SHA-256 (pre-recovery) |
|-------|------|-------------------------|
| Drawings | `drawings.json` | `3598e0158848291ac25054aec42cf673ec128c577f29e66635095091e2e57c0c` |
| Panel state | `hlm_panel_state.json` | `1cbd27d54ba3e0f4049bf1fe12ce029c7a3af8f35ea51b29e62b2ecee0aa3e03` |
| Exit orders | `hlm_exit_orders.json` | `42b9496c7d35b6bfee0aa511e03b38e135d3709a5aa4d8f4bac36b36bcf08c3e` |
| Exit levels | `hlm_exit_levels.json` | `4fb3ee1b5f2e6021c3180bb0783027084cdffb5599b002f494b377ec0e9a546e` |
| Sim ledger | `sim_lab/DOGEUSDT_hlm-dogeusdt-9b9746d2-manual-sim.json` | `9dc3cded324dd563625ec5de5bff7cb5cbb0a8e9b94546e2f2e7c98b82bce434` |

Sim snapshot: `order_execution_disabled=true`, `history_len=6`, `line_fills_len=4`.

---

## 3. Old developer process on :3002 (PID 133201)

### Identity

| Field | Value |
|-------|--------|
| Started | 2026-11-29 20:10:51 |
| CWD | `spread_hlm_rebuild_dev/dashboard` |
| Port | **3002** (`DASHBOARD_PORT=3002`) |
| Prefix | **`HLM_DEV_PUBLIC_PREFIX=` (empty)** — HLM-RECOVERY-02 Gate A |
| User data | **Same** as Gate C: `…/user_data_hlm_rebuild` |
| Pools root | `orders_hlm_dev` |
| HLM_DEV_MODE | `1` |
| Separate HLM worker process | **None** (`pgrep`); only CH connections from dashboard |

### Conclusion

PID **133201** is the **stale Gate-A rebuild server** on the wrong port/prefix. It shares the canonical user-data directory but is **not** the Apache backend (:3001 + prefix). **SIGTERM** applied at recovery; graceful exit ~3s. **:3002** is now free.

---

## 4. Restored developer on :3001

| Field | Value |
|-------|--------|
| **New PID** | **1554351** |
| PPID / SID | **1** / **1554351** (`setsid -f` — session-independent) |
| Launcher | `scripts/run_hlm_dev_dashboard.sh` |
| Log | `/tmp/hlm_dev_3001_recovery_phase3.log` |
| Bind | `127.0.0.1:3001` |
| Env | `DASHBOARD_PORT=3001`, `HLM_DEV_PUBLIC_PREFIX=/developer-charts`, `HLM_DEV_USER_DATA_DIR=…/user_data_hlm_rebuild` |

`HLM_DEV_PROD_SESSIONS_PATH` set only for start (same as prior dev runs); not added to `.env.hlm_dev` on disk.

---

## 5. Verification gate

| Check | Result |
|-------|--------|
| Listener `127.0.0.1:3001` | **PASS** |
| `GET http://127.0.0.1:3001/api/health` | **200** |
| `GET …/live-charts/research` (no cookie) | **401** |
| `GET …/api/research/hlm/status?symbol=DOGEUSDT` | **401** |
| `GET …/static/js/research/hlm_hedge_manager_v1.js` | **200** |
| Apache `…/developer-charts/live-charts/research` | **401** JSON `Not authenticated` — **not 503** |
| Apache `…/developer-charts/static/.../dash_path_shim_v1.js` | **200** |
| Apache `…/developer-charts/api/health` | **200** |
| User-data SHA-256 vs checkpoint | **UNCHANGED** |
| Sim ledger / history | Intact (`history_len=6`, `line_fills_len=4`) |

Note: Direct hit `http://127.0.0.1:3001/developer-charts/…` → **404** is expected (prefix is for public URL generation; Apache strips prefix before proxying).

**Browser verification:** not run in this phase → `BROWSER_VERIFICATION_PENDING`.

---

## 6. Production isolation gate

| Check | Result |
|-------|--------|
| Prod PID **2364395** | **Unchanged** (elapsed ~3d19h+) |
| `GET http://127.0.0.1:3000/api/health` | **200** |
| Apache `/live-charts/research` (prod path) | **401** (unchanged routing) |
| Orderbook collector sample | Running (e.g. `orderbook_v2_live` ram-only) |
| MC4 publishers sample | Running (e.g. SOLUSDT, BNBUSDT) |
| Dev live order execution | `order_execution_disabled=true` in sim store |
| Apache config | **Not modified** |

---

## 7. Cause of previous :3001 process end (log-based)

**Facts (evidence):**

- Last **start** logged on :3001 in `dashboard/logs/dashboard.log`: **2026-11-30 19:31:42** (post–F0D deploy window).
- Last **request** logged on that process: **2026-11-30 20:13:51** (authenticated user `telge`).
- **No** `Shutting down` / `Finished server process` in `dashboard.log` or `master.log` after 20:13 until recovery **2026-12-01 08:34**.
- Apache `/developer-charts/` → **connection refused :3001** from **2026-12-01 08:21** (`dash_immotel_error.log`).
- **No** OOM-kill for Python in `dmesg` (checked in Phase 1).
- HLM phases historically used many **`kill -TERM`** restarts on :3001; several `/tmp/hlm_dev_3001_*.log` show **graceful** uvicorn shutdown after TERM (e.g. F0A log, PID 1069079).

**Not evidenced:**

- Exact PID at time of death (F0D report cites **1107807**; no matching shutdown line in retained logs).
- Crash traceback as final event on :3001.
- Cursor session / terminal closure for the last running instance.

**Assessment (conservative):**

| Hypothesis | Supported? |
|------------|------------|
| SIGTERM during prior HLM work | **Sometimes** (many documented TERM cycles; not for final 30.11 20:13→01.12 gap) |
| Abrupt termination without graceful uvicorn log | **Yes** (log gap; consistent with SIGHUP/SIGKILL/parent exit — **mechanism not proven**) |
| Missing durability (no systemd; not all restarts used `setsid`) | **Yes** as structural risk (P2E documented); fixed **this** recovery with `setsid -f` |
| Process crash | **Not shown** in logs |
| OOM kill | **Not shown** |

---

## 8. Optional follow-up — process supervision (not installed)

A small **user systemd unit** or **supervisord** program could:

- `ExecStart=…/run_hlm_dev_dashboard.sh` with `WorkingDirectory=…/spread_hlm_rebuild_dev`
- `EnvironmentFile=…/dashboard/.env.hlm_dev` (+ optional `HLM_DEV_PROD_SESSIONS_PATH`)
- `Restart=on-failure`, `KillSignal=SIGTERM`

Would prevent future 503s when the dev uvicorn exits overnight. **No unit was installed in Phase 3.**

---

## 9. Operator next steps

1. Hard reload: **http://dash.immotel.de:8080/developer-charts/live-charts/research** (logged-in prod session).
2. Confirm HLM panel, saved lines, manual-sim lab (F0D) in browser.
3. Report `HLM_DEV_RECOVERY_BROWSER_VERIFIED` when satisfied.

---

**STOP** — No further automation in this phase.