# Chart line manager interface ownership (V2)

## Owner (foundation + harness writes)

`src/hlm/chart/` — central line identity, contracts, revision gates, preview/session projection, and **harness-only** mutations via `CentralChartLineManagerWriter`. No competing line store and no chart-engine duplication.

## Public API

| Symbol | Purpose |
|--------|---------|
| `CentralChartLineManagerFoundation` | Compose `ChartLineFoundationOutcome` from scope + preview + session |
| `ChartLineFoundationRequest` / `ChartLineFoundationOutcome` | Typed foundation contract |
| `ChartLineRecord` / `ChartLinePrices` | `live_line_ref`, hedge_action, operator vs exchange prices |
| `mirrored_line_contracts` | LONG/SHORT primary trigger-direction parity |
| `chart_lines_from_preview` | `action_lines` → records (no writes) |
| `order_map_bindings_from_session` / `binding_for_line_ref` | Stable line ↔ exchange order identity |
| `check_preview_revision` / `collect_scope_alignment_blockers` | Stale revision + session scope rejection |
| `CentralChartLineManagerWriter` + `ChartLineWriteCommand` | Sole V2 write vocabulary (isolated harness) |
| `close_rest_trigger_from_executed_hedge` | Close Rest line bind — modular calculator only |
| `IntegratedChartLineHarness` | Chart projection + `IntegratedTradingExecutionPipeline` tick |
| `ChartLineExecutionSynchronizer` | Operator edit / remove ↔ Safety + Execution (harness) |
| `CentralChartLineManagerReset` | RESET SETUP chart-line contract + gates (orchestration bridge later) |
| `AutomaticChartLifecycleSynchronizer` | Confirmed fills → internal projections + qty amend orchestration |
| `HarnessExchangeOrderBook` | Harness fake exchange order state vs chart projection |

## Canonical price authority

| Field | Role |
|-------|------|
| `trigger_price_raw` / operator limit fields on preview rows | **Authoritative** operator-selected price (string decimals preserved) |
| `trigger_price_exchange` / `limit_price_exchange` | Exchange-normalized **projection** — must not diverge as a second write path in V2 foundation |
| Strategy calculators (Initial TP, Dynamic BE) | Calculated lines — not operator-editable in contracts |

Observability: `ComponentId.CHART` → `chart.log` + global `hlm_app.log` routing (existing observability config).

## Legacy stores and writers (authoritative until cutover)

| Component | Responsibility |
|-----------|----------------|
| Preview document `action_lines`, `revision`, `order_plan` | Editable chart line rows + plan pending/cancel |
| Session `order_map` | `live_line_ref` → `order_id`, hedge_action |
| `hlm_live_preview_line_lifecycle_v1` | Add/move/delete preview lines from chart |
| `hlm_live_preview_strategy_editable_v1` | Operator-editable strategy lines |
| `hlm_live_preview_sync_v1` | Preview ↔ session sync (session writes) |
| `hlm_live_real_chart_sync_v1` | Submit/cancel line orders; mutates preview `action_lines` |
| `hlm_live_real_chart_order_adapter_v1` | Maps lines to exchange payloads; updates `order_map` |
| SIM/LIVE projections | Remain downstream of preview/session — not imported by `hlm.chart` |

V2 harness **mutates** injected preview/session dicts only through `CentralChartLineManagerWriter`; it does not call legacy lifecycle/sync modules in Phase 4a.2.

## Competing writers (inventory — not removed in 4a.1)

- Preview `action_lines` — chart sync delete, lifecycle add, strategy editable
- Session `order_map` — chart order adapter, execution fill handlers (legacy)
- `order_plan.pending` — coordinator/plan paths tied to chart sync eligibility

Migration phases must route mutations through a single future Chart Line Manager write port; foundation establishes read contracts first.

## Close Rest semantics (binding)

`close_rest_price = executed_hedge_price × (1 + signed_offset_pct / 100)` — same formula LONG/SHORT; chart bind requires explicit offset (see Phase 4a.2 verification doc).

## Non-goals (Phase 4a.2)

- No browser/canvas/pool/viewport/ClickHouse changes
- No production order dispatch cutover (harness dry-run only)
- No TG25 code or fixture modifications
- SHORT REAL remains blocked; DL006 / BE cancel-replace branches stay legacy-owned (trading manager)

## Tests

`tests/hlm_v2/test_central_chart_line_manager_foundation.py`
`tests/hlm_v2/test_central_chart_line_write_integration.py`

## Baseline comparison

Frozen functional reference: `599d08ef8f1f3ced73caf3e1bbf532481d50c840`. Fixture `preview_deploy_rev216.json` exercises three `action_lines` + `trigger_price_raw` / `trigger_price_exchange` parity.

TG25-shaped scope tests use **trade_generation=25** with injected preview/session only — inspection of line refs/prices, no historical root-cause claim.