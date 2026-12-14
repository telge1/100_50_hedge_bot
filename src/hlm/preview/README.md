# Preview service

## Purpose
Preview document lifecycle.

## Owned state
preview.json.

## Public interface
- `PREVIEW_ACTION_LINE_EXCLUDED_ACTIONS`, `SYNC_STALE`, `SYNC_SYNCED`
- `chart_hline_in_preview_action_lines`
- `merge_confirmed_exchange_metadata_on_action_lines` (read-only projection from `session_doc["order_map"]`; caller supplies session)

## Allowed dependencies
`preview.runtime_ports` (optional trace hooks).

## Forbidden dependencies
`dashboard` / `research_charts`; direct session `order_map` mutations.

## Tests
`test_hlm_p1c_preview_sync_v1`, `test_hlm_canonical_chart_lines_v1`, `test_chart_line_manager_foundation.py`.

## Migration status
LEG-008 Milestone 3: read-model merge + action-line filters in `service.py`; legacy `hlm_live_preview_sync_v1` re-exports modular API; orchestration and session writes remain legacy until phase 5 cutover.
