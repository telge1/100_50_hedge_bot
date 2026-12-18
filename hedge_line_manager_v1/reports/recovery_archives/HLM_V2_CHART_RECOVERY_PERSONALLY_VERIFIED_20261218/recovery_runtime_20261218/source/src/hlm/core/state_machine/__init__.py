"""Central HLM state machine derivation (S0–S10) — legacy body, V2 typed boundary."""

from .constants import ALL_MAIN_STATES, CENTRAL_SNAPSHOT_SCHEMA, S0_IDLE, S10_COMPLETED
from .derive import CentralStateDerivationEvaluator, CentralStateDerivationOutcome
from .facade import TradingStateMachineFacade
from .inputs import (
    AccountingDerivationInput,
    PositionAuthorityDerivationInput,
    ReconciliationDerivationInput,
    StateDerivationRequest,
)

__all__ = [
    "ALL_MAIN_STATES",
    "CENTRAL_SNAPSHOT_SCHEMA",
    "AccountingDerivationInput",
    "CentralStateDerivationEvaluator",
    "CentralStateDerivationOutcome",
    "PositionAuthorityDerivationInput",
    "ReconciliationDerivationInput",
    "S0_IDLE",
    "S10_COMPLETED",
    "StateDerivationRequest",
    "TradingStateMachineFacade",
]