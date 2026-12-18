"""Central Chart Line Manager — RESET routing (harness; legacy orchestration unchanged)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping
from uuid import uuid4

from hlm.observability import ComponentId, log_decision

from .models import ChartSessionScope
from .reset_policy import (
    LIVE_RESET_DISCARDS_WHOLE_PREVIEW,
    extract_preserved_preferences,
    preview_has_in_flight_lines,
)
from .revision import collect_scope_alignment_blockers

_RESET_BLOCKER_CONFIRM = "reset_confirm_required"
_RESET_BLOCKER_GATE = "reset_flat_gate_failed"
_RESET_BLOCKER_IN_FLIGHT = "preview:in_flight_action_line"
_RESET_BLOCKER_UNRESOLVED_EXCHANGE = "chart:unresolved_exchange_operation"
_RESET_BLOCKER_REAL_SESSION = "session:real_session_active"
_RESET_BLOCKER_PENDING_ENTRY = "session:pending_entry_active"


@dataclass(frozen=True, slots=True)
class ChartResetGateSnapshot:
    """Injected gate outcome — production uses ``assess_safe_reset_flat_gate``."""

    ok: bool
    blockers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChartResetRequest:
    scope: ChartSessionScope
    mode: str  # live_safe_setup | sim_lab
    confirm: bool
    gate: ChartResetGateSnapshot
    body: Mapping[str, Any] = field(default_factory=dict)
    pending_unresolved_exchange: bool = False


@dataclass(frozen=True, slots=True)
class ChartResetOutcome:
    ok: bool
    blockers: tuple[str, ...] = ()
    preview_discarded: bool = False
    preserved_preferences: Mapping[str, str] = field(default_factory=dict)
    idempotent_noop: bool = False
    new_preview_id: str | None = None
    client_revision_watermark: int | None = None


class CentralChartLineManagerReset:
    """
    Chart-line reset authority for V2 harness.

    Legacy ``safe_reset_setup`` still owns drawings/SIM lab/archive; this module owns
    preview line clearing semantics and reset gates that touch ``action_lines``.
    """

    def assess(self, request: ChartResetRequest, *, preview: Mapping[str, Any] | None, session_doc: Mapping[str, Any] | None) -> ChartResetOutcome:
        blockers = list(
            collect_scope_alignment_blockers(
                scope=request.scope,
                preview=preview,
                session_doc=session_doc,
            )
        )
        if preview is None:
            blockers = [b for b in blockers if b != "preview_missing"]
        if not request.confirm:
            blockers.append(_RESET_BLOCKER_CONFIRM)
        if not request.gate.ok:
            blockers.extend(request.gate.blockers or (_RESET_BLOCKER_GATE,))
        if preview_has_in_flight_lines(preview):
            blockers.append(_RESET_BLOCKER_IN_FLIGHT)
        if request.pending_unresolved_exchange:
            blockers.append(_RESET_BLOCKER_UNRESOLVED_EXCHANGE)
        if session_doc:
            if session_doc.get("real_session_active"):
                blockers.append(_RESET_BLOCKER_REAL_SESSION)
            if session_doc.get("pending_entry_session_active") or session_doc.get("pending_entry_active"):
                blockers.append(_RESET_BLOCKER_PENDING_ENTRY)
            pending_removals = session_doc.get("chart_line_pending_removals") or {}
            if pending_removals:
                blockers.append(_RESET_BLOCKER_UNRESOLVED_EXCHANGE)
            omap = session_doc.get("order_map") or {}
            for row in omap.values() if isinstance(omap, dict) else []:
                if isinstance(row, dict) and row.get("pending_cancel") and row.get("pending_amend_ambiguous"):
                    blockers.append(_RESET_BLOCKER_UNRESOLVED_EXCHANGE)
        if blockers:
            outcome = ChartResetOutcome(ok=False, blockers=tuple(dict.fromkeys(blockers)))
            self._log(request, outcome)
            return outcome
        if preview is None and request.mode == "live_safe_setup":
            outcome = ChartResetOutcome(ok=True, idempotent_noop=True, preview_discarded=False)
            self._log(request, outcome)
            return outcome
        preserved = extract_preserved_preferences(preview, request.body)
        outcome = ChartResetOutcome(
            ok=True,
            preview_discarded=LIVE_RESET_DISCARDS_WHOLE_PREVIEW and request.mode == "live_safe_setup",
            preserved_preferences=preserved,
            new_preview_id=f"hlm-prev-{uuid4().hex[:16]}",
            client_revision_watermark=0,
        )
        self._log(request, outcome)
        return outcome

    def apply_preview_discard(self, preview: dict[str, Any] | None) -> None:
        """Harness helper: caller deletes file; marks discard intent."""
        _ = preview

    def build_fresh_preview_seed(
        self,
        *,
        scope: ChartSessionScope,
        preserved_preferences: Mapping[str, str],
        new_preview_id: str,
        primary_side: str = "long",
    ) -> dict[str, Any]:
        """Minimal post-reset preview (empty lines) for prepare/sync — matches live_prepare expectations."""
        return {
            "symbol": scope.normalized_symbol(),
            "live_setup_id": scope.live_setup_id,
            "revision": 1,
            "preview_id": new_preview_id,
            "primary_side": primary_side,
            "action_lines": [],
            "order_plan": {"pending": [], "cancel": []},
            "strategy": dict(preserved_preferences),
            "exchange_writes": 0,
        }

    def reject_stale_preview_rehydrate(
        self,
        *,
        scope: ChartSessionScope,
        current_watermark: int,
        incoming_preview: Mapping[str, Any],
    ) -> str | None:
        """Block delayed WS/REST payloads from restoring pre-reset lines."""
        inc_rev = incoming_preview.get("revision")
        try:
            rev = int(inc_rev) if inc_rev is not None else None
        except (TypeError, ValueError):
            return "stale_preview_rehydrate_invalid_revision"
        if rev is not None and rev <= current_watermark:
            return "stale_preview_rehydrate_rejected"
        prev_live = str(incoming_preview.get("live_setup_id") or "").strip()
        if prev_live and prev_live != scope.live_setup_id:
            return "stale_preview_rehydrate_live_setup_mismatch"
        if incoming_preview.get("action_lines") and current_watermark == 0:
            return "stale_preview_rehydrate_lines_after_reset"
        return None

    def _log(self, request: ChartResetRequest, outcome: ChartResetOutcome) -> None:
        log_decision(
            ComponentId.CHART,
            event_name="chart_line_reset",
            message=f"Chart reset {request.mode}",
            decision="ok" if outcome.ok else "blocked",
            inputs={
                "symbol": request.scope.normalized_symbol(),
                "live_setup_id": request.scope.live_setup_id,
                "trade_generation": str(request.scope.trade_generation),
                "mode": request.mode,
            },
            result={
                "blockers": list(outcome.blockers),
                "preview_discarded": outcome.preview_discarded,
                "idempotent": outcome.idempotent_noop,
            },
        )