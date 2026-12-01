# HLM LIVE P6 — Production & REAL Execution Readiness Report

**Status:** `HLM_LIVE_P6_PRODUCTION_CANDIDATE_READY_EXECUTION_LOCKED`  
**Worktree:** `/home/telgenbuescher/projects/spread_hlm_live_dev`  
**Branch:** `feature/hlm-live-execution-v1`  
**Date:** 2026-12-01  
**Production dashboard (target):** `spread_recovery_hedge_short_dev` @ `35e3a1ee` (`feature/ema-touch-structure-v2`), port **3000**, URL `http://dash.immotel.de:8080/live-charts/research?`  
**Canonical orders repo:** `/home/telgenbuescher/projects/orders_hlm_dev` @ **f911d2ce**

---

## 1. P5C recovery commit and remote tag

| Item | Value |
|------|--------|
| Commit | **c8eec1ee** — *HLM LIVE P5C: V1 technical acceptance, mock UI, close-25 gate* |
| Tag | `candidate-hlm-live-p5c-browser-uat-locked-20261201` |
| Remote | Verified on `origin/feature/hlm-live-execution-v1` |

P6 changes in this worktree are **local (uncommitted)** unless otherwise noted.

---

## 2. Production baseline (current HEAD)

| Check | Result |
|-------|--------|
| Repo | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Branch | `feature/ema-touch-structure-v2` |
| HEAD | `35e3a1ee` (docs: P5E CSS restoration report) |
| `hlm_live_*.py` in prod | **0 files** (LIVE layer exists only on `feature/hlm-live-execution-v1`) |
| Core HLM sim/worker | ~48 `hlm_*.py` modules present (unchanged simulator path) |

**Integration rule (P6):** Do **not** wholesale replace production dashboard. Cherry-pick **only** the LIVE layer (`hlm_live_*`, service routes, template/JS deltas, ownership helpers) onto current production HEAD after merge review. Preserve concurrent prod work (ATR, OPI, pools, orderbook, multi-chart).

**Candidate file set to port (~33 modules):** all `dashboard/research_charts/hlm_live_*.py`, `hlm_live_p6_*`, `hlm_cross_bot_cancel_scope_v1.py`, P5C JS/template, API mock+real routes, tests `test_hlm_live_p*.py`, `fixed_cycle_hedge_bot/order_cancel_scope_v1.py`, `fixed_cycle_hedge_bot/hlm_symbol_execution_guard_v1.py`, watchdog selective-cancel patches.

---

## 3. Priority 1 — Ownership / Fast Execution isolation

### Verified call chains

| Caller | Mechanism | HLM impact |
|--------|-----------|------------|
| `safety_order_watchdog.py` (short + 100_50) | Was `POST /v5/order/cancel-all` via `cancel_all_orders` | **Patched (P6):** if `hlm_live_active_for_symbol(symbol)` → `cancel_open_orders_preserving_hlm` (per-order cancel, **skips** `orderLinkId` starting with `hlm-setup:`) |
| `fixed_cycle_hedge_bot` strategy | `_cancel_all_orders_after_exit` → `cancel_all_orders` | **Unchanged** — still account-wide cancel on symbol; **blocker** when HLM live on same symbol |
| `bybit_order_manager.cancel_all_orders_complete` | Bybit **cancel-all** endpoint (no link filter) | **Unchanged** in vendor; HLM must avoid invoking on shared symbols |
| HLM worker | `hlm_fast_execution_v1` → `hlm_worker_ownership_v1` | Foreign / unknown links → **quarantine** |

### P6 implementation

- `fixed_cycle_hedge_bot/order_cancel_scope_v1.py` — selective cancel helper + tests  
- `fixed_cycle_hedge_bot/hlm_symbol_execution_guard_v1.py` — reads `HLM_SYMBOL_GUARD_PATH` or `{HLM_DEV_USER_DATA_DIR}/hlm_active_live_symbols.json`  
- `dashboard/research_charts/hlm_cross_bot_cancel_scope_v1.py` — HLM vs bot partition rules  
- Tests: `test_hlm_live_p6_ownership_v1.py` (**4 passed**, no network)

### Gate status

| Test intent | Status |
|-------------|--------|
| HLM fill must not trigger foreign cancel of HLM follow-ups | **PASS** (mock + scope logic; watchdog selective path) |
| Foreign safety cancel must not cancel HLM orders when guard active | **PASS** (unit + partition) |
| HLM must not cancel foreign orders | **PASS** (`hlm_cancel_candidates`, emergency mock P5C) |
| MLB/MSB / fixed_cycle **cancel-all** on same symbol with HLM live | **BLOCKED** — strategy paths still use cancel-all |
| Manual Long/Short box unchanged | **NOT re-tested in P6** (no MLB code change) |

**Conclusion:** Minimal watchdog isolation is **implemented and tested**; full account safety requires **symbol guard + avoiding cancel-all** in remaining bots/strategy before live money.

---

## 4. Priority 2 — REAL execution path (writes still locked)

### Mock vs REAL separation

| Layer | Role | Exchange writes |
|-------|------|-----------------|
| Simulator | Unchanged | 0 |
| LIVE preview / prepare | `hlm_live_transfer_v1`, `hlm_live_order_prepare_v1` | 0 |
| Mock session | `LiveMockSession`, `MockExchangeBook` | 0 (mock_write_count only) |
| **P6 REAL bridge** | `HlmLiveRealBridge` + `hlm_live_p6_real_gate_v1` | **0** |

### Dual consent gate (fail-closed)

```text
HLM_LIVE_USER_REAL_ARMED=1  AND  HLM_LIVE_REAL_WRITES=1
```

Both required for any future submit (`assert_p6_exchange_writes_forbidden` on submit helpers).

`live/start` returns **`start_real_blocked_payload`** with optional **`execution_plan`** (`plan_only: true`, steps reference canonical `BybitOrderManager` / `exchange_adapter` / `reconcile` from **orders_hlm_dev@f911d2ce**).

### Canonical components reused (no second engine)

- Prepare: `hlm_live_conditional_prepare_v1`, `hlm_live_qty_state_v1`, `hlm_live_order_state_matrix_v1`  
- Drag: `hlm_live_hedge_line_drag_sync_v1`  
- Exit C&R: `hlm_exit_cancel_replace_v1` (`run_cancel_replace_prepare` — terminal confirm phases documented)  
- Trading stop prepare: `hlm_exit_trading_stop_v1`  
- Worker ingest: `hlm_worker_engine_v1`, `hlm_execution_merge_v1`, `hlm_worker_ws_v1`  
- Emergency: `hlm_emergency_v1`, P5B mock emergency (REAL adapter TBD on arm)

**Not yet wired:** live `submit_*` calling `BybitLiveExchangeAdapter` with `wait_for_order_rest` terminal confirmation — **by design in P6** (plan-only).

---

## 5. Exchange confirmation lifecycle

| Stage | Mock (V1) | P6 REAL plan |
|-------|-----------|----------------|
| Submit | Immediate book row | `BybitOrderManager` + adapter `_guard_writes` |
| Ack | Same tick | REST response + **reconcile** (`reconcile.py`) |
| Trading stop terminal | Mock `trading_stops` status | **Explicit gap:** requires live WS/REST confirm (not executed in P6) |
| Cancel pending → terminal | Mock status fields | `run_cancel_replace_prepare` phases 4–5 |
| Unknown / timeout | `reconcile_positions` mock | Canonical retry/reconcile only (no blind re-place) |

---

## 6. Production integration candidate (not deployed)

1. Create isolated worktree from **production HEAD** `35e3a1ee`.  
2. Merge/cherry-pick **LIVE file list** from `feature/hlm-live-execution-v1` @ **c8eec1ee** + P6 local delta.  
3. Resolve **only** conflicts in shared files (`api.py`, `research_charts.html`, `hlm_hedge_manager_v1.js`, `hlm_dev_runtime_v1.py` if touched).  
4. Enable on production host via env (no new URL):  
   - `HLM_LIVE_PREVIEW_ENABLED=1`  
   - `HLM_LIVE_MOCK_EXECUTION=0` for REAL path tests later  
   - **Do not** set `HLM_LIVE_REAL_WRITES` until user sign-off  
5. Run production-side `pytest dashboard/research_charts/tests/test_hlm_*.py` + smoke on pools/OPI/ATR.

**Not done in P6:** No push to production repo, no port 3000 restart, no Apache change.

---

## 7. Regression

```text
pytest research_charts/tests/test_hlm_*.py
→ 261 passed, 2 failed (known dev-only nginx + dash_shim)
→ 261/263 effective
```

Plus P5C matrix tests, P6 ownership + bridge tests.  
Golden: **6** worker fills; **11/11** `test_hlm_p5a_combined_be_v1.py`.  
**Actual exchange writes during P6 implementation: 0.**

`MASTER_PLAN.md` SHA unchanged: `98a292cd15bdea915f0753433e060b4676a6a3efbeebbdee6cf55a1caa59720d`.

---

## 8. Read-only Bybit preflight

- API: `POST /api/research/hlm/live/real/preflight`  
- Module: `hlm_live_preflight_v1.build_real_preflight`  
- Uses existing `hlm_bybit_readonly_v1` when `HLM_DEV_MODE=1`, `HLM_PRIVATE_READ_ENABLED=1`, sandbox credentials  
- Includes **min planned long qty** analysis for 50% / 25% hedge actions (`qty_step`, `min_order_qty`)  
- **No positions opened**, no adoption of foreign positions

---

## 9. Remaining security blockers (before REAL money)

1. **fixed_cycle / vendor `cancel-all`** on symbols with active HLM (`hlm_live_active_for_symbol`).  
2. **REAL submit** + **trading-stop terminal** confirmation on Bybit demo/testnet.  
3. **Symbol guard** must be set when user arms REAL (`write_guard_symbol`).  
4. **Cross-bot position ownership** (no second controller on same symbol) — operational policy + guard file.  
5. **Personal browser UAT** on production URL (§13) after candidate merge.  
6. **Dual consent** env vars + explicit START REAL confirmation in UI (existing button only).

---

## 10. Production deployment plan (after user approval)

1. Backup production checkout + DB/user-data snapshot.  
2. Apply candidate merge to `feature/ema-touch-structure-v2` in **staging worktree**.  
3. Regression 261/263 + spot-check chart features.  
4. Deploy with execution flags **off**.  
5. Enable preview on `dash.immotel.de:8080` only.  
6. User preflight → user sets arm flags on server → supervised REAL test (small size).

---

## 11. Rollback plan

1. `git revert` merge commit or reset branch to pre-merge tag.  
2. Restart dashboard process (user-operated).  
3. Clear `hlm_active_live_symbols.json` guard.  
4. Unset `HLM_LIVE_*_ARMED` / `HLM_LIVE_REAL_WRITES`.  
5. Verify watchdog reverts to legacy cancel-all (if guard cleared).

---

## 12. Personal live money test flow (prepared, not executed)

1. SIM setup → LIVE preview prepare → review plan + preflight.  
2. Set server env consent (operator only).  
3. START REAL (single explicit action).  
4. Verify long + hedge on Bybit; add/move/delete lines; confirm cancel/replace.  
5. Real fill → BE/TP/SL; manual exit drag; next fill → auto realignment.  

**No automated real-money tests run in P6.**

---

## End status

`HLM_LIVE_P6_PRODUCTION_CANDIDATE_READY_EXECUTION_LOCKED`

STOP — no production publish, no real orders, no REAL gate activation without separate user approval.