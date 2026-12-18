"""Map ``src/hlm`` module paths to architecture components."""

from __future__ import annotations


def module_dotted_name(rel_path: str) -> str:
    """``strategy/entry/calculator.py`` → ``hlm.strategy.entry.calculator``."""
    stem = rel_path.replace("\\", "/")
    if stem.endswith(".py"):
        stem = stem[:-3]
    if stem.endswith("/__init__"):
        stem = stem[: -len("/__init__")]
    return "hlm." + stem.replace("/", ".")


def component_id(rel_path: str) -> str:
    """Collapse module path to a component node for cycle detection."""
    rel = rel_path.replace("\\", "/")
    if rel.startswith("core/fee_policy"):
        return "core.models"
    if rel.startswith("core/models/"):
        return "core.models"
    if rel.startswith("core/commands/"):
        return "core.commands"
    if rel.startswith("core/events/"):
        return "core.events"
    if rel.startswith("core/direction/"):
        return "core.direction"
    if rel.startswith("core/state_machine/"):
        return "core.state_machine"
    if rel.startswith("core/trading_manager/"):
        return "core.trading_manager"
    if rel.startswith("strategy/break_even"):
        return "strategy.break_even"
    if rel.startswith("strategy/hedge/"):
        return "strategy.hedge"
    if rel.startswith("strategy/partial_tp/"):
        return "strategy.partial_tp"
    if rel.startswith("strategy/rehedge/"):
        return "strategy.rehedge"
    if rel.startswith("strategy/close_rest/"):
        return "strategy.close_rest"
    if rel.startswith("strategy/entry/"):
        return "strategy.entry"
    if rel.startswith("observability/"):
        return "observability"
    if rel.startswith("positions/"):
        return "positions"
    if rel.startswith("accounting/"):
        return "accounting"
    if rel.startswith("persistence/"):
        return "persistence"
    if rel.startswith("exchange/"):
        return "exchange.bybit.rest"
    if rel.startswith("architecture/"):
        return "architecture"
    if rel == "__init__.py":
        return "hlm.root"
    return "hlm.other"


def is_calculator_purity_module(rel_path: str) -> bool:
    rel = rel_path.replace("\\", "/")
    if "/calculator.py" in rel and rel.startswith("strategy/"):
        return True
    if "/models.py" in rel and rel.startswith("strategy/"):
        return True
    return False