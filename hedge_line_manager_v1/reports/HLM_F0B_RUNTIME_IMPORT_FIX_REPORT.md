# HLM-F0B — Runtime Canonical Import Fix Report

**Status:** Fix implemented and verified via **authenticated HTTP APIs** on live Developer Dashboard `:3001`. **No in-browser UI walkthrough** in this run.  
**Repository:** `spread_hlm_rebuild_dev`  
**Production `:3000`:** untouched.

## 1. Root cause (proven)

### Observed symptom

Browser / panel: `Simulation: No module named 'research.manual_long_box_live_sync_v1'` → HLM panel empty, Prepare Long broken, estimate/tick paths failing.

### Running process (before restart)

| Check | Value |
|--------|--------|
| Listener | `127.0.0.1:3001` |
| PID (old) | `1069079` — `spread_recovery_hedge_short_dev/.venv/bin/python app.py` |
| CWD | `/home/telgenbuescher/projects/spread_hlm_rebuild_dev/dashboard` |
| `HLM_DEV_POOLS_ROOT` | `/home/telgenbuescher/projects/orders_hlm_dev` |
| `PYTHONPATH` (launcher) | `${ORDERS_ROOT}:$ROOT:$DASH:…` (orders first **insufficient alone**) |

### Mechanism

1. Canonical Manual Long Box code lives under  
   `/home/telgenbuescher/projects/orders_hlm_dev/research/manual_long_box_live_sync_v1/`.
2. `spread_hlm_rebuild_dev/research/__init__.py` is a **regular** Python package (`research`).
3. With both trees on `sys.path`, `import research` resolves to the **dashboard worktree**, not `orders_hlm_dev`, even when `orders_hlm_dev` is `sys.path[0]` (non–namespace-package shadowing).
4. Imports such as `research.manual_long_box_live_sync_v1.order_settings.price_tick` then fail with `No module named 'research.manual_long_box_live_sync_v1'`.
5. Manual Simulation Lab depends on this path indirectly via `hlm_instrument_precision_v1.round_trade_price` (Prepare Long, estimate, line fills) — **canonical tick math only**, not live order submission (`assert_exit_exchange_writes_forbidden` on sim paths).

**Reproduction (conceptual):** insert spread repo root on `sys.path`, `import research` → `__file__` under `spread_hlm_rebuild_dev/research/__init__.py`.

## 2. Fix strategy

| Approach | Used? |
|----------|--------|
| Copy / second order engine | **No** |
| Dummy modules / suppressed import errors | **No** |
| Permanent global `sys.path` surgery | **No** (scoped only) |
| **`canonical_price_tick_module()`** — load `orders_hlm_dev/.../price_tick.py` by absolute path (no MLB package `__init__`) | **Yes** — sim tick rounding |
| **`canonical_research_import_scope()`** — temporarily remove shadowing `research` paths, prepend pools root, purge `research*` from `sys.modules`, restore after import | **Yes** — MLB order_settings / controller |
| Decorator on `manual_long_box_orders_v1` entrypoints | **Yes** |
| `warm_canonical_hlm_imports()` at router build (dev mode) | **Yes** |
| Launcher `PYTHONPATH` with `ORDERS_ROOT` first | **Yes** (necessary, not sufficient) |

### Canonical tick path (runtime)

`/home/telgenbuescher/projects/orders_hlm_dev/research/manual_long_box_live_sync_v1/order_settings/price_tick.py`

## 3. Changed files

| File | Change |
|------|--------|
| `dashboard/research_charts/hlm_dev_runtime_v1.py` | `canonical_price_tick_module`, `canonical_research_import_scope`, `warm_canonical_hlm_imports` |
| `dashboard/research_charts/hlm_instrument_precision_v1.py` | Tick rounding via file-loaded canonical `price_tick` (no MLB package import) |
| `dashboard/research_charts/manual_long_box_orders_v1.py` | `_canonical_mlb_import` decorator + scoped imports |
| `dashboard/research_charts/hlm_bybit_readonly_v1.py` | Scoped config/credentials imports |
| `dashboard/research_charts/hlm_worker_ws_v1.py` | Scoped `load_dotenv_chain` |
| `dashboard/research_charts/api.py` | Dev startup `warm_canonical_hlm_imports()` |
| `scripts/run_hlm_dev_dashboard.sh` | `PYTHONPATH` leads with `${ORDERS_ROOT}` |
| `dashboard/research_charts/tests/conftest.py` | Warm tick module in dev tests |
| `dashboard/research_charts/tests/test_hlm_f0b_canonical_import_v1.py` | **New** — shadow + scope + file-loader tests |
| `dashboard/research_charts/hlm_setup_ledger_v1.py` | **Flaky F0 fix:** replay sort tie-break by fill list index when timestamps share the same UTC second |

## 4. Simulation isolation (unchanged guarantees)

- Sim lab uses `assert_exit_exchange_writes_forbidden()` on mutating sim entrypoints.
- Dev dashboard: `HLM_DEV_ORDERS_ENABLED=1` remains forbidden (`assert_orders_sandbox`).
- Canonical MLB imports are used for **sizing/config** and tick alignment where needed; sim prepare/estimate does **not** place exchange orders.
- Tick normalization uses direct `price_tick.py` load — no `sync_engine` / order placement.

## 5. Flaky tests (HLM-F0)

**Cause (proven):** `replay_ledger` sorted fills by `(timestamp, execution_id)` only. Sim fills use second-granularity `_utc()` timestamps; when multiple fills share the same second, **random `execution_id` lex order** could apply `HEDGE_CLOSE_25` before `HEDGE_OPEN_50` → `close short exceeds position`. Intermittent 1–2 failures depending on RNG.

**Fix:** Sort key `(timestamp, list_index, execution_id)` (and same for `replay_ledger_prefix`).

## 6. Regression tests

Command (five **separate processes**):

```bash
HLM_DEV_MODE=1 HLM_DEV_POOLS_ROOT=/home/telgenbuescher/projects/orders_hlm_dev \
  pytest dashboard/research_charts/tests/test_hlm*.py -q
```

| Run | Result |
|-----|--------|
| 1 | **160 passed** |
| 2 | **160 passed** |
| 3 | **160 passed** |
| 4 | **160 passed** |
| 5 | **160 passed** |

(158 baseline HLM tests + 2 new F0B import tests.)

## 7. Developer Dashboard deployment

| Item | Value |
|------|--------|
| Action | Stopped PID `1069079`, started via `scripts/run_hlm_dev_dashboard.sh` |
| **New PID** | **`1081476`** (uvicorn `app.py`) |
| Health | `GET /api/health` → **200** |
| Bind | `127.0.0.1:3001` |
| `HLM_DEV_MODE` | `1` |

## 8. Runtime API verification (authenticated curl, prod session bridge)

Session: `HLM_DEV_PROD_SESSIONS_PATH` (cookie bridge); **no session secrets recorded here**.

| API | HTTP | Result |
|-----|------|--------|
| `GET /api/research/hlm/status?symbol=DOGEUSDT` | 200 | `success`, symbol/mode/lines/position present; **no** `No module named research.manual_long_box…` |
| `GET /api/research/hlm/sim/status?symbol=DOGEUSDT` | 200 | `simulation_mode`, `order_execution_disabled`, fill metadata |
| `GET /api/research/hlm/sim/entry/estimate?…&price=0.057913` | 200 | `order_price` tick-normalized (`price_normalized`) |
| `GET /api/research/hlm/instrument?symbol=DOGEUSDT` | 200 | tick/qty metadata |
| `POST /api/research/hlm/sim/entry/prepare` (Limit `0.057913`) | 200 | `ok: true`, `PREPARED_SIM`, `limit_price: 0.05791`, `mode: MANUAL_LAB_PREPARED`, **3** action lines retained in snapshot |

**Note:** Prepare used live dev `DOGEUSDT` manual-lab state (pending entry only; no fill/clear in this run). Existing user hedge lines were not deleted.

**Browser verification:** **PENDING** — not claimed.

## 9. Remaining blockers

| Blocker | Notes |
|---------|--------|
| Browser hard-reload after cache buster | Recommended to confirm panel/overlays visually after F0A+F0B JS |
| Optional `sim/entry/cancel` | If operator wants to drop runtime-verify `PREPARED_SIM` pending entry on DOGE |

## 10. Out of scope (honored)

- No commit / push  
- No prod `:3000` restart  
- No ATR / OPI / Market Activity / pool landscape changes  
- No live orders  

**STOP.**