# HLM LIVE P7A — Production Integration & REAL Execution Report

**Status:** `HLM_LIVE_P7A_PRODUCTION_DEPLOYED_REAL_EXECUTION_LOCKED`  
**Date:** 2026-12-01

---

## 1. P6 recovery commit and remote tag

| Item | Value |
|------|--------|
| Commit | **da87505c** — *HLM LIVE P6: ownership isolation and real execution bridge preparation* |
| Tag | `candidate-hlm-live-p6-real-bridge-locked-20261201` (remote verified) |
| P7A dev commit | **03fc1c4e** on `feature/hlm-live-execution-v1` |

---

## 2. Ownership isolation (completed + tested)

| Path | Change |
|------|--------|
| `safety_order_watchdog.py` (short + 100_50) | Selective cancel when `hlm_live_active_for_symbol` |
| `fixed_cycle_strategy.py` | `_cancel_all_orders_after_exit` + post-exit cleanup → `cancel_symbol_orders_for_bot_safety` |
| `fixed_cycle_hedge_bot/cleanup.py` | Same guard |
| `order_cancel_scope_v1.py` | `cancel_open_orders_preserving_hlm`, `cancel_symbol_orders_for_bot_safety` |
| HLM worker | Existing `hlm-setup:*` quarantine unchanged |

**Tests:** `test_hlm_live_p6_ownership_v1.py`, `test_hlm_live_p7a_real_execution_v1.py::test_fixed_cycle_strategy_cancel_scope` — **PASS**

**Residual:** Vendor `cancel_all_orders_complete` (Bybit cancel-all API) still exists but HLM live paths avoid invoking it on guarded symbols.

---

## 3. REAL execution call chain (implemented, locked)

| Layer | Module | P7A state |
|-------|--------|-----------|
| Gate | `hlm_live_p6_real_gate_v1.py` | Dual consent: `HLM_LIVE_USER_REAL_ARMED` + `HLM_LIVE_REAL_WRITES` |
| Plan | `hlm_live_real_bridge_v1.py` | Full start/line/exit **plans** |
| Execute | `hlm_live_real_execution_v1.py` | `submit_prepared_order`, `cancel_setup_order`, `reconcile_positions`, `wait_for_order_rest` (canonical reconcile) |
| Preflight | `hlm_live_preflight_v1.py` + `POST …/live/real/preflight` | Read-only; min qty for DOGE |
| Start API | `live/start` | Returns `execution_plan`, **blocked** |

**Actual exchange writes in P7A:** **0** (gate closed).

**NOT_YET_LIVE_VERIFIED:** Live submit/cancel/trading-stop on Bybit demo/testnet until user arms and runs §17 checklist.

---

## 4. Production integration

| Item | Value |
|------|--------|
| Repository | `/home/telgenbuescher/projects/spread_recovery_hedge_short_dev` |
| Pre-deploy tag | `recovery-pre-hlm-p7a-20261201` |
| Integration branch | `feature/hlm-live-p7a-production` |
| Commit | **516b57a2** |
| Base (prior HEAD) | `35e3a1ee` |

**Integrated:**
- All `hlm_live_*` modules + P6/P7 ownership helpers  
- LIVE API routes (no public `/mock/*` routes in production `api.py`)  
- Hedge Manager JS with LIVE preview UI  
- Template: LIVE Preview section + **START REAL 🔒** (mock panel disabled via `__RESEARCH_HLM_MOCK_EXECUTION_ENABLED = false`)

**Not restarted in P7A:** Production process must reload code to serve new commit.

---

## 5. Production recovery & rollback

**Pre-deploy:** tag `recovery-pre-hlm-p7a-20261201` on production repo.

**Rollback:**
1. `git checkout feature/ema-touch-structure-v2` @ `35e3a1ee` (or revert `516b57a2`).  
2. Restart dashboard on port **3000**.  
3. Unset `HLM_LIVE_PREVIEW_ENABLED` / REAL arm flags on server.  
4. Clear `hlm_active_live_symbols.json` if present.

---

## 6. Deployment acceptance (observed)

| Check | Result |
|-------|--------|
| Public URL | [http://dash.immotel.de:8080/live-charts/research?](http://dash.immotel.de:8080/live-charts/research?) (target) |
| Local port 3000 | **LISTEN** pid **1673988** (pre-restart runtime — **new commit not loaded until restart**) |
| HTTP probe localhost:3000 | **401** (auth required — expected) |
| Mock API on production | **Not registered** in `api.py` |
| REAL gate | **Locked** (env flags unset) |

**Personal browser UAT:** **Not claimed** — user performs §17.

---

## 7. Regression

**Dev worktree** `feature/hlm-live-execution-v1` @ `03fc1c4e`:

```text
pytest research_charts/tests/test_hlm_*.py → 263 passed, 2 failed (dev-only nginx + dash_shim)
```

**Production worktree** (subset): `test_hlm_router_registered_v1.py` **PASS** after API splice fix.

Golden: **6** worker fills; **11/11** combined-be sim tests (unchanged).

---

## 8. Read-only preflight (DOGEUSDT)

Local analysis via `hlm_live_preflight_v1._min_planned_qty_for_hedge_actions('DOGEUSDT')` uses instrument meta when primed; on server run:

`POST /api/research/hlm/live/real/preflight` with `HLM_LIVE_PREVIEW_ENABLED=1`, `HLM_PRIVATE_READ_ENABLED=1` (no writes).

---

## 9. REAL gate status

| Flag | Production default |
|------|---------------------|
| `HLM_LIVE_PREVIEW_ENABLED` | **Off** until operator enables for dash.immotel.de |
| `HLM_LIVE_MOCK_EXECUTION` | **Off** (not exposed) |
| `HLM_LIVE_USER_REAL_ARMED` | **Off** |
| `HLM_LIVE_REAL_WRITES` | **Off** |

---

## 10. Personal REAL test preparation (user, after restart + env)

1. Enable `HLM_LIVE_PREVIEW_ENABLED=1` on production dashboard.  
2. Restart port **3000** to load **516b57a2**.  
3. SIM → LIVE preview → preflight → review plan.  
4. After explicit release: set arm flags → START REAL → verify Bybit (§17).

---

## End status

`HLM_LIVE_P7A_PRODUCTION_DEPLOYED_REAL_EXECUTION_LOCKED`

**STOP** — no `HLM_LIVE_USER_REAL_ARMED` / `HLM_LIVE_REAL_WRITES` without separate user approval. No orders from this phase.