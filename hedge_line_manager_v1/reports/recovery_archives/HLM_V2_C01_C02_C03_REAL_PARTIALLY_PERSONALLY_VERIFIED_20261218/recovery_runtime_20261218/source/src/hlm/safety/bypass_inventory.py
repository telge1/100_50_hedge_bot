"""Remaining legacy execution bypass paths and migration requirements (reference only)."""

LEGACY_EXECUTOR_DIRECT = "hlm.execution.real_executor"
"""Cutover: wrap submit/amend/cancel with ExecutionAuthorizationCredential + evaluate_central_execution_safety."""

CENTRAL_OPS_BRIDGE = "hlm_central_order_ops_bridge_v1.dispatch_prepared_order"
"""Cutover: route through CanonicalOrderOperationsTransport after safety gate."""

TRADING_STOP_PREP = "hlm_central_order_ops_bridge_v1.dispatch_trading_stop_prep"
"""Future: extend ExecutionSafetyRequest for /v5/position/trading-stop ops + coordinator actions."""

ORDER_LAB_DIRECT_OPS = "order_engine.CentralOrderOperations (Order Lab)"
"""Remain lab-only; production HLM must not bypass coordinator + REAL gates."""

HEDGE_EXECUTION_WRAPPERS = (
    "hlm_hedge_execution_v1",
    "hlm_live_rehedge_execution_v1",
    "hlm_live_close_rest_execution_v1",
)
"""Cutover: each wrapper obtains coordinator snapshot + credential before executor."""

AUTONOMOUS_WORKER_FAST_PATH = "hlm_autonomous_worker_v1 + execution.linear WS"
"""Blocked by exchange P4; safety gate does not replace WS fill wake."""