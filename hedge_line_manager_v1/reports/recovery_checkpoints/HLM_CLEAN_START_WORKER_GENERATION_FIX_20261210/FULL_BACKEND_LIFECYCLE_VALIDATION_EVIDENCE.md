# HLM clean-start worker generation — full backend lifecycle validation evidence

**Status:** `HLM_CLEAN_START_WORKER_GENERATION_FIX_FULL_BACKEND_LIFECYCLE_VERIFIED` (backend tests + mock transport; **not deployed**)  
**Candidate HEAD:** (see `post_validation_head.txt` after commit)  
**Production unchanged:** `d8bd80c5` (PID `261612`)  
**Functional baseline:** worker-gen sync `3c3a787d`; exit-state realign on automatic clean start (this validation commit)

## Scope

- Mock `_Tg14OM` / `HlmLiveRealExecutor`; **zero** Bybit writes.
- Production-equivalent modules: worker engine, clean start, coordinator, central REST reconcile, canonical order manager loaders, P1HFG partial TP / re-hedge / close-rest ticks, combined BE, dynamic exit sync, exit overlays, full-trade closure.
- Scenarios: A (stale gen), **B** (single trade through terminal flat), **D** (delayed stale gen rejected), **E** (worker sync block), **F** (three consecutive full trades, same setup).

## Chronological row schema (Scenario B / F)

Each `_chrono_row` records:

| Column | Field |
|--------|--------|
| Session generation | `session_generation` |
| Worker generation | `worker_generation` |
| Execution event | `execution_event` |
| Accounting apply | `accounting_apply` |
| REST-confirmed positions | `rest_confirmed` |
| Coordinator | `coordinator` |
| Mock exchange request | `mock_exchange_request` (`path`, `body`) |
| Mock exchange response | `mock_exchange_response` (`retCode: 0`) |
| Order binding | `order_binding` |
| Lifecycle state | `lifecycle_state` |

Scenario B steps (trade_generation **14**): `post_hedge_reconcile` → `partial_tp_place` → `partial_tp_fill` → `rehedge_close_rest` → `dynamic_be_sync` → `exit_overlays` → `trade_terminal` (`real_session_active: false`).

## Representative mocked transport payloads (DOGEUSDT)

**Initial long TP (Full trading-stop):** `tpslMode: Full`, `positionIdx: 1`, `takeProfit: 0.04810`, `tpOrderType: Market`, generation-scoped `orderLinkId`.

**Hedge open (conditional create):** `side: Sell`, `triggerDirection: 2`, `triggerPrice` ~ hedge line, `qty: 250`, `positionIdx: 2`, unique `orderLinkId` per `trade_generation`.

**Partial TP (Partial trading-stop):** `tpslMode: Partial`, `positionIdx: 2`, `takeProfit: 0.04805`, `tpSize: 125`.

**Dynamic BE sync:** paired Full/Partial trading-stop bodies from `sync_dynamic_exits_to_real_exchange` after `plan_real_dynamic_exit_sync` + coordinator authorization.

## Three-trade matrix (Scenario F)

| Trade | Checks |
|-------|--------|
| 0–2 | `session_tg == worker_tg` after bootstrap |
| 0–2 | Distinct hedge `orderLinkId` across trades |
| 0–2 | `initial_tp_payload` and `hedge_open_payload` present |
| 0–2 | `partial_tp_payload` present; `terminal_flat` true |
| Stale gen | Scenario D: prior-generation hedge link → `stale_trade_generation` or `stale_entry_link_generation`; current-gen fills never stale |

## Stale generation

- **Current generation:** Scenario B/F ingest paths assert `"stale_trade_generation" not in applies` for entry, hedge, partial TP, and BE exits.
- **Old generation:** Scenario D demonstrates delayed hedge from generation **13** rejected while session **14** entry applied.

## Regression bundle (focused)

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
.venv/bin/python -m pytest \
  dashboard/research_charts/tests/test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1.py \
  dashboard/research_charts/tests/test_hlm_real_clean_start_three_trades_v1.py \
  dashboard/research_charts/tests/test_hlm_worker_trade_generation_reset_v1.py \
  dashboard/research_charts/tests/test_hlm_tg8_real_be_execution_path_v1.py \
  dashboard/research_charts/tests/test_hlm_live_real_dynamic_be_exit_lifecycle_v1.py \
  dashboard/research_charts/tests/test_hlm_real_order_identity_and_initial_tp_fix_v1.py -q
```

## Exit-state realign (trade 2+ initial TP)

**Cause:** `arm_dynamic_exits_on_session` persisted `dynamic_exits_armed` in `hlm_exit_levels.json` while automatic clean start cleared session flags only → `plan_real_initial_long_tp_sync` returned `not_initial_phase`.

**Fix:** `realign_exit_state_for_automatic_clean_start` invoked from `prepare_automatic_clean_start_for_real_trade` when preview strategy remains `exit_phase: initial` with `initial_long_tp_price`.

## Limitations

- Terminal flat uses simulated WS exits for simultaneous long/short BE closure; production may sequence DL007 / cleanup differently.
- Re-hedge / close-rest coordinator paths may report shadow blockers while partial TP + dynamic BE transport remains exercised.
- Bybit network-guard ERROR logs from base `OrderManager` when tests omit fetch patches are **non-fatal** (mock transport still records posts).
- **Not** browser-verified REAL; production remains `d8bd80c5` until separate deploy authorization.