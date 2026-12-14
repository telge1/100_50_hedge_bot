"""Central state derivation — delegates to verified legacy snapshot logic."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hlm.core.models.snapshot import CentralStateSnapshot
from hlm.observability import ComponentId, log_decision

from .evidence_guards import collect_evidence_blockers, lifecycle_confirmation_eligible
from .inputs import StateDerivationRequest
from .session_merge import materialize_session_document


@dataclass(frozen=True, slots=True)
class CentralStateDerivationOutcome:
    snapshot: CentralStateSnapshot
    evidence_blockers: tuple[str, ...]
    lifecycle_confirmation_eligible: bool
    session_state_revision: int | None
    trade_generation: int | None


class CentralStateDerivationEvaluator:
    """Derive S0–S10 + substates; no order execution or competing runtime."""

    def derive(self, request: StateDerivationRequest) -> CentralStateDerivationOutcome:
        from .legacy_bridge import build_central_state_snapshot

        doc = materialize_session_document(request)
        blockers = collect_evidence_blockers(request)
        raw = build_central_state_snapshot(doc, open_orders=request.open_orders)
        snap = CentralStateSnapshot.from_legacy_dict(raw)
        eligible = lifecycle_confirmation_eligible(
            main_state=snap.main_state,
            evidence_blockers=blockers,
        )
        rev = doc.get("state_revision")
        try:
            revision = int(rev) if rev is not None else None
        except (TypeError, ValueError):
            revision = None
        log_decision(
            ComponentId.STATE_MACHINE,
            event_name="central_state_derived",
            message="Central state snapshot derived",
            decision="eligible" if eligible else "deferred",
            inputs={
                "main_state": snap.main_state,
                "trade_generation": request.session.trade_generation(),
                "correlation_id": request.correlation_id,
            },
            result={
                "evidence_blockers": list(blockers),
                "lifecycle_confirmation_eligible": eligible,
            },
        )
        return CentralStateDerivationOutcome(
            snapshot=snap,
            evidence_blockers=blockers,
            lifecycle_confirmation_eligible=eligible,
            session_state_revision=revision,
            trade_generation=request.session.trade_generation(),
        )

    def merge_lifecycle(self, request: StateDerivationRequest) -> dict[str, Any]:
        from .legacy_bridge import merge_lifecycle

        doc = materialize_session_document(request)
        return merge_lifecycle(doc)