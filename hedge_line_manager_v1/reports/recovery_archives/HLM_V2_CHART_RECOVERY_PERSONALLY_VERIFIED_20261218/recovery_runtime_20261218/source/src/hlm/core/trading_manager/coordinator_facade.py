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
        from .coordinator_evaluate import evaluate_trade_coordinator

        doc = session.legacy_mutable_copy()
        sym = str(doc.get("symbol") or "").upper()
        live = str(doc.get("live_setup_id") or "")
        return dict(
            evaluate_trade_coordinator(
            session_doc=doc,
            symbol=sym,
            live_setup_id=live,
            open_orders=open_orders,
            open_orders_snapshot_ok=book_ok,
            preview=preview,
            source_path=str(kwargs.get("source_path") or "coordinator_facade"),
            )
            or {}
        )