"""Session binding — canonical definitions live in ``hlm.safety``."""

from __future__ import annotations

from typing import Callable

from hlm.safety.evaluate import OrderLinkOwnershipCheck
from hlm.safety.models import ExecutionSessionBinding
from hlm.safety.rejection_codes import (
    AUTH_FOREIGN_ORDER_LINK,
    AUTH_SETUP_MISMATCH,
    AUTH_STALE_TRADE_GENERATION,
)

from .models import OperationIdentity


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


__all__ = [
    "AUTH_FOREIGN_ORDER_LINK",
    "AUTH_SETUP_MISMATCH",
    "AUTH_STALE_TRADE_GENERATION",
    "ExecutionSessionBinding",
    "OrderLinkOwnershipCheck",
    "validate_operation_session",
    "validate_order_link_ownership",
]