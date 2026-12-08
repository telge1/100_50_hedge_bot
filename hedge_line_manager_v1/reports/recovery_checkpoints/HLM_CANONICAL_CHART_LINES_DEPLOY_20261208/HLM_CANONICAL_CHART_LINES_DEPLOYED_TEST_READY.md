# HLM_CANONICAL_CHART_LINES_DEPLOYED_TEST_READY

**Deploy time:** 2026-12-08 ~15:05 UTC+3  
**Feature candidate:** `f78459bd` (canonical REAL chart line exclusivity, preview preserve, drag hit-test, `re_hedge_real` exit parse)  
**Runtime HEAD:** `407fae45` (static cache bust for `chart.js` / parent JS only)  
**Previous production:** `ff82d83f` (MainPID **3595829**)  
**New MainPID:** **3615608**

No REAL orders submitted during deploy. Session disk not mutated by deploy/restart.

Browser acceptance pre-deploy: tag `HLM_CANONICAL_CHART_LINES_BROWSER_VERIFIED` on `f78459bd`.

---

## 1. Regression gate

| Run | Environment | Result |
|-----|-------------|--------|
| Canonical bundle (`hlm_run_regression_bundle.sh`) | `-u HLM_TRADE_COORDINATOR_ENFORCEMENT`, canonical unset hedge/rehedge flags | **423 passed**, 13 deselected |
| `test_hlm_real_automatic_chart_binding_v1.py` | same | **4 passed** |
| `test_hlm_canonical_chart_lines_v1.py` (`-k "not browser_e2e"`) | same | **5 passed** |
| **Total** | | **432 passed** (427 baseline + 5 new unit tests) |

Log: `files/regression_bundle.txt`

---

## 2. Pre-deploy confirmations

| Check | Result |
|-------|--------|
| Hardcoded hedge overlay qty **200 DOGE** | **Removed** — `hlm_live_hedge_overlay_v1` uses lifecycle / `order_map` or **—** |
| Panel ↔ chart price/qty | **order_map** + `merge_confirmed_exchange_metadata_on_action_lines` / preview preserve (unit + browser E2E) |
| Chart binding / drag trace | **`trace_chart_line_canonical`** at exclusivity, overlay append, adapter bind; existing FULL `HLM_EXECUTION_TRACE_MODE` unchanged |
| Browser E2E | **PASS** (`HLM_CANONICAL_CHART_LINES_BROWSER_VERIFIED`) |

---

## 3. Exchange + session pre/post

| Check | Pre | Post |
|-------|-----|------|
| Long / short | **0 / 0** | **0 / 0** |
| Open orders | **0** | **0** |
| `real_session_active` (disk) | **false** | **false** |
| `preflight_ok` | **true** | **true** |
| Worker WS | connected + authenticated | connected + authenticated |

Snapshots: `files/exchange_readonly_snapshot_pre.json`, `files/exchange_readonly_snapshot_post.json`

---

## 4. Backup + rollback

| Artifact | Location |
|----------|----------|
| State backup | `files/state_backup/` |
| SHA256 | `files/sha/backup_sha256.json` |
| Systemd drop-ins | `files/systemd_dropins/` |
| Pre/post MainPID + env | `files/pre_deploy_*`, `files/post_deploy_*` |

**Code rollback:** `ff82d83f` or tag `HLM_REAL_CHART_BINDING_FIX_DEPLOYED_TEST_READY`.  
**Forward-fix tags:** `HLM_CANONICAL_CHART_LINES_BROWSER_VERIFIED`, `HLM_CANONICAL_CHART_LINES_DEPLOYED_TEST_READY`.

---

## 5. Post-deployment verification

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| MainPID ↔ :3000 listener | **3615608** match |
| Pane `chart.js` cache buster | `hlm-canonical-chart-lines-20261208` |
| Parent `research_charts.js` / `hlm_hedge_manager_v1.js` buster | `hlm-canonical-chart-lines-20261208` |
| Startup exchange writes (journal, 5 min) | **none** |
| Worker | **online**; WS **connected** + **authenticated** |

---

## 6. Environment preserved (post MainPID)

See `files/post_deploy_mainpid_environ.txt` — includes `HLM_EXECUTION_TRACE_MODE=FULL`, coordinator enforcement, REAL production flags, `POOLS_OB_DELTA_BOT_ROOT`, pool batch drop-ins.

Automatic P1HFG execution chain unchanged.

---

## 7. Operator post-deploy note

Exchange flat — no live orange/violet lines until operator starts a REAL cycle (no automated orders per deploy policy). Expect one partial TP `hlm-exit` overlay + one promoted re-hedge line per bound order, native amend drags, no duplicate SIM hlines, no filled hedge-stop overlay.