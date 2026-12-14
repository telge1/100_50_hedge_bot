# Chart line manager

## Purpose

One central typed read model for LONG and SHORT primary chart lines. Operator-selected prices remain authoritative; exchange-normalized fields are projections only. Foundation phase — no browser sync or order dispatch.

## Owned state

None at the V2 foundation layer (legacy preview / session documents remain authoritative stores).

## Public interface

| Module | Role |
|--------|------|
| `CentralChartLineManagerFoundation` | Compose lines + `order_map` bindings from preview/session |
| `mirrored_line_contracts` | LONG/SHORT trigger-direction contracts |
| `chart_lines_from_preview` | Read-only `action_lines` projection |

## Allowed dependencies

`hlm.core.direction`, `hlm.observability` — preview/session passed in as plain mappings.

## Forbidden dependencies

`research_charts`, competing line stores, strategy calculator I/O, execution writes, pool/chart canvas modules.

## Tests

`tests/hlm_v2/test_central_chart_line_manager_foundation.py`

## Migration status

Phase 4a.1 foundation dev verified — legacy writers (`hlm_live_real_chart_sync_v1`, preview sync, `order_map`) unchanged.