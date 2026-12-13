"""State machine facade — delegates to verified legacy derivation (S0–S10).

This module performs **no** filesystem I/O and **no** exchange writes.
"""

from __future__ import annotations

from typing import Any

from hlm.core.models.session import TradingSessionView
from hlm.core.models.snapshot import CentralStateSnapshot


class TradingStateMachineFacade:
    """Thin, enforced boundary: isolated session copies in; typed snapshot out."""

    def build_snapshot(
        self,
        session: TradingSessionView,
        *,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> CentralStateSnapshot:
        from research_charts.hlm_central_state_snapshot_v1 import build_central_state_snapshot

        doc = session.legacy_mutable_copy()
        raw = build_central_state_snapshot(doc, open_orders=open_orders)
        return CentralStateSnapshot.from_legacy_dict(raw)

    def derive_main_state(
        self,
        session: TradingSessionView,
        *,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> str:
        from research_charts.hlm_central_state_snapshot_v1 import derive_hlm_main_state

        doc = session.legacy_mutable_copy()
        out = derive_hlm_main_state(doc, open_orders=open_orders)
        return str(out.get("main_state") or "")

    def merge_order_lifecycle(self, session: TradingSessionView) -> dict[str, Any]:
        from research_charts.hlm_hedge_lifecycle_v1 import merge_lifecycle

        doc = session.legacy_mutable_copy()
        return dict(merge_lifecycle(doc))

    def evaluate_s10_eligibility(
        self,
        session: TradingSessionView,
        *,
        open_orders: list[dict[str, Any]] | None = None,
    ) -> tuple[bool, list[str]]:
        from research_charts.hlm_central_state_snapshot_v1 import (
            build_central_state_snapshot,
            classify_flat_evidence,
            evaluate_s10_completed_eligibility,
        )
        from research_charts.hlm_hedge_lifecycle_v1 import merge_lifecycle

        doc = session.legacy_mutable_copy()
        lifecycle = merge_lifecycle(doc)
        snap = build_central_state_snapshot(doc, open_orders=open_orders)
        flat = snap.get("flat_evidence") or classify_flat_evidence(doc)
        return evaluate_s10_completed_eligibility(doc, lifecycle, flat=flat, open_orders=open_orders)