# Central Order Engine (P1)

Strategy-free Bybit V5 order layer for HLM, Order Execution Lab, and hedge bots.

## Canonical source

| Item | Path |
|------|------|
| **Order manager** | `fixed_cycle_hedge_bot/order_manager.py` |
| **Payload model** | `OrderPayload` (Limit **GTC**, `orderLinkId` ≤ 36 — commit `6aaed78b`) |
| **HLM submit gate** | `dashboard/research_charts/hlm_live_real_execution_v1.py` |
| **Legacy (do not merge)** | `dashboard/vendor/core/bybit_order_manager.py` |

No trading logic, pools, charts, or break-even code lives here.

## Package layout

```
order_engine/
  canonical.py           # re-export BybitOrderManager, OrderPayload
  result.py              # ExchangeCallResult; retCode==0 success rule
  payload_builders.py    # pure JSON bodies for tests
  operations_v1.py       # CentralOrderOperations (dry_run default)
  amend_v1.py            # /v5/order/amend via canonical _post
  reconciliation_v1.py     # open orders, positions, history, wallet
  inventory.json           # machine-readable catalog
  INVENTORY.md             # human summary
  tests/
```

## Usage (dry-run)

```python
from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from order_engine import CentralOrderOperations

ops = CentralOrderOperations(BybitOrderManager("key", "secret"), dry_run=True)
res = ops.long_limit_gtc(symbol="DOGEUSDT", qty=400, price=0.05275, order_link_id="l:abc:def")
assert res.dry_run and not res.exchange_success
print(res.request_json)
```

## Error handling

- HTTP 200 **≠** success; `exchange_success` requires `retCode == 0`.
- Failed posts set `BybitOrderManager.last_post_error` (redact before UI).
- No automatic retries in this layer.

## Tests

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
PYTHONPATH=. .venv/bin/python -m pytest order_engine/tests -q
```

## Lab integration (next step, not wired in P1)

Point `bybit_order_execution_lab` `engine.py` imports at `order_engine.canonical` + `CentralOrderOperations` instead of duplicating payload assembly. Single code path for HLM and lab.

## Production

**Do not** switch production HLM or dashboard bots to this package until lab REAL abnahme. No deployment from this commit alone.