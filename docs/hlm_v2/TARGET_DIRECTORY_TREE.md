# Target directory tree (adapted to existing repo)

```
src/hlm/                          # V2 package (Phase 1a foundation live)
  core/
    models/
    commands/
    events/
    state_machine/
    trading_manager/                # Phase 1b+
  strategy/
    entry/ hedge/ partial_tp/ close_rest/ rehedge/ break_even/
  exchange/bybit/rest/ websocket/ orders/
  execution/
  positions/
  accounting/
  reconciliation/
  safety/
  persistence/
  chart/
  preview/
  architecture/

dashboard/                        # Legacy runtime (unchanged location until migration)
  research_charts/hlm_*.py
  static/ templates/

tests/
  hlm_v2/                         # Architecture contracts
dashboard/research_charts/tests/  # Functional regressions

docs/hlm_v2/
hedge_line_manager_v1/tools/
hedge_line_manager_v1/reports/recovery_checkpoints/

.cursor/rules/
hlm-modular-v2.code-workspace        # multi-root Explorer (see WORKSPACE_ORGANIZATION.md)

legacy/                            # future: order_engine + root core/models (not created yet)
archive/                           # future: research/, results/, retired bots (not created yet)
```

Normal development view is **not** the full git tree — open `hlm-modular-v2.code-workspace`.

```