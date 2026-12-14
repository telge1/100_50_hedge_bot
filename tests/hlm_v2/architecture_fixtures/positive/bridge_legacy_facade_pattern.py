"""Approved LEG-004 coordinator bridge import pattern (fixture)."""

def load_coordinator():
    from research_charts.hlm_trade_coordinator_v1 import evaluate_trade_coordinator  # noqa: F401

    return evaluate_trade_coordinator