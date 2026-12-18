"""Central Chart Line Manager — foundation read model (no browser / dispatch)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from hlm.observability import ComponentId, log_decision

from .models import ChartLineFoundationOutcome, ChartSessionScope
from .preview_projection import chart_lines_from_preview, order_map_bindings_from_session
from .revision import check_preview_revision, collect_scope_alignment_blockers, parse_preview_revision


@dataclass(frozen=True, slots=True)
class ChartLineFoundationRequest:
    scope: ChartSessionScope
    preview: Mapping[str, Any] | None
    session_doc: Mapping[str, Any] | None = None
    expected_preview_revision: int | None = None


class CentralChartLineManagerFoundation:
    """Compose typed line view from preview + session projections only."""

    def compose(self, request: ChartLineFoundationRequest) -> ChartLineFoundationOutcome:
        blockers = list(
            collect_scope_alignment_blockers(
                scope=request.scope,
                preview=request.preview,
                session_doc=request.session_doc,
            )
        )
        revision_ok, revision_reason = check_preview_revision(
            expected_revision=request.expected_preview_revision,
            preview=request.preview,
        )
        revision_rejected = False
        if not revision_ok and revision_reason:
            blockers.append(revision_reason)
            revision_rejected = revision_reason == "preview_revision_stale"

        lines = chart_lines_from_preview(request.preview)
        bindings = order_map_bindings_from_session(request.session_doc)
        outcome = ChartLineFoundationOutcome(
            scope=request.scope,
            preview_revision=parse_preview_revision(request.preview),
            lines=lines,
            order_bindings=bindings,
            blockers=tuple(blockers),
            revision_rejected=revision_rejected,
        )
        log_decision(
            ComponentId.CHART,
            event_name="chart_line_foundation_compose",
            message="Chart line foundation view composed",
            decision="blocked" if blockers else "ready",
            inputs={
                "symbol": request.scope.normalized_symbol(),
                "live_setup_id": request.scope.live_setup_id,
                "trade_generation": str(request.scope.trade_generation),
                "line_count": len(lines),
            },
            result={"blockers": list(blockers)},
        )
        return outcome