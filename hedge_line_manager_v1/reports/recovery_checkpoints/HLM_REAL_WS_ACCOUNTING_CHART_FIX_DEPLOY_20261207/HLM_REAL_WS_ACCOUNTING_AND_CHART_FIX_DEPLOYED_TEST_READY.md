# HLM_REAL_WS_ACCOUNTING_AND_CHART_FIX_DEPLOYED_TEST_READY

**Deploy time:** 2026-12-07 ~21:35 EET  
**Candidate:** `2c1dadaf` — WS positionIdx inference + entry/hedge chart sync  
**Previous production:** `0052c48f` (MainPID **3427294**)  
**New MainPID:** **3443320**

No REAL orders submitted during deploy. No session `pending_intent` mutation.

---

## 1. positionIdx inference audit (ownership + explicit idx)

| Requirement | Verification |
|-------------|----------------|
| Inference only after **accepted** ownership | `hlm_worker_engine_v1.ingest_ws_message` calls `classify_event_ownership` and **`continue`** (quarantine) before `_try_apply` / `raw_to_setup_fill`. |
| Inference only when WS omits idx | `resolve_merged_position_idx`: uses `merged.position_idx` when **not null**; infers from **HLM fill action** only when null. |
| Explicit idx **not overridden** by inference | Runtime audit: explicit `positionIdx=2` + `MAIN_LONG_OPEN` → fill keeps idx **2** (not replaced by 1). |
| Conflicting explicit idx | Ledger `apply_fill` **rejects** wrong idx (`ValueError`); no silent correction to inferred idx. |

Code path: `hlm_execution_merge_v1.resolve_merged_position_idx` → `raw_to_setup_fill` (worker + merge book only after ownership `accepted`).

---

## 2. Regression (409/409)

| Run | Result |
|-----|--------|
| Bundle retry (`hlm_run_regression_bundle.sh`, HEAD `2c1dadaf`) | **409 passed**, 13 deselected |
| Playwright `test_hlm_simple_trading_panel_automatic_live_sync_e2e` (main repo + `node_modules`) | **PASS** standalone |
| Log | `recovery_checkpoints/.../files/regression_bundle.txt` |

Note: First bundle attempt had 408 passed + 1 flaky browser `fetch failed` (port race); **immediate retry 409/409**.

---

## 3. Preflight + backup

| Check | Result |
|-------|--------|
| Long / short (REST) | **0 / 0** |
| Open orders | **0** |
| `real_session_active` (disk) | **false** |
| Pending entry | **false** |
| UNKNOWN reconcile | **none** |
| Worker + private WS | **online / connected / authenticated** |
| `preflight_ok` | **true** |

Pre: `files/exchange_readonly_snapshot_pre.json`  
Backup: `files/state_backup/`, `files/sha/backup_sha256.json`, `files/systemd_dropins/`

---

## 4. Deployed code delta vs `0052c48f`

- `hlm_execution_merge_v1.py` — positionIdx inference; merge eligibility
- `hlm_worker_engine_v1.py` — accounting + entry fill persist
- `hlm_live_preview_sync_v1.py` — entry fill + hedge trigger sync
- `hlm_live_entry_overlay_v1.py` — market fill entry line
- `hlm_live_hedge_native_trigger_amend_v1.py` — confirmed amend preview/chart sync
- Tests + regression bundle entry

Amend-intent coordinator fix (**0052c48f**) unchanged.

---

## 5. Environment preserved

Drop-ins unchanged (`~/.config/systemd/user/dashboard.service.d/`).

Verified on MainPID **3443320**:

- `HLM_EXECUTION_TRACE_MODE=FULL`
- `HLM_TRADE_COORDINATOR_ENFORCEMENT=1`
- `HLM_TRADE_COORDINATOR_SHADOW=1`
- `HLM_LIVE_REAL_WRITES=1`
- `HLM_PRIVATE_READ_ENABLED=1`
- `POOLS_OB_DELTA_BOT_ROOT` unchanged

---

## 6. Post-deployment verification

| Check | Result |
|-------|--------|
| `dashboard.service` | **active** |
| Git HEAD (runtime tree) | **`2c1dadaf`** |
| `/api/health` (:3000) | **200** healthy |
| Exchange post-restart | **0/0**, **0** orders, `preflight_ok: true` |
| Startup exchange writes | **0** (read-only preflight only) |
| Worker | **online**; WS **connected** + **authenticated** |
| `last_execution_fault` | **none** |

Post: `files/exchange_readonly_snapshot_post.json`

---

## Operator

REAL test may proceed manually. Expect WS fills with null `positionIdx` to reach worker ledger once fast+full merge completes; market entry green line at confirmed fill; hedge chart label aligned after confirmed native trigger amends.

Rollback code: **`0052c48f`** or tag `HLM_REAL_WS_ACCOUNTING_AND_CHART_FIX_READY` (pre-deploy candidate tree).