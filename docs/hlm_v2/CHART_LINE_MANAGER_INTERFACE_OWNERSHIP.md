# Chart line manager interface ownership (V2)

## Owner (foundation)

`src/hlm/chart/` — **read-only** central line identity, contracts, revision gates, and preview/session projection. No competing line store and no chart-engine duplication in Phase 4a.1.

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

V2 foundation **does not** call these modules; it accepts injected mappings only.

## Competing writers (inventory — not removed in 4a.1)

- Preview `action_lines` — chart sync delete, lifecycle add, strategy editable
- Session `order_map` — chart order adapter, execution fill handlers (legacy)
- `order_plan.pending` — coordinator/plan paths tied to chart sync eligibility

Migration phases must route mutations through a single future Chart Line Manager write port; foundation establishes read contracts first.

## Non-goals (Phase 4a.1)

- No browser/canvas/pool/viewport/ClickHouse changes
- No order dispatch or production cutover
- No TG25 code or fixture modifications
- SHORT REAL remains blocked; DL006 / BE cancel-replace branches stay legacy-owned (trading manager)

## Tests

`tests/hlm_v2/test_central_chart_line_manager_foundation.py`

## Baseline comparison

Frozen functional reference: `599d08ef8f1f3ced73caf3e1bbf532481d50c840`. Fixture `preview_deploy_rev216.json` exercises three `action_lines` + `trigger_price_raw` / `trigger_price_exchange` parity.

TG25-shaped scope tests use **trade_generation=25** with injected preview/session only — inspection of line refs/prices, no historical root-cause claim.