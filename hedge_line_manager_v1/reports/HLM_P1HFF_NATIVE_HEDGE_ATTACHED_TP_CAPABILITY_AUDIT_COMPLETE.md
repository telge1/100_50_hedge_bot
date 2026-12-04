# HLM P1HF-F — Native hedge stop market + attached partial TP (capability audit)

**Status:** `HLM_P1HFF_NATIVE_HEDGE_ATTACHED_TP_CAPABILITY_AUDIT_COMPLETE`  
**Production (unchanged):** `b1b99fd1` · MainPID **2529005** · autonomous worker **observe-only**  
**Entry / WS-first recovery tags:** preserved (no moves)  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` · **Cursor exchange writes: 0**  
**Scope:** documentation + read-only code/doc review + isolated **fake-exchange** pytest (no lab UI REAL, no production edits)

---

## 0. Binding user rule (HLM)

| Rule | Audit finding |
|------|----------------|
| Hedge short **never** before **confirmed** long position on exchange | **Not enforced atomically by Bybit** on conditional create; must be enforced in **HLM + Lab preflight** (`long_qty > 0` REST/WS proof before submit). |
| Planned long qty **insufficient** | Matches `hlm_autonomous_hedge_readiness_v1` (uses **actual** `long_qty`) and design doc baseline. |
| Hedge target = **50 %** of confirmed long | `hedge_open_50` / `resolve_action_qty` (e.g. long 400 → hedge 200). |
| Long size 0 → **no** hedge open | Required gate; Lab blocks when HLM session files show pending/active (`lab.preflight.exchange_blocked`). |
| Parameters may be **prepared** at REAL START; **submit** only after fill | HLM `prepare_sell_stop_market_conditional` is `prepare_only`; live submit is separate execution path. |

---

## 1. Order Execution Lab (port 3003) — existing capabilities

**Runtime:** separate process (PID e.g. **2320855**), engine root = `spread_recovery_hedge_short_dev` → `fixed_cycle_hedge_bot.order_manager` via `order_engine`.

| Action | Function | Endpoint | Personal REAL matrix | Fake-exchange tests |
|--------|----------|----------|----------------------|---------------------|
| **C** | `short_stop_market_conditional` | `POST /v5/order/create` | **Placement YES** (idx 2) | **PASS** (`test_lab_payloads`, P7) |
| **H** | same as C (re-hedge link) | create | pending | **PASS** |
| **U** | `set_short_take_profit` (partial TP **Market**) | `POST /v5/position/trading-stop` | **U-M pending** · **U-L YES** | **PASS** (`test_lab_p7c_partial_tp`) |
| **F** | `set_short_take_profit_limit_partial` | trading-stop | pending | payload tests |
| **G** | reduce-only market close | create | hedge admin | P7 |
| **A/B** | long limit / market | create | YES | PASS |

**Lab safety:** `hlm_session_conflicts` / `exchange_blocked` when `real_session_active` or `pending_entry_session_active` on disk — **verified** (`test_hlm_pending_entry_blocker.py`).

**HLM hedge prepare (production code, read-only audit):** `hlm_live_conditional_prepare_v1.prepare_sell_stop_market_conditional` builds same shape as Lab **C** (`build_short_stop_market_conditional`, `positionIdx: 2`, `triggerDirection` **2** for line direction **down**).

**Not in Lab today:** combined **conditional stop + attached partial TP** on a single `order/create` (Variant B hedge A). No fake test or REAL matrix row.

---

## 2. Variant A — current design path (stop hedge, then partial TP)

**Example (long 400 DOGE filled):**

1. **Hedge open:** Short conditional stop market **200** DOGE (50 % long) — Lab **C**.
2. **After hedge fill confirmed:** Short partial TP market **100** DOGE (50 % of hedge) — Lab **U**.

### Step 1 — payload preview (MOCK_VERIFIED)

```json
{
  "category": "linear",
  "symbol": "DOGEUSDT",
  "side": "Sell",
  "orderType": "Market",
  "qty": "200",
  "positionIdx": 2,
  "triggerPrice": "<hedge_line_trigger>",
  "triggerBy": "LastPrice",
  "triggerDirection": 2,
  "timeInForce": "IOC",
  "reduceOnly": false,
  "orderLinkId": "<hlm hedge-open-50 link>"
}
```

Source: `order_engine.payload_builders.short_stop_market_conditional` · Lab action **C** · `REAL_ORDER_VERIFICATION_MATRIX` row **C**.

### Step 2 — payload preview (MOCK_VERIFIED; REAL U-M pending)

```json
{
  "category": "linear",
  "symbol": "DOGEUSDT",
  "positionIdx": 2,
  "tpslMode": "Partial",
  "takeProfit": "<tp_price>",
  "tpSize": "100",
  "tpTriggerBy": "LastPrice",
  "tpOrderType": "Market",
  "side": "Buy",
  "reduceOnly": true,
  "closeOnTrigger": true
}
```

Canonical OM adds reduce-only close side via `_set_partial_position_exit` (`set_short_take_profit`). **Requires existing short position** — aligns with user rule (TP only after hedge fill).

**Latency:** 2 round-trips (create conditional → after fill → trading-stop). TP is not exchange-attached; fill-to-TP depends on HLM worker/personal automation (not measured in this audit).

---

## 3. Variant B — two conditional stops (one with attached partial TP)

**Hedge A (100) + attached TP market partial; Hedge B (100) same trigger, no TP; sum ≤ 50 % long.**

### Proposed Hedge A payload (API-documented shape — **NOT MAINNET-VERIFIED**)

Bybit V5 `POST /v5/order/create` documents TP/SL on placement; `tpslMode=Partial`, `tpOrderType=Market`, `takeProfit`, `tpTriggerBy` for linear.

```json
{
  "category": "linear",
  "symbol": "DOGEUSDT",
  "side": "Sell",
  "orderType": "Market",
  "qty": "100",
  "positionIdx": 2,
  "triggerPrice": "<same_trigger>",
  "triggerBy": "LastPrice",
  "triggerDirection": 2,
  "timeInForce": "IOC",
  "reduceOnly": false,
  "takeProfit": "<tp_price>",
  "tpslMode": "Partial",
  "tpOrderType": "Market",
  "tpTriggerBy": "LastPrice",
  "orderLinkId": "<hedge-a-link>"
}
```

**Hedge B** — same as Variant A/C body with `qty: "100"`, **no** `takeProfit` / `tpslMode`.

### Capability verdict table (Bybit V5 docs vs our verification)

| Question | API documentation | Exchange-verified (this project) |
|----------|-------------------|----------------------------------|
| Conditional market (`triggerPrice` + Market) | **DOCUMENTED** | **C — Placement YES** (without attached TP) |
| Attached `takeProfit` on same `order/create` | **DOCUMENTED** (linear examples) | **NOT VERIFIED** (no lab action, no REAL row) |
| `tpslMode=Partial` on create | **DOCUMENTED**; note: *“no size option — TP/SL qty = qty you actually fill”* on parent | **NOT VERIFIED** for conditional+TP combo |
| TP activates only after hedge fill | Implied (TP on position/order lifecycle) | **NOT VERIFIED** for attached-on-conditional |
| TP size capped to Hedge A fill only | Doc ties partial TP size to **parent fill qty**, not separate `tpSize` on create | **UNCERTAIN** — risk if Hedge A partial fills |
| Effect on existing short position | TP/SL adjusts per positionIdx **2** | Partial TP **U** affects short leg (trading-stop) |
| Multiple conditionals same `triggerPrice` | Allowed; **max 10** active conditional orders per symbol | **NOT VERIFIED** (interaction / double trigger) |
| Attached TP order id / ownership | System-internal conditional children; cancel semantics in trading-stop docs | **NOT VERIFIED** |
| Separate cancel/amend attached TP | trading-stop cancel/modify docs (paired-order caveats) | **NOT VERIFIED** on attach-at-create path |
| `reduceOnly` + TP on create | Doc: *when `reduceOnly=true`, TP/SL cannot be set* | Hedge open uses `reduceOnly=false` → **not blocked by that rule** |
| Min qty / notional | `instruments-info` + OM `normalize_qty` | **MOCK** rounding only |
| Margin on conditional | *Does not occupy margin until triggered* | Doc only |
| Reject hedge A / B | Independent orders | **NOT VERIFIED** |
| Only one of A/B triggers | Both may trigger if price valid; sizing adds to short | **RISK — NOT VERIFIED** |

**Recommendation:** **Do not adopt Variant B for production** until Hedge A attached-TP combo has a **personal REAL** row with fill + TP id audit. **Variant A** matches verified Lab pieces and explicit **tpSize** on trading-stop.

---

## 4. Native long ↔ short dependency (Bybit)

**No API field** ties a short conditional order to existence/size of long `positionIdx 1`. Isolation is by:

- `positionIdx` (1 long / 2 short hedge mode)
- `reduceOnly` on closes
- Operator/HLM gating before submit

**Remaining race if hedge conditional is placed before long fill:** conditional can sit untriggered (no margin) but **may still trigger** if price crosses trigger **without** long hedge intent — **unauthorized short exposure** relative to strategy. **Mitigation:** HLM must **not** call `order/create` for hedge until `long_qty > 0` confirmed (REST + optional WS), and cancel/replace on long flat external.

---

## 5. Critical race scenarios

| Scenario | Variant A | Variant B |
|----------|-----------|-----------|
| Long limit unfilled | No hedge submit if gate enforced; prepared params only | Same |
| Long partial fill | Hedge qty should be `50% × actual long` (recompute); C uses fixed prepare qty if stale → **HLM must refresh** | Split 100+100 may exceed 50% of partial long → **must recompute** |
| Long closed externally | Orphan conditional hedge → **cancel + reconcile** (design § recovery) | Two orphans |
| Long filled, trigger already through | Stop may trigger immediately (IOC market) | Same ×2 |
| Hedge A filled, B rejected | Single hedge size known | Net short < planned; TP attach on A only if combo works |
| Hedge B filled, A rejected | N/A | Asymmetric short |
| Attached TP not activated | N/A — use U after fill | **OPEN — NOT VERIFIED** |
| Attached TP partial | U path supports partial `tpSize` explicitly | Doc: TP size follows **parent fill** — may mismatch desired 100 |
| Trigger + long close same time | Reconcile race; no atomic exchange link | Worse with two stops |
| Unclear create ACK | HLM UNKNOWN recovery / no double submit | ×2 orders |

**No automatic market fallback** without explicit rule (per user) — unchanged.

---

## 6. Architecture comparison A vs B

| Criterion | A: Stop then U | B: Dual stop + attach TP |
|-----------|----------------|---------------------------|
| API requests | 1 create + 1 trading-stop after fill | 2 create (one with TP fields) |
| Fill → TP latency | Worker/poll dependent | Potentially lower **if** attach works as intended |
| Exchange-native TP | TP via trading-stop (documented partial) | TP on create (documented, **unverified** here) |
| tpSize control | **Explicit `tpSize`** on U | **Implicit** via parent fill qty on create |
| Partial-fill clarity | Good (reconcile each leg) | **Weaker** for attached TP |
| Recovery / ownership | Order id + separate TP child orders | **Unclear** child TP ids |
| Safety vs long gate | Same HLM gate required | Same; **higher** dual-order tail risk |
| Verified in Lab/REAL | **C YES, U-L YES, U-M pending** | **None** |

**Verdict:** **Prefer Variant A** for next implementation tranche. Variant B only after dedicated REAL proof of attached partial TP on conditional market.

---

## 7. Isolated test results (this audit run)

```text
order_engine/tests/                          5/5 PASS
bybit_order_execution_lab (hedge subset):
  test_lab_p7c_partial_tp.py                 PASS
  test_lab_payloads.py (incl. C shape)       PASS
  test_lab_p7_actions.py                     PASS
  test_hlm_pending_entry_blocker.py          PASS
  ─────────────────────────────────────────
  13/13 PASS (hedge-relevant subset)

Full lab suite 38 tests: 5 FAIL — pre-existing interaction with
**live** HLM `user_data` session files (exchange_blocked) on p5/p7a;
not run in isolated preview mode. No code changes made.
```

Network guard / audit flags: **on**. **No mainnet orders** from Cursor.

---

## 8. Minimal implementation plan (post-audit, not executed)

1. **Gate (HLM):** Single function `confirmed_long_qty > 0` + generation/ownership check **immediately before** any hedge `order/create` (personal path only; autonomous remains observe-only).
2. **Variant A wiring:** After hedge fill confirmation → Lab **U** (or canonical `set_short_take_profit`) with `tpSize = 50% × filled_hedge_qty`.
3. **Lab extension (port 3003 only, fake first):** New action e.g. **C+TP** payload preview mirroring §3 Hedge A; pytest preview-only; **no** execute until user REAL sign-off.
4. **REAL matrix:** Add rows for U-M (market partial short TP) and optional C+TP; personal browser only.
5. **Do not** change `:3000` production execution or restart dashboard for P1HF-F.

**Production HLM execution:** **unchanged** in this phase.

---

## 9. References

| Asset | Path |
|-------|------|
| Bybit place order | https://bybit-exchange.github.io/docs/v5/order/create-order |
| Bybit trading stop | https://bybit-exchange.github.io/docs/v5/position/trading-stop |
| Lab REAL matrix | `bybit_order_execution_lab/docs/REAL_ORDER_VERIFICATION_MATRIX.md` |
| P7C partial TP | `bybit_order_execution_lab/docs/P7C_PARTIAL_TP_MARKET_LIMIT_REPORT.md` |
| HLM design baseline | `hedge_line_manager_v1/docs/HLM_DESIGN_DECISIONS_CONFIRMED.md` |
| Hedge prepare | `dashboard/research_charts/hlm_live_conditional_prepare_v1.py` |
| Payload builder C | `order_engine/payload_builders.py` |

---

## 10. Risks retained

1. **Attached TP on conditional (Variant B)** — API-documented but **not exchange-verified** in this repo.  
2. **No atomic long→short dependency** on Bybit — strategy enforcement only.  
3. **Autonomous hedge execution** remains **off** (`HLM_AUTONOMOUS_OBSERVE_ONLY=1`).  
4. **U partial TP Market** on mainnet — matrix **pending** personal confirmation.