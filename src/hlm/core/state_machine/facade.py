"""State machine facade — isolated session copies in; typed snapshot out."""

from __future__ import annotations

from typing import Any

from hlm.core.models.session import TradingSessionView
from hlm.core.models.snapshot import CentralStateSnapshot

from .derive import CentralStateDerivationEvaluator, CentralStateDerivationOutcome
from .inputs import StateDerivationRequest


class TradingStateMachineFacade:
    """Thin boundary; prefer ``CentralStateDerivationEvaluator`` for V2 evidence overlays."""

    def __init__(self) -> None:
        self._evaluator = CentralStateDerivationEvaluator()

    def derive(self, request: StateDerivationRequest) -> CentralStateDerivationOutcome:
        return self._evaluator.derive(request)

    def build_snapshot(
        self,
        session: TradingSessionView,
        *,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> CentralStateSnapshot:
        outcome = self._evaluator.derive(
            StateDerivationRequest(session=session, open_orders=open_orders),
        )
        return outcome.snapshot

    def derive_main_state(
        self,
        session: TradingSessionView,
        *,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> str:
        return self.build_snapshot(session, open_orders=open_orders).main_state

    def merge_order_lifecycle(self, session: TradingSessionView) -> dict[str, Any]:
        return self._evaluator.merge_lifecycle(StateDerivationRequest(session=session))

    def evaluate_s10_eligibility(
        self,
        session: TradingSessionView,
        *,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> tuple[bool, list[str]]:
        from .lifecycle_merge import merge_lifecycle
        from .snapshot_derive import (
            build_central_state_snapshot,
            classify_flat_evidence,
            evaluate_s10_completed_eligibility,
        )

        doc = session.legacy_mutable_copy()
        lifecycle = merge_lifecycle(doc)
        snap = build_central_state_snapshot(doc, open_orders=open_orders)
        flat = dict(snap.get("flat_evidence") or {})
        return evaluate_s10_completed_eligibility(doc, lifecycle, flat=flat, open_orders=open_orders)