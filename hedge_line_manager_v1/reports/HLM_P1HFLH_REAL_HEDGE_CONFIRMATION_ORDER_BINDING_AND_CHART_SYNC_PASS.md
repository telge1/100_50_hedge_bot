# HLM P1HFL-H — REAL hedge confirmation, order binding & chart sync

**Status:** `HLM_P1HFLH_REAL_HEDGE_CONFIRMATION_ORDER_BINDING_AND_CHART_SYNC_PASS`  
**Baseline:** REAL Long Limit fast lifecycle (`stable-hlm-real-entry-fast-lifecycle-browser-verified-20261204`)  
**Prior verification tag:** `stable-hlm-first-real-hedge-placement-verified-20261204` (P1HFL-G audit only)

## Architectural principle (binding)

Hedge Stop Market uses the **same chart-order lifecycle contract** as REAL Long Limit:

| Concern | Long Limit (reference) | Hedge Stop Market (P1HFL-H) |
|--------|------------------------|-----------------------------|
| Post-create confirm | `confirm_entry_limit_create` | `confirm_hedge_stop_market_create` (Untriggered = success) |
| Shared binding | — | `hlm_live_real_chart_order_adapter_v1.bind_chart_line_to_exchange` |
| Chart overlay | `long_limit_real` | `hedge_open_real` (same metadata: `execution_status`, draggable, order ids) |
| Drag release | `live_real_entry_amend` → native amend | `live_real_hedge_stop_amend` → **validated cancel/replace adapter** |
| Exit chart route | `handle_exit_chart_event` long_limit_real | Same handler pattern for `hedge_open_real` |
| UNKNOWN | No blind retry | Ambiguous ACK → `hedge_submit_pending_identity` + read-only reconcile helper |

No separate preview-only drag path for **bound** hedge lines; `hlm-exit:` overlays are authoritative.

Future ordertypes should add **execution adapters only**, not new drag architectures.

## Changes (summary)

1. **Fast conditional confirmation** — no terminal wait for open Untriggered stops (`hlm_live_hedge_conditional_confirm_v1.py` + wiring in `hlm_live_real_execution_v1.py`).
2. **Order map binding** — `order_map[live_line_ref]` with order id, link id, drawing id, generation, confirmed trigger; preview `prepare_only` cleared on confirm.
3. **REAL panel SSOT** — `enrich_hlm_status_from_real_session` supersedes `MANUAL_LAB_PREPARED` while `real_session_active`; entry `order_map` cleared on fill promotion.
4. **Overlays** — REAL hedge stop line via `append_real_hedge_open_overlay`; suppress stale DRAFT hline when bound.
5. **Chart drag** — `chart.js` parity with long limit (movable, REPLACING/AMENDING guards); `live_real_hedge_stop_amend` + exit drag audit/timing/rollback.
6. **Flat lifecycle** — `_terminalize_hedge_lifecycle_on_flat` when exchange snapshot proves flat + no open orders.
7. **First-click assign** — `_pendingHlinePersist` + `awaitHlmAssignReady` waits for hline server persist before assign (browser path).

## Tests

```bash
cd dashboard && PYTHONPATH=research_charts:.. HLM_AUDIT_READ_ONLY=1 HLM_FORBID_LIVE_EXCHANGE_WRITES=1 python3 -m pytest \
  research_charts/tests/test_hlm_p1hflh_v1.py \
  research_charts/tests/test_hlm_p1hflb_preview_ui_sync_v1.py \
  research_charts/tests/test_hlm_p1hfle_dynamic_hedge_assign_sync_v1.py \
  research_charts/tests/test_hlm_p1hegl_entry_create_confirm_v1.py \
  research_charts/tests/test_hlm_p1hflf1_stale_test_fault_v1.py -q
```

**P1HFL-H slice:** 5 new tests + related bundles (47+ in extended run).

## Deploy

- Cache buster: `hlm-p1hflh-real-hedge-lifecycle-v1` (`research_charts.html`, `hlm_hedge_manager_v1.js`, `chart.js` / `pane.html`).
- **No production restart** in this phase (operator approval required).
- **No Cursor exchange writes.**

## Out of scope (unchanged)

- Close Rest, Re-Hedge, Combined BE — not activated.
- REAL Partial TP amend — **BLOCKED** (P1HFL-E).
- Long Limit entry path — **not refactored** (freeze preserved).