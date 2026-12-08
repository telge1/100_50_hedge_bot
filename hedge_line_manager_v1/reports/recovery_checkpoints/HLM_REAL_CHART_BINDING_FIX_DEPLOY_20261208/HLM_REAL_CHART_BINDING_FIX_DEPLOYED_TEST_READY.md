# HLM_REAL_CHART_BINDING_FIX_DEPLOYED_TEST_READY

**Deploy time:** 2026-12-08 ~14:05 UTC+3  
**Candidate:** `ff82d83f` — automatic partial TP / re-hedge REAL chart binding + compact `h:` readiness ownership  
**Previous production runtime:** `a2c1f925` (MainPID **3586339**)  
**New MainPID:** **3595829**

No REAL orders submitted during deploy. Session disk not mutated by deploy/restart.

---

## 1. Regression gate

| Run | Environment | Result |
|-----|-------------|--------|
| Canonical bundle modules + `test_hlm_real_automatic_chart_binding_v1.py` | `-u HLM_TRADE_COORDINATOR_ENFORCEMENT`, canonical unset hedge/rehedge flags | **427 passed**, 13 deselected (`files/regression_bundle.txt`) |

| Enforcement ON slice | Modules | Result |
|----------------------|---------|--------|
| Chart binding + hedge gen + coordinator | `test_hlm_real_automatic_chart_binding_v1.py`, `test_hlm_worker_hedge_entry_link_generation_v1.py`, `test_hlm_trade_coordinator_p5_enforcement_v1.py` | **13 passed** |
| COLS simple browser harness (pytest) | `test_hlm_cols_v1_simple_verification_v1.py` | **1 passed** |

---

## 2. Exchange + session pre/post

| Check | Pre | Post |
|-------|-----|------|
| Long / short | **0 / 0** | **0 / 0** |
| Open orders | **0** | **0** |
| `real_session_active` (disk) | **false** | **false** |
| `preflight_ok` | **true** | **true** |
| Worker WS | connected + authenticated | connected + authenticated |

Snapshots: `files/exchange_readonly_snapshot_pre.json`, `files/exchange_readonly_snapshot_post.json`

---

## 3. Browser / productive UI (enforcement ON)

| Check | Result |
|-------|--------|
| Exchange flat, no active REAL session | Cannot show live orange/violet bound lines without a REAL cycle (no automated orders per deploy policy) |
| Binding contract | Covered by **427** bundle + **4** automatic chart-binding tests (drawing `HLM_REAL` / `ACTIVE`, `hlm_exit_kind`, hedge-open demote, duplicate DRAFT purge) |
| Readiness ownership | Compact `h:` links no longer flagged as foreign in `build_readiness` |
| COLS harness vs live `:3000` | **Pass** with coordinator enforcement **ON** |
| Authenticated `/api/research/hlm/status` | Requires login (401 unauthenticated); use panel after manual REAL session for line-level drag confirmation |

**Post-deploy manual REAL test (when operator starts a session):** expect one orange partial TP and one violet re-hedge at exchange prices, draggable via native amend, no duplicate DRAFT overlays, no false `EXCHANGE_POSITION_OR_ORDER_CONFLICT` on preview sync.

---

## 4. Backup + rollback

| Artifact | Location |
|----------|----------|
| State backup | `files/state_backup/` |
| SHA256 | `files/sha/backup_sha256.json` |
| Systemd drop-ins | `files/systemd_dropins/` |
| Pre/post MainPID + env | `files/pre_deploy_*`, `files/post_deploy_*` |

**Code rollback:** `a2c1f925` or tag `HLM_HEDGE_GENERATION_FIX_DEPLOYED_TEST_READY`.  
**Forward-fix tags:** `HLM_REAL_CHART_BINDING_FIX_READY`, `HLM_REAL_CHART_BINDING_FIX_DEPLOYED_TEST_READY`.

---

## 5. Deployed code delta vs `a2c1f925`

- `sync_automatic_real_chart_binding` on partial TP and re-hedge after P1HFG create (hedge-stop drawing pattern).
- Demote filled hedge-open chart line; purge duplicate SIM DRAFT hlines after bind.
- `order_belongs_to_setup` for readiness `non_hlm_open_orders` (compact `h:` links).
- Worker bridge persists preview after P1HFG tick.

Automatic execution chain unchanged.

---

## 6. Environment preserved (post MainPID)

- `HLM_EXECUTION_TRACE_MODE=FULL` (+ trace queue/retention drop-ins)
- `HLM_TRADE_COORDINATOR_ENFORCEMENT=1` / `HLM_TRADE_COORDINATOR_SHADOW=1`
- `HLM_LIVE_REAL_WRITES=1` / `HLM_LIVE_USER_REAL_ARMED=1`
- `HLM_PRIVATE_READ_ENABLED=1`
- `HLM_HEDGE_EXECUTION_ENABLED=1` (+ partial TP / close-rest / re-hedge native amend)
- `POOLS_OB_DELTA_BOT_ROOT` / pool batch drop-ins unchanged

See `files/post_deploy_mainpid_environ.txt`.

---

## 7. Post-deployment verification

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| `/api/health` | **200** |
| MainPID ↔ :3000 listener | **3595829** match |
| Startup exchange writes (journal since restart) | **none** (grep) |
| Worker | **online**; WS **connected** + **authenticated** |