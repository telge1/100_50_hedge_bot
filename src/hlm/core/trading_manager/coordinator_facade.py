"""Trade coordinator facade — delegates to ``evaluate_trade_coordinator`` (no writes)."""

from __future__ import annotations

from typing import Any

from hlm.core.models.session import TradingSessionView


class TradeCoordinatorFacade:
    """Evaluation-only coordinator boundary for Phase 1a contract tests."""

    def evaluate(
        self,
        session: TradingSessionView,
        *,
        preview: dict[str, Any] | None = None,
        exchange_snapshot: dict[str, Any] | None = None,
        open_orders: list[dict[str, Any]] | None = None,
        book_ok: bool = True,
        **kwargs: Any,
    ) -> dict[str, Any]:
        from research_charts.hlm_trade_coordinator_v1 import evaluate_trade_coordinator

        doc = session.legacy_mutable_copy()
        return dict(
            evaluate_trade_coordinator(
                doc,
                preview=preview,
                exchange_snapshot=exchange_snapshot,
                open_orders=open_orders,
                book_ok=book_ok,
                **kwargs,
            )
            or {}
        )