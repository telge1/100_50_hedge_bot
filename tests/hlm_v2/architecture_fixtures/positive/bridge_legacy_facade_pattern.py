"""V2 trading manager coordinator import (no legacy bridge)."""


def load_coordinator():
    from hlm.core.trading_manager.coordinator_evaluate import evaluate_trade_coordinator  # noqa: F401

    return evaluate_trade_coordinator