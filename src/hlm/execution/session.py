"""Session / operation binding guards (fail-closed before transport)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .models import OperationIdentity


AUTH_STALE_TRADE_GENERATION = "stale_trade_generation"
AUTH_SETUP_MISMATCH = "setup_id_mismatch"
AUTH_FOREIGN_ORDER_LINK = "foreign_order_link_id"


@dataclass(frozen=True, slots=True)
class ExecutionSessionBinding:
    """Active worker/session authority — must match OperationIdentity when enforced."""

    active_setup_id: str
    active_trade_generation: int


OrderLinkOwnershipCheck = Callable[[str, str], bool]
"""(setup_id, order_link_id) → belongs to setup."""


def validate_operation_session(
    identity: OperationIdentity,
    session: ExecutionSessionBinding | None,
) -> str | None:
    if session is None:
        return None
    if identity.setup_id is not None and identity.setup_id != session.active_setup_id:
        return AUTH_SETUP_MISMATCH
    if identity.trade_generation is not None and identity.trade_generation != session.active_trade_generation:
        return AUTH_STALE_TRADE_GENERATION
    return None


def validate_order_link_ownership(
    identity: OperationIdentity,
    *,
    belongs_to_setup: OrderLinkOwnershipCheck | None,
) -> str | None:
    if belongs_to_setup is None:
        return None
    link = identity.order_link_id
    setup = identity.setup_id
    if not link or not setup:
        return None
    if not belongs_to_setup(setup, link):
        return AUTH_FOREIGN_ORDER_LINK
    return None