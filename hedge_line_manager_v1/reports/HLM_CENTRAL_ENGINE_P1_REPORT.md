# HLM Central Order Engine Integration — P1

**Status tag:** `HLM_CENTRAL_ENGINE_P1_INITIAL_HEDGE_CANCEL_REPLACE_READY_BROWSER_PENDING`

## Recovery checkpoint

| Repo | Branch | Pre-tag | Notes |
|------|--------|---------|-------|
| `spread_recovery_hedge_short_dev` | `feature/ema-touch-structure-v2` | `HLM_P1_PRE_20261203` | Engine `e5640527` + prior P7 commits |
| `bybit_order_execution_lab` | `main` | `ORDER_LAB_P7C_08db317` | 37/37 PASS |

**Production :3000 / pools:** nicht angefasst. **Exchange writes (Cursor):** 0.

## Vorhanden vs. neu

| Bereich | Vorhanden | P1 Änderung |
|---------|-----------|-------------|
| Initial Short Stop prepare | `hlm_live_conditional_prepare_v1.prepare_sell_stop_market_conditional` | Payload via **`hlm_central_order_engine_v1`** + `timeInForce: IOC` |
| Cancel/Replace Plan | `hlm_live_hedge_line_drag_sync_v1`, `hlm_exit_cancel_replace_v1`, `hlm_live_real_session.execute_hedge_line_cr` | Verifiziert; Drag-Prepare setzt `REPLACING` |
| Drag ohne Writes | `hlm_live_preview_drag_v1` | Trigger-Cross-Guard ergänzt |
| Line Status UI | `hlm_hedge_manager_v1.js` | Status + gekürzte Exchange Order-ID |
| OCO nach Partial TP | — | **Nur dokumentiert** (`HLM_DESIGN_DECISIONS_CONFIRMED.md`) |

## Codepfade

| Funktion | Pfad |
|----------|------|
| Central bridge | `dashboard/research_charts/hlm_central_order_engine_v1.py` |
| Initial hedge prepare | `…/hlm_live_conditional_prepare_v1.py` → `prepare_line_order` |
| Qty 50 % long | `…/hlm_live_qty_state_v1.py`, `…/hlm_hedge_targets_v1.py` |
| CR prepare | `…/hlm_live_hedge_line_drag_sync_v1.py` |
| CR execute (gated) | `…/hlm_live_real_session_v1.py` `execute_hedge_line_cr` |
| Drag end | `…/hlm_live_preview_drag_v1.py` |
| Trigger block | `…/hlm_live_trigger_guard_v1.py` |
| REAL executor | `…/hlm_live_real_execution_v1.py` (unchanged gating) |

## API — Initial Short Hedge (Lab=C)

`POST /v5/order/create` body (central builder):

```json
{
  "category": "linear",
  "symbol": "DOGEUSDT",
  "side": "Sell",
  "orderType": "Market",
  "qty": "<half long, net of short/orders>",
  "positionIdx": 2,
  "triggerPrice": "<exchange-rounded>",
  "triggerDirection": 2,
  "triggerBy": "LastPrice",
  "timeInForce": "IOC",
  "orderLinkId": "l:…"
}
```

## Cancel/Replace Sequenz (REAL armed)

1. Drag: **nur** Preview-Update + CR-Plan (`exchange_writes: 0`).
2. `live_drag` + REAL: `serialized_setup` → cancel by `orderId` → reconcile → `submit_line_order` (replacement).
3. Fill während Cancel / fehlgeschlagenes Replace → bestehende Executor-/Audit-Pfade; kein blind replace (MASTER_PLAN S11).

## Tests

```bash
cd spread_recovery_hedge_short_dev
PYTHONPATH=.:$PYTHONPATH .venv/bin/python -m pytest \
  dashboard/research_charts/tests/test_hlm_central_engine_p1_v1.py -q
```

6/6 P1 tests; bestehende `test_hlm_p11d_*` unverändert relevant.

## Browser (persönlich)

1. Production chart mit `HLM_LIVE_PREVIEW_ENABLED=1` — **kein** `HLM_LIVE_REAL_WRITES` ohne Freigabe.
2. Live Prepare → `prepared_orders` für `hedge_open_50`: `central_order_engine`, `timeInForce: IOC`.
3. Linie verschieben: Audit zeigt CR-Plan, kein Write bis REAL armed.
4. Panel: Zeile `REPLACING` / `ACTIVE` + Order-ID-Suffix wenn in Metadaten.

## Offene Risiken

- REAL `execute_hedge_line_cr` ersetzt noch ohne vollständige terminal wait vor Replace (bestehende P6-Lücke).
- `mark_price`/`last_price` in Mock-Snapshot optional — Cross-Guard nur wenn Preise im Snapshot.
- OCO Folgeorders bewusst **nicht** implementiert.