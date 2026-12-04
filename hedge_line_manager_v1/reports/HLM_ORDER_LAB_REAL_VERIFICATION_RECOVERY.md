# HLM — Order Lab REAL Verification Recovery

**Status:** `HLM_EXISTING_ORDER_LAB_REAL_VERIFICATION_RECOVERED` → consolidated **P1HF-J**  
**Policy:** READ-ONLY recovery audit; no Cursor mainnet writes  
**Matrix (authoritative tiers):** `bybit_order_execution_lab/docs/REAL_ORDER_VERIFICATION_MATRIX.md`

---

## 1. Verification taxonomy (binding)

| Tier | Use when |
|------|----------|
| **MOCK_VERIFIED** | pytest, dry-run, intercepted `_post` |
| **PERSONAL_REAL_ATTESTED** | Operator attestation; no archived API body in git |
| **EXCHANGE_PLACEMENT_VERIFIED** | `retCode 0` or order id cited in repo/docs |
| **EXCHANGE_FILL_VERIFIED** | Position size / fill proof documented |
| **UNARCHIVED** | Legacy **YES** or attestation without JSONL archive |
| **NOT_TESTED** | Matrix **pending**, no attestation |

**Rule:** Do not reclassify a personally attested action as NOT_TESTED because matrix text lagged.

---

## 2. Canonical order engine (HLM = Lab)

| Layer | Component | Path |
|-------|-----------|------|
| Lab UI | Actions A–V | `bybit_order_execution_lab/src/lab/actions.py`, `actions_p7.py` |
| Facade | `CentralOrderOperations` | `spread_recovery_hedge_short_dev/order_engine/operations_v1.py` |
| Transport | `BybitOrderManager` | `fixed_cycle_hedge_bot/order_manager.py` |
| HLM bridge | dispatch only | `dashboard/research_charts/hlm_central_order_ops_bridge_v1.py` |

**HLM owns:** timing, qty, price, ownership, lifecycle, reconciliation, recovery — **not** parallel payload builders or transport.

**Hedge reuse (P1HF-G/H, no re-dev):**

- Open 50%: Lab **C** — `short_stop_market_conditional`
- Partial TP 25%: Lab **U-M** — `set_short_take_profit_partial` / `set_short_take_profit`

Gate: `HLM_HEDGE_EXECUTION_ENABLED` (default off). Production remains observe-only for autonomous hedge.

---

## 3. Per-letter recovery (A,B,C,D,P,Q,R,S,T,U,V)

### A — Long Limit GTC

- **Lab:** `long_limit_gtc` → `POST /v5/order/create` Limit GTC, idx 1  
- **Placement:** EXCHANGE_PLACEMENT_VERIFIED — `HLM_P1GB_EXECUTION_PARITY_MATRIX.md`, `lab_owned_orders.json` order `9cf33a0e-…`, link `l:aebb55eb:1578aa`  
- **Fill:** UNARCHIVED  
- **HLM path:** `prepare_main_long_open` → same op  

### B — Long Market

- **Placement:** EXCHANGE_PLACEMENT_VERIFIED — retCode 0, `l:2d72a1f7:740f7f`, Long 400 ~0.05535  
- **Fill:** EXCHANGE_FILL_VERIFIED  
- **HLM path:** `long_market_open`  

### C — Short Stop Market

- **Payload:** Sell conditional stop market, `triggerDirection: 2`, `positionIdx: 2`  
- **Placement:** EXCHANGE_PLACEMENT_VERIFIED (multiple order ids in `lab_owned_orders.json`)  
- **Fill:** UNARCHIVED (untriggered placement noted in matrix)  
- **HLM path:** initial / re-hedge conditional  

### D — Long Full TP

- **Payload:** `tpslMode: Full`, `takeProfit` only  
- **Placement:** EXCHANGE_PLACEMENT_VERIFIED (legacy YES)  
- **Fill:** UNARCHIVED  

### P — Long Full SL

- **Payload:** `tpslMode: Full`, `stopLoss` only  
- **Placement:** EXCHANGE_PLACEMENT_VERIFIED (personal YES)  
- **Fill:** UNARCHIVED  

### Q / R — Short Full TP / SL

- **Placement / Fill:** NOT_TESTED (matrix pending)  

### S — Long Partial TP Market

- **Payload:** `tpslMode: Partial`, `tpSize`, `tpOrderType: Market`  
- **Placement:** PERSONAL_REAL_ATTESTED — P7C table PASS; P1E **50 DOGE**  
- **Fill:** UNARCHIVED  
- **MOCK:** `test_lab_p7c_partial_tp.py`  

### T — Long Partial SL Market

- **Placement:** PERSONAL_REAL_ATTESTED — P7C PASS; P1E 50 DOGE  
- **Fill:** UNARCHIVED  

### U-L — Short Partial TP Limit

- **Payload:** `tpOrderType: Limit`, `tpLimitPrice` separate  
- **Placement:** PERSONAL_REAL_ATTESTED — P7C; user before P7C completion  
- **Fill:** UNARCHIVED  

### U-M — Short Partial TP Market (recovered)

| Item | Detail |
|------|--------|
| Canonical | `set_short_take_profit_partial` → OM `set_short_take_profit` |
| Endpoint | `POST /v5/position/trading-stop` |
| Audit body | `tpslMode: Partial`, `takeProfit`, `tpSize`, `tpOrderType: Market`, **no** `tpLimitPrice` |
| OM live adds | `reduceOnly`, `closeOnTrigger`, `side: Buy` |
| **Attestation** | P1E, **2026-12-03 21:33** — Short Partial TP Market **50 DOGE**, accepted below entry min notional |
| **Drift** | P7C `08db317` documented “Browser pending”; matrix stayed **pending**; HLM P1HF-F/H propagated pending |
| **Archived response** | None in repo |
| **Fill** | Not documented — capture on authorized live cycle |
| **MOCK** | MOCK_VERIFIED (`test_lab_p7c_partial_tp.py`, `test_hlm_p1hfg_*`) |

### V — Short Partial SL Market

- **Placement:** PERSONAL_REAL_ATTESTED — P7C PASS; P1E 50 DOGE  
- **Fill:** UNARCHIVED  

---

## 4. Why HLM reports said “U-M untested”

1. Matrix and P7C health tag frozen at **pending** after code ship.  
2. P1E attestation never merged into Lab matrix.  
3. No trading-stop JSONL archive; agents treated markdown **pending** as absence of test.  
4. **Conclusion:** documentation gap — not proof that operator never ran U-M on mainnet.

---

## 5. Evidence map

| Source | Scope |
|--------|--------|
| `REAL_ORDER_VERIFICATION_MATRIX.md` | Tiered placement/fill (P1HF-J) |
| `HLM_P1GB_EXECUTION_PARITY_MATRIX.md` | A/B retCode evidence |
| `P7C_PARTIAL_TP_MARKET_LIMIT_REPORT.md` | S,T,U-L,V PASS; U-M browser pending at ship |
| `data/lab_owned_orders.json` | A/B/C create order ids only |
| HLM `*_live_real_audit.jsonl` | Entry/amend/cancel — not Lab matrix |
| P1E chat | S/T/U-M/V @ 50 DOGE partial market family |

---

## 6. Remaining gaps (explicit)

- **Q, R** — NOT_TESTED  
- **Archived retCode/order_id** for D, P, S–V trading-stop actions  
- **EXCHANGE_FILL_VERIFIED** for partial TP/SL family (including U-M)  
- **C** trigger and fill trail  

No automatic mainnet re-test required for consolidation phase.

---

## 7. References

- P1HF-J completion: `HLM_P1HFJ_ORDER_LAB_EVIDENCE_CONSOLIDATED_AND_HEDGE_INTEGRATION_READY.md`
- Hedge safety: `HLM_P1HFH_HEDGE_EXECUTION_SAFETY_AND_ORDER_LAB_READY.md`
- U-M operator checklist (historical): `HLM_P1HFH_LAB_U_SHORT_PARTIAL_TP_MARKET_PERSONAL_REAL.md`