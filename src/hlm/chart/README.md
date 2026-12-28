# Chart line manager

## Purpose

One central chart line manager for LONG and SHORT primary. Phase 4a.2 adds harness-only writes via ``CentralChartLineManagerWriter``; production preview/session stores remain legacy-owned until cutover.

## Owned state

None at the V2 foundation layer (legacy preview / session documents remain authoritative stores).

## Public interface

| Module | Role |
|--------|------|
| `CentralChartLineManagerFoundation` | Compose lines + `order_map` bindings from preview/session |
| `CentralChartLineManagerWriter` | Sole harness mutation path (create/update/remove/bind) |
| `IntegratedChartLineHarness` | Chart writes + optional `IntegratedTradingExecutionPipeline` tick |
| `close_rest_trigger_from_executed_hedge` | Signed offset binding via ``hlm.strategy.close_rest`` |
| `mirrored_line_contracts` | LONG/SHORT trigger-direction contracts |
| `chart_lines_from_preview` | Read-only `action_lines` projection |

## Allowed dependencies

`hlm.core.direction`, `hlm.observability` — preview/session passed in as plain mappings.

## Forbidden dependencies

`research_charts`, competing line stores, strategy calculator I/O, execution writes, pool/chart canvas modules.

## Tests

`tests/hlm_v2/test_central_chart_line_manager_foundation.py`
`tests/hlm_v2/test_central_chart_line_write_integration.py`

## Migration status

Phase 4a.4 automatic lifecycle dev verified — ``AutomaticChartLifecycleSynchronizer`` + ``ConfirmedFillEvent`` (harness). Production writers and worker fill ingress unchanged until cutover.