"""Merge V2 evidence overlays into an isolated session document copy."""

from __future__ import annotations

import copy
from typing import Any

from .inputs import AccountingDerivationInput, PositionAuthorityDerivationInput, StateDerivationRequest


def materialize_session_document(request: StateDerivationRequest) -> dict[str, Any]:
    doc = copy.deepcopy(request.session.legacy_mutable_copy())
    if request.state_revision is not None:
        doc["state_revision"] = int(request.state_revision)
    if request.position_authority is not None:
        pa = copy.deepcopy(request.position_authority.bundle)
        if request.position_authority.freshness is not None:
            pa.setdefault("freshness", request.position_authority.freshness)
        if request.position_authority.trade_generation is not None:
            pa.setdefault("trade_generation", request.position_authority.trade_generation)
        doc["position_authority"] = pa
    if request.accounting is not None and request.accounting.snapshot is not None:
        doc["accounting"] = copy.deepcopy(request.accounting.snapshot)
        if request.accounting.ledger_revision:
            acct = doc.setdefault("accounting", {})
            if isinstance(acct, dict):
                acct.setdefault("ledger_revision", request.accounting.ledger_revision)
    return doc