# HLM_PREPARE_MARKET_LIMIT_FIX_DEPLOYED_TEST_READY

**Deploy time:** 2026-12-08 ~10:57 CET  
**Candidate:** `ae71cd88` — Market PREPARE uses public last-price reference; limit price field always visible  
**Previous production runtime:** `2e5fdf54` (MainPID **3571874**)  
**New MainPID:** **3577283** (`files/post_deploy_mainpid.txt`)

No REAL orders submitted during deploy. Session disk not mutated by deploy/restart.

---

## 1. Regression

| Run | Environment | Result |
|-----|-------------|--------|
| Canonical bundle `hlm_run_regression_bundle.sh` | `-u HLM_TRADE_COORDINATOR_ENFORCEMENT` | **421 passed**, 13 deselected (`files/regression_bundle.txt`) |

---

## 2. Exchange + session preflight

| Check | Pre | Post |
|-------|-----|------|
| Long / short | **0 / 0** | **0 / 0** |
| Open orders | **0** | **0** |
| `real_session_active` (disk) | **false** | **false** |
| `entry_submit_status` | **ENTRY_POSITION_FLAT_RECONCILED** | **ENTRY_POSITION_FLAT_RECONCILED** |
| `trade_generation` | **2** | **2** |
| Worker ledger (session doc) | **{}** | **{}** |
| Worker WS | connected + authenticated | connected + authenticated |
| `preflight_ok` | **true** | **true** |

Snapshots: `files/exchange_readonly_snapshot_pre.json`, `files/exchange_readonly_snapshot_post.json`

---

## 3. Backup + rollback

| Artifact | Location |
|----------|----------|
| State backup | `files/state_backup/` |
| SHA256 | `files/sha/backup_sha256.json` |
| Systemd drop-ins | `files/systemd_dropins/` |
| Pre/post MainPID + env | `files/pre_deploy_*`, `files/post_deploy_*` |

**Code rollback:** `2e5fdf54` or tag `HLM_PRE_ENTRY_ACCOUNTING_FIX_DEPLOYED_TEST_READY`.  
**Forward-fix tag:** `HLM_PREPARE_MARKET_LIMIT_FIX_DEPLOYED_TEST_READY`.

---

## 4. Deployed code delta vs `2e5fdf54`

- SIM `prepare_entry`: Market ignores operator limit/fill input; uses `fetch_linear_last_price_public` when no assumed fill.
- Trading panel: limit price always visible; Market prepare omits `assumed_fill_price` from POST.
- Static cache buster: `hlm-prepare-market-limit-ui-20261208` in `research_charts.html`.

---

## 5. Environment preserved (post MainPID)

- `HLM_EXECUTION_TRACE_MODE=FULL` (+ queue/retention drop-ins)
- `HLM_TRADE_COORDINATOR_ENFORCEMENT=1` / `HLM_TRADE_COORDINATOR_SHADOW=1`
- `HLM_LIVE_REAL_WRITES=1` / `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_HEDGE_EXECUTION_ENABLED=1` (+ partial TP / close-rest / re-hedge native amend)
- `POOLS_OB_DELTA_BOT_ROOT` / pool batch drop-ins unchanged

See `files/post_deploy_mainpid_environ.txt`.

---

## 6. Post-deployment verification

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| MainPID ↔ :3000 listener | **3577283** match |
| Startup exchange writes (journal since restart) | **none** |
| Worker | **started**; status **online**; WS **connected** + **authenticated** |
| `last_execution_fault` | **none** |
| Template cache buster | `hlm-prepare-market-limit-ui-20261208` (on-disk template) |

**Operator:** hard-refresh Research UI so the new `hlm_hedge_manager_v1.js` buster loads.

---

## 7. Operator test

1. Entry type **Market**, qty set, **no** limit required → **PREPARE LONG** succeeds (no `fill/limit price required`).
2. Toggle **Limit** → limit field still visible with preserved value; Limit without price blocked client-side.
3. After market fill, green entry line uses **confirmed exchange fill** (unchanged WS fill path).