# HLM P1HF-H — Hedge execution safety & Order Lab readiness

**Status:** `HLM_P1HFH_HEDGE_EXECUTION_SAFETY_AND_ORDER_LAB_READY`  
**Prior:** `7f6cb941` · `HLM_P1HFG_INITIAL_HEDGE_AND_PARTIAL_TP_LIFECYCLE_PASS`  
**Production (unchanged):** `b1b99fd1` · MainPID **2529005** · `HLM_HEDGE_EXECUTION_ENABLED=0` · autonomous **observe-only**  
**Policy:** Cursor exchange writes **0** · no restart · no production state edits

---

## 1. Order Lab (port 3003) — bereits persönlich verifiziert

Quelle: `bybit_order_execution_lab/docs/REAL_ORDER_VERIFICATION_MATRIX.md` · P7C-Report · P1HF-F Audit.

| ID | Funktion | Placement (personal) | Fill / Position | Fake tests |
|----|----------|----------------------|-----------------|------------|
| **A** | Long Limit GTC | **YES** | per audit | PASS |
| **B** | Long Market | **YES** | **Position opened** | PASS |
| **C** / **H** | Short Stop Market conditional | **YES** (idx **2**) | Untriggered order placed | PASS |
| **U-L** | Short Partial TP **Limit** | **YES** | pending | PASS (`test_lab_p7c_partial_tp`) |
| **S** | Long Partial TP Market | **YES** | pending | PASS |
| **T** | Long Partial SL Market | **YES** | pending | PASS |
| **V** | Short Partial SL Market | **YES** | pending | PASS |
| **P** | Long Full SL | **YES** (personal) | pending | — |
| **D** | Long Full TP | **YES** | position verified | — |

**Lab C — bestätigte Parameter (personal placement):** `POST /v5/order/create`, Sell Market conditional, `positionIdx: 2`, `triggerDirection: 2`, `triggerBy: LastPrice`, IOC, `reduceOnly: false`, manueller `triggerPrice` + `qty`. Order-ID in Lab-Audit / Matrix.

**Lab U-L — bestätigt:** `tpSize` explizit, `tpslMode: Partial`, `tpOrderType: Limit`, getrennter Limitpreis.

---

## 2. Noch fehlende REAL-Verifikation (vor Mainnet-Hedge-Freigabe)

| ID | Was fehlt | Risiko |
|----|-----------|--------|
| **U-M** | Short Partial TP **Market** — persönlicher Browser-Execute + **Fill/Position** (`tpSize` reduziert Short, kein Full-Close) | HLM P1HF-G erster Partial TP nutzt **U-M** |
| **C** | Optional: **tatsächlicher Trigger + Fill** (nicht nur untriggered placement) | Hedge-Lifecycle E2E auf Mainnet |
| **U-M** | Partial TP **Fill** in Order-History / WS | Timing Fill → TP ACK |
| Rows **E, F, G–L, M–R** | Hedge-Admin / nicht P1HF-G Scope | — |

**Nicht erneut testen:** A, B, C placement idx2, U-L, S, T, V (bereits personal YES in Matrix).

---

## 3. Lab U Market — Vorbereitung (kein Cursor-Execute)

- Fake-Exchange: `bybit_order_execution_lab/tests/test_lab_p7c_partial_tp.py` — `tpOrderType: Market`, kein `tpLimitPrice`, `positionIdx: 2`, `tpSize` explizit.
- OM: `reduceOnly: true`, `closeOnTrigger: true`, `side: Buy` via `_set_partial_position_exit`.
- **Persönlicher Ablauf:** `hedge_line_manager_v1/docs/HLM_P1HFH_LAB_U_SHORT_PARTIAL_TP_MARKET_PERSONAL_REAL.md`

---

## 4. P1HF-G Cancel-Plan → P1HF-H Cancel-Lifecycle

| Vor P1HF-H | Nach P1HF-H |
|------------|-------------|
| `cancel_open_hedge_orders_plan` nur **Liste** (diagnostisch) | `hlm_hedge_open_cancel_v1.py`: **Plan + Execute** |
| — | Ownership (`order_belongs_to_setup`), `order_id` / `order_link_id`, Generation im Plan |
| — | `executor.cancel_setup_order` → Canonical cancel + **terminal wait** |
| — | `HEDGE_CANCEL_UNKNOWN` + **`no_blind_retry`** |
| — | Gated: gleiches `HLM_HEDGE_EXECUTION_ENABLED` wie Hedge-Writes |
| — | `process_p1hfg_tick`: bei `long_qty ≤ 0` Cancel-Batch + `LONG_FLAT_HEDGE_RACE` |

**Fake-E2E:** `test_hlm_p1hfh_hedge_execution_safety_v1.py` (`test_d_*`, `test_cancel_unknown_*`).

**Noch nicht:** automatischer Cancel auf jedem Worker-Tick mit Live-Open-Orders-Fetch in Production (Integration bei REAL-Freigabe + REST open-book an `process_p1hfg_tick`).

---

## 5. Long-without-hedge safety (A–G)

| Case | Nachweis |
|------|----------|
| A Long unfilled | 0 hedge writes — `test_a_*` |
| B Partial long | max 50% confirmed — `test_b_*` |
| C Long flat before submit | 0 writes — `test_c_*` |
| D Long flat + open conditional | cancel confirmed / diagnostic wenn Gate off — `test_d_*` |
| E Race long flat + short / open hedge | `LONG_FLAT_HEDGE_RACE` — `test_e_*` |
| F Long reduziert | Netto-Qty — `test_f_*` |
| G Trigger crossed | `HEDGE_TRIGGER_ALREADY_CROSSED`, 0 writes — `test_g_*` |

Kein automatischer Notfall-Exit implementiert (per Spec).

---

## 6. HLM Panel (`hlm_hedge_panel_status_v1.py` + UI)

| Zustand | Panel-Key |
|---------|-----------|
| Hedge Execution deaktiviert | `hedge_execution_disabled` |
| Wartet auf Long Fill | `hedge_waiting_long_fill` |
| Hedge vorbereitet | `hedge_prepared` |
| Conditional aktiv | `hedge_conditional_active` |
| Hedge gefüllt / teilweise | `hedge_filled` / `hedge_partially_filled` |
| Partial TP aktiv | `partial_tp_active` |
| TP ohne Exchange-ACK | `partial_tp_pending_ack` (kein falscher Erfolg) |
| Trigger überschritten | `hedge_trigger_crossed` |
| Mindestmenge | `hedge_min_qty_blocked` |
| Unklar | `hedge_exchange_unknown` / `partial_tp_unknown` |
| SHORT_WITHOUT_LONG | `short_without_long` (critical) |

Light state API: `hedge_panel_status` in `live_real_state` light payload.

---

## 7. Regression

| Suite | Result |
|-------|--------|
| Prior bundle (P1HF-G + entry freeze) | **63/63** |
| P1HF-H safety | **13/13** |
| **Total** | **76/76** |

---

## 8. Voraussetzungen REAL Hedge-Freigabe (Checkliste)

1. Persönlich **U-M** Placement + Partial Fill dokumentiert (Matrix).
2. Optional: **C** Trigger+Fill auf Testgröße.
3. Operator setzt `HLM_HEDGE_EXECUTION_ENABLED=1` (bewusst, nicht aus REAL-Arming ableitbar).
4. Open-order feed an Hedge-Tick für Cancel-on-long-flat.
5. Production-Restart nur mit separater Freigabe.
6. Autonomous writes weiterhin policy-gated (`HLM_AUTONOMOUS_OBSERVE_ONLY`).

---

## 9. Verbleibende Race-Risiken

- Bybit: keine atomare Long→Short-Abhängigkeit; Conditional kann nach externem Long-Flat noch triggern (Cancel + Race-Erkennung, kein Garantieversprechen).
- TP trading-stop: kein `order_link_id` wie create — Dedupe über Session `first_tp_done` / State.
- UNKNOWN cancel/submit: manuelle Reconciliation, kein Auto-Retry.

---

## 10. Code / Docs

- `hlm_hedge_open_cancel_v1.py`, `hlm_hedge_panel_status_v1.py`
- `hlm_hedge_execution_v1.py` (long-flat cancel hook)
- `tests/test_hlm_p1hfh_hedge_execution_safety_v1.py`
- `docs/HLM_P1HFH_LAB_U_SHORT_PARTIAL_TP_MARKET_PERSONAL_REAL.md`