"""Central trading manager — coordinator-backed intents only (no writes)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hlm.observability import ComponentId, log_decision

from .action_families import strategy_family_for_action
from .intents import TradingActionIntent, TradingDecisionOutcome, TradingDecisionRequest
from .legacy_coordinator_bridge import evaluate_trade_coordinator_legacy
from .operation_keys import execution_target_ref, logical_operation_key

WAIT = "WAIT"

_SHORT_CLOSE_REST_UNRESOLVED = (
    "SHORT primary Close Rest automatic placement vs long-primary parity remains legacy-coordinator "
    "owned; V2 does not invent alternate close-rest trigger rules in 3e.1."
)




def _decimal_qty(raw: Any) -> Decimal | None:
    if raw is None:
        return None
    try:
        return Decimal(str(raw))
    except (TypeError, ValueError, ArithmeticError):
        return None


class CentralTradingManagerEvaluator:
    """One decision engine for LONG and SHORT primary via ``DirectionProfile`` + legacy coordinator body."""

    def decide(self, request: TradingDecisionRequest) -> TradingDecisionOutcome:
        view = request.state_view
        corr = request.correlation_id or view.correlation_id
        blocked: tuple[dict[str, Any], ...] = ()
        primary = WAIT
        primary_reason = "decision_deferred_evidence_not_ready"
        intents: list[TradingActionIntent] = []
        coord_main = view.main_state
        unresolved: list[str] = []

        if request.direction_profile.primary_position_side == "short":
            unresolved.append(_SHORT_CLOSE_REST_UNRESOLVED)

        if not view.decision_evidence_ready:
            log_decision(
                ComponentId.TRADING_MANAGER,
                event_name="trading_decision_deferred",
                message="Trading decision deferred — state evidence not ready",
                decision="defer",
                inputs={
                    "main_state": view.main_state,
                    "correlation_id": corr,
                    "blockers": list(view.evidence_blockers + view.scope_alignment_blockers),
                },
                result={"execution_authorization_eligible": False},
            )
            return TradingDecisionOutcome(
                primary_action=primary,
                primary_reason=primary_reason,
                intents=(),
                newly_emitted_operation_keys=(),
                blocked_actions=blocked,
                lifecycle_confirmation_eligible=view.lifecycle_confirmation_eligible,
                execution_authorization_eligible=False,
                decision_revision=view.state_revision,
                correlation_id=corr,
                coordinator_main_state=coord_main,
                unresolved_notes=tuple(unresolved),
            )

        doc = request.session.legacy_mutable_copy()
        live = view.live_setup_id
        doc["primary_side"] = request.direction_profile.primary_position_side
        acct = dict(doc.get("accounting") or {})
        long_d = _decimal_qty(acct.get("long_qty"))
        short_d = _decimal_qty(acct.get("short_qty"))
        preview = dict(request.preview) if request.preview is not None else None

        coord = evaluate_trade_coordinator_legacy(
            session_doc=doc,
            symbol=view.symbol,
            live_setup_id=view.live_setup_id,
            accounting_long=long_d,
            accounting_short=short_d,
            open_orders=request.open_orders,
            open_orders_snapshot_ok=request.open_orders_book_ok,
            preview=preview,
            source_path=request.source_path,
        )
        coord_main = str(coord.get("main_state") or view.main_state)
        primary = str(coord.get("primary_next_action") or WAIT)
        primary_reason = str(coord.get("primary_reason") or "")
        allowed = tuple(coord.get("allowed_actions") or ())
        blocked = tuple(dict(x) for x in (coord.get("blocked_actions") or ()))

        new_keys: list[str] = []
        for row in allowed:
            action = str(row.get("action") or "")
            action_id = str(row.get("action_id") or action)
            reason = str(row.get("reason") or "")
            target = execution_target_ref(
                action=action,
                preview=request.preview,
                session_doc=doc,
            )
            op_key = logical_operation_key(
                live_setup_id=live,
                trade_generation=view.trade_generation,
                action=action,
                target_ref=target,
            )
            if op_key in request.prior_operation_keys:
                continue
            intents.append(
                TradingActionIntent(
                    action=action,
                    action_id=action_id,
                    reason=reason,
                    strategy_family=strategy_family_for_action(action),
                    operation_key=op_key,
                    is_primary=action == primary and primary != WAIT,
                )
            )
            new_keys.append(op_key)

        log_decision(
            ComponentId.TRADING_MANAGER,
            event_name="trading_decision_evaluated",
            message="Trading action intents derived from coordinator",
            decision=primary,
            inputs={
                "main_state": coord_main,
                "correlation_id": corr,
                "intent_count": len(intents),
            },
            result={
                "execution_authorization_eligible": False,
                "lifecycle_confirmation_eligible": view.lifecycle_confirmation_eligible,
            },
        )
        return TradingDecisionOutcome(
            primary_action=primary,
            primary_reason=primary_reason,
            intents=tuple(intents),
            newly_emitted_operation_keys=tuple(new_keys),
            blocked_actions=blocked,
            lifecycle_confirmation_eligible=view.lifecycle_confirmation_eligible,
            execution_authorization_eligible=False,
            decision_revision=view.state_revision,
            correlation_id=corr,
            coordinator_main_state=coord_main,
            unresolved_notes=tuple(unresolved),
        )