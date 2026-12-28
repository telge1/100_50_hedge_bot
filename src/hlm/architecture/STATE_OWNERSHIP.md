# State ownership (authoritative fields)

Source of truth in code: `hlm.architecture.ownership.FIELD_OWNERSHIP`.

| Field | Owner | Writers (legacy) | Readers | V2 target |
|-------|-------|------------------|---------|-----------|
| `trade_generation` | TradingStateMachine + Persistence | clean_start, retirement, flat reconcile, worker | all | Persistence port only increments |
| `hlm_main_state` | TradingStateMachine | central snapshot dual-write | coordinator, API | SM apply on save only |
| `position_authority` | PositionAuthority | PA integration, flat reconcile | coordinator, SM | PA port |
| `order_map` | Order ownership / TradingManager | preview_sync, execution | coordinator | Preview read-only |
| `hedge_lifecycle_*` | SM substates | hedge/rehedge paths | coordinator | Lifecycle port |
| Worker ledger | Accounting | worker_engine | reconciliation | Accounting port |

**Read-only by policy:** chart lines, preview drawing state (must not assert exchange flatness).

**Commands → exchange writes:** only via `OrderExecutionManager` after `TradeCoordinator` authorization (`EXCHANGE_WRITE_COMMANDS` in `hlm.core.commands.trading`).