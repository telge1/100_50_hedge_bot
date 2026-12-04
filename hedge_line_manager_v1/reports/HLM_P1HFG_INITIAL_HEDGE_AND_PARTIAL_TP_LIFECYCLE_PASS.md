# HLM P1HF-G — Initial hedge open 50% + first partial TP (Variant A)

**Status:** `HLM_P1HFG_INITIAL_HEDGE_AND_PARTIAL_TP_LIFECYCLE_PASS`  
**Entry freeze (preserved):** `stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`  
**Production:** unchanged · **no restart** · autonomous worker **observe-only** · `HLM_HEDGE_EXECUTION_ENABLED` default **off**  
**Lab U Market REAL:** still **MOCK_VERIFIED** — personal Mainnet TP proof required before auto hedge on production PID

---

## 1. Decision (Variant A)

| Step | API | Lab |
|------|-----|-----|
| Initial hedge | `POST /v5/order/create` conditional short stop market | **C** |
| First partial TP | `POST /v5/position/trading-stop` partial, `tpOrderType: Market` | **U** |

No Variant B (attached TP on create). No close-rest, re-hedge, combined BE, or further cycles in this phase.

---

## 2. Safety gates

| Gate | Default | Effect |
|------|---------|--------|
| `HLM_HEDGE_EXECUTION_ENABLED` | **0** | No hedge open / partial TP writes |
| `HLM_AUTONOMOUS_OBSERVE_ONLY` | **1** (prod) | Worker path: 0 exchange writes |
| `HLM_LIVE_USER_REAL_ARMED` + `HLM_LIVE_REAL_WRITES` | personal REAL entry only | **Does not** imply hedge execution |
| Confirmed `long_qty > 0` | required | Blocks hedge submit without position |
| Trigger already crossed | `HEDGE_TRIGGER_ALREADY_CROSSED` | **No** market fallback |

Module: `hlm_hedge_execution_gate_v1.py`

---

## 3. State machine (`hlm_hedge_lifecycle_v1.py`)

**Hedge:** `HEDGE_PREPARED` → `HEDGE_SUBMITTING` → `HEDGE_PENDING_TRIGGER` → `HEDGE_PARTIALLY_FILLED` / `HEDGE_FILLED` · terminal: `HEDGE_REJECTED`, `HEDGE_UNKNOWN`, `HEDGE_TRIGGER_ALREADY_CROSSED`

**First TP:** `TP_SUBMITTING` → `TP_ACTIVE` · terminal: `TP_FILLED`, `TP_REJECTED`, `TP_UNKNOWN` (no blind retry on UNKNOWN)

Session persistence: `real_session.hedge_lifecycle_p1hfg`

---

## 4. Quantity rules

- **Hedge open:** `net = round_down(0.5 × confirmed_long − short_filled − pending_hedge_open_orders, qtyStep)`
- **First partial TP:** `0.5 × cumulative initial hedge fill` (price from **hedge_close_25** line)
- Example: long 400 → hedge 200 → TP **100** → short remainder **100**
- Min notional / qtyStep blockers surfaced; no double hedge / double TP idempotency via session flags

---

## 5. Canonical payloads

**Hedge (Lab C)** — `build_short_stop_market_conditional` / `CentralOrderOperations.short_stop_market_conditional`:

- `category: linear`, `side: Sell`, `orderType: Market`, `positionIdx: 2`, `triggerDirection: 2`, `triggerBy: LastPrice`, `timeInForce: IOC`, `reduceOnly: false`, `closeOnTrigger: false`, `qty`, `triggerPrice` (manual hedge open line)

**Partial TP (Lab U)** — `set_short_take_profit_partial`:

- `positionIdx: 2`, `tpslMode: Partial`, `takeProfit` (manual close-25 line), `tpSize`, `tpOrderType: Market`, `tpTriggerBy: LastPrice`

---

## 6. Integration

- **REAL START:** long entry only (unchanged); hedge params prepared via existing prepare APIs
- **Worker bridge:** `process_p1hfg_tick` when `hedge_execution_writes_allowed()` and not observe-only
- **Deferred submit:** gated; `hedge_open_50` / `hedge_close_25` auto-defer disabled when P1HF-G gate on (orchestrator owns both)
- **UI:** `hlm_hedge_manager_v1.js` shows `hedge_state` / `tp_state` from session
- **Observe diagnostics:** `hedge_readiness` includes gate + `p1hfg_plan`

---

## 7. Fake E2E

Suite: `test_hlm_p1hfg_initial_hedge_partial_tp_v1.py` (**11** cases) — network guard, isolated state, mock gate on.

Scenarios covered: full/partial qty math, trigger crossed, hedge+TP lifecycle, gate off, no long, entry-only, orphan short, cancel plan listing.

---

## 8. Regression

| Suite | Result |
|-------|--------|
| P1HF-G | **11/11** |
| P1HF-E + P1HF-D + P1HF-B + P1HE-G* entry freeze bundle | **52/52** (unchanged) |
| **Combined with P1HF-G** | **63/63** |

---

## 9. Risks / follow-up

- Pre-placed hedge conditional may still trigger after external long flat (documented race; cancel plan helper, no atomic exchange dependency)
- `SHORT_WITHOUT_LONG` critical state blocks further opens; no auto emergency close
- Enable production hedge only after explicit `HLM_HEDGE_EXECUTION_ENABLED=1` **and** operator approval **and** Lab U REAL proof
- Restart / deploy **not** executed in this phase

---

## 10. Files (primary)

- `hlm_hedge_execution_gate_v1.py`, `hlm_hedge_lifecycle_v1.py`, `hlm_hedge_execution_v1.py`, `hlm_hedge_execution_timing_v1.py`
- `hlm_live_real_worker_bridge_v1.py`, `hlm_live_real_session_v1.py`, `hlm_live_deferred_submit_v1.py`, `hlm_live_qty_state_v1.py`
- `hlm_autonomous_hedge_readiness_v1.py`, `hlm_live_service_v1.py`
- `static/js/research/hlm_hedge_manager_v1.js`
- `tests/test_hlm_p1hfg_initial_hedge_partial_tp_v1.py`