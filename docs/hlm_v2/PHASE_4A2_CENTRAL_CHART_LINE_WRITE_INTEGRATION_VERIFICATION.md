# Phase 4a.2 — Central Chart Line Manager Write Integration

**Verdict:** `HLM_MODULAR_V2_PHASE4A2_CENTRAL_CHART_LINE_WRITE_INTEGRATION_DEV_VERIFIED`

## Close Rest price semantics (verified)

**Formula (LONG and SHORT identical, no direction sign flip):**

`close_rest_price = executed_hedge_open_price × (1 + signed_offset_pct / 100)`

- Positive offset → price above executed hedge price.
- Negative offset → price below executed hedge price.
- Implementation: `hlm.strategy.close_rest.compute_close_rest_trigger` only — chart layer calls `close_rest_trigger_from_executed_hedge`.
- Tick rounding: `round_close_rest_trigger_price` / exchange projection via `ChartPricePrecision`.
- Chart binding requires **explicit** signed offset (`close_rest_offset_required` if absent). Calculator default `-0.3` applies only when `parse_close_rest_offset_percent` receives empty raw **outside** chart binding — not silently substituted on harness bind path.
- Legacy unsigned `0.3` migration (`unsigned_directional_v1` → signed `-0.3`) remains in strategy migration helpers; explicit signed operator input is not inverted.

**Example hedge execution `0.04950` (DOGE tick `0.00001`, 5 dp):**

| Offset | Pre-round | Rounded exchange |
|--------|-----------|------------------|
| `+0.3%` | `0.0496485` | `0.04965` |
| `-0.3%` | `0.0493515` | `0.04935` |

Mirrored LONG/SHORT parametrized tests confirm identical pre-rounding. Line price reaches `HEDGE_CLOSE_REST` execution enrichment via preview `action_lines` (not `order_plan`).

No enforced ordering vs other chart lines; coordinator trigger validation unchanged (legacy).

## Central write ownership

| Command | Owner |
|---------|--------|
| `CREATE_LINE` | `CentralChartLineManagerWriter` |
| `UPDATE_OPERATOR_PRICE` | same (stable `live_line_ref`) |
| `UPDATE_CALCULATED_LINE` | same (Close Rest via calculator) |
| `REMOVE_LINE` | same |
| `BIND_CONFIRMED_ORDER` | same → session `order_map` + lifecycle ids |
| `UPDATE_LIFECYCLE_PROJECTION` | same → `hedge_lifecycle_p1hfg` patch |

Harness integration: `IntegratedChartLineHarness` + existing `IntegratedTradingExecutionPipeline` (typed intents / dry-run port only — no direct exchange writes).

Production legacy writers **unchanged**: preview lifecycle, preview sync, real chart sync, order adapter.

## Revision & price authority

- Preview `revision` stale/ahead rejected on write when `expected_preview_revision` set.
- Scope blockers: symbol, `live_setup_id`, `trade_generation`, `primary_side`.
- Operator raw `trigger_price_raw` authoritative; `trigger_price_exchange` derived.
- `order_plan` pending rows do not override `action_lines` in read compose (foundation tests).
- SIM ownership default `HLM_LIVE_PREVIEW` preserved on create.

## Checkpoints (verified on origin)

- `recovery-pre-hlm-v2-phase3e4-trading-manager-safety-closure-20261214T1005Z` → `e8b6d830`
- `recovery-pre-hlm-v2-phase4a1-central-chart-line-manager-foundation-20261214T0933Z` → `dbfa6e83`
- Pre-4a.2: `recovery-pre-hlm-v2-phase4a2-central-chart-line-write-integration-20261214T1038Z` → `96550919`

## Tests

- `tests/hlm_v2/test_central_chart_line_write_integration.py`
- `tests/hlm_v2/test_central_chart_line_manager_foundation.py`
- Full V2: **521 passed**
- Mandatory legacy gates: **HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS**

## Remaining legacy writers

`hlm_live_preview_line_lifecycle_v1`, `hlm_live_preview_strategy_editable_v1`, `hlm_live_preview_sync_v1`, `hlm_live_real_chart_sync_v1`, `hlm_live_real_chart_order_adapter_v1`, worker/session save paths — cutover must delegate mutations to `CentralChartLineManagerWriter` (or thin bridge) before production.

**STOP** — no browser, pools, production deploy, or SHORT REAL in this phase.