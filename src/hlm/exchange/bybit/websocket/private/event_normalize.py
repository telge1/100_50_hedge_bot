"""Private WS message envelope parsing and topic dispatch."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from hlm.observability import ComponentId, log_decision

from .models import REQUIRED_ORDER_TOPIC, REQUIRED_POSITION_TOPIC, V2_HLM_SUBSCRIPTION_TOPICS
from .order_events import NormalizedOrderRow, OrderRowResult, normalize_order_row
from .position_events import NormalizedPositionRow, PositionRowResult, normalize_position_row


class NormalizationOutcome(str, Enum):
    SUCCESS = "success"
    PARTIAL = "partial"
    UNSUPPORTED_TOPIC = "unsupported_topic"
    INVALID_ENVELOPE = "invalid_envelope"
    STALE_GENERATION = "stale_generation"


@dataclass(frozen=True, slots=True)
class InvalidRowInfo:
    index: int
    reason: str


@dataclass(frozen=True, slots=True)
class PrivateWsNormalizedMessage:
    outcome: NormalizationOutcome
    message_id: str | None
    topic: str | None
    exchange_creation_time_ms: int | None
    connection_instance_id: str
    connection_generation: int
    received_at_mono: float
    received_at_utc_iso: str
    raw_row_count: int
    position_rows: tuple[NormalizedPositionRow, ...] = ()
    order_rows: tuple[NormalizedOrderRow, ...] = ()
    invalid_rows: tuple[InvalidRowInfo, ...] = ()
    transport_received: bool = True


def _coerce_data_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data")
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def normalize_private_ws_message(
    payload: dict[str, Any],
    *,
    connection_instance_id: str,
    connection_generation: int,
    active_connection_generation: int,
    received_at_mono: float,
    received_at_utc_iso: str,
    allowed_topics: frozenset[str] | None = None,
) -> PrivateWsNormalizedMessage:
    try:
        from hlm.observability import ComponentId, log_decision
        log_decision(
            ComponentId.WEBSOCKET_PRIVATE,
            event_name='ws_private_payload_observed',
            message='ws private payload observed',
            decision="received",
            inputs={
            "topic": payload.get("topic"),
            "message_id": payload.get("id"),
            "exchange_creation_time_ms": payload.get("creationTime"),
            "connection_instance_id": connection_instance_id,
            "connection_generation": connection_generation,
            "active_connection_generation": active_connection_generation,
            "received_at_mono": received_at_mono,
            "received_at_utc_iso": received_at_utc_iso,
        },
            result={
            "rows": [
                {
                    key: row.get(key)
                    for key in (
                        "symbol", "positionIdx", "side", "size",
                        "avgPrice", "entryPrice", "orderId", "orderLinkId",
                        "orderStatus", "qty", "leavesQty", "cumExecQty",
                        "price", "triggerPrice", "updatedTime", "seq",
                        "reduceOnly", "takeProfit", "stopLoss",
                    )
                    if key in row
                }
                for row in _coerce_data_rows(payload)
            ]
        },
        )
    except Exception:
        pass
    allowed = allowed_topics or frozenset(V2_HLM_SUBSCRIPTION_TOPICS)
    base_kwargs = {
        "connection_instance_id": connection_instance_id,
        "connection_generation": connection_generation,
        "received_at_mono": received_at_mono,
        "received_at_utc_iso": received_at_utc_iso,
        "raw_row_count": 0,
    }
    if connection_generation != active_connection_generation:
        return PrivateWsNormalizedMessage(
            outcome=NormalizationOutcome.STALE_GENERATION,
            message_id=None,
            topic=None,
            exchange_creation_time_ms=None,
            **base_kwargs,
        )
    if not isinstance(payload, dict):
        return PrivateWsNormalizedMessage(
            outcome=NormalizationOutcome.INVALID_ENVELOPE,
            message_id=None,
            topic=None,
            exchange_creation_time_ms=None,
            **base_kwargs,
        )
    topic = str(payload.get("topic") or "")
    msg_id = str(payload.get("id") or "") or None
    try:
        creation_ms = int(payload.get("creationTime") or payload.get("creation_time") or 0)
    except (TypeError, ValueError):
        creation_ms = None
    rows = _coerce_data_rows(payload)
    base_kwargs["raw_row_count"] = len(rows)
    if topic not in allowed:
        _log_normalize(
            outcome=NormalizationOutcome.UNSUPPORTED_TOPIC,
            topic=topic or None,
            connection_instance_id=connection_instance_id,
            connection_generation=connection_generation,
            message_id=msg_id,
            raw_row_count=len(rows),
            valid_count=0,
            invalid_count=0,
        )
        return PrivateWsNormalizedMessage(
            outcome=NormalizationOutcome.UNSUPPORTED_TOPIC,
            message_id=msg_id,
            topic=topic or None,
            exchange_creation_time_ms=creation_ms,
            **base_kwargs,
        )
    if not rows and topic:
        invalid = (InvalidRowInfo(0, "data_missing_or_empty"),)
        _log_normalize(
            outcome=NormalizationOutcome.PARTIAL,
            topic=topic,
            connection_instance_id=connection_instance_id,
            connection_generation=connection_generation,
            message_id=msg_id,
            raw_row_count=0,
            valid_count=0,
            invalid_count=1,
        )
        return PrivateWsNormalizedMessage(
            outcome=NormalizationOutcome.PARTIAL,
            message_id=msg_id,
            topic=topic,
            exchange_creation_time_ms=creation_ms,
            invalid_rows=invalid,
            **base_kwargs,
        )

    positions: list[NormalizedPositionRow] = []
    orders: list[NormalizedOrderRow] = []
    invalid: list[InvalidRowInfo] = []

    for idx, raw in enumerate(rows):
        if topic in (REQUIRED_POSITION_TOPIC, "position"):
            res = normalize_position_row(raw)
            if res.ok and res.row is not None:
                positions.append(res.row)
            else:
                invalid.append(InvalidRowInfo(idx, res.reason or "position_normalize_failed"))
        elif topic in (REQUIRED_ORDER_TOPIC, "order"):
            res = normalize_order_row(raw)
            if res.ok and res.row is not None:
                orders.append(res.row)
            else:
                invalid.append(InvalidRowInfo(idx, res.reason or "order_normalize_failed"))
        else:
            invalid.append(InvalidRowInfo(idx, "topic_row_mismatch"))

    valid_count = len(positions) + len(orders)
    if invalid and valid_count:
        outcome = NormalizationOutcome.PARTIAL
    elif invalid:
        outcome = NormalizationOutcome.PARTIAL
    else:
        outcome = NormalizationOutcome.SUCCESS

    _log_normalize(
        outcome=outcome,
        topic=topic,
        connection_instance_id=connection_instance_id,
        connection_generation=connection_generation,
        message_id=msg_id,
        raw_row_count=len(rows),
        valid_count=valid_count,
        invalid_count=len(invalid),
    )
    return PrivateWsNormalizedMessage(
        outcome=outcome,
        message_id=msg_id,
        topic=topic,
        exchange_creation_time_ms=creation_ms,
        position_rows=tuple(positions),
        order_rows=tuple(orders),
        invalid_rows=tuple(invalid),
        **base_kwargs,
    )


def _log_normalize(
    *,
    outcome: NormalizationOutcome,
    topic: str | None,
    connection_instance_id: str,
    connection_generation: int,
    message_id: str | None,
    raw_row_count: int,
    valid_count: int,
    invalid_count: int,
) -> None:
    log_decision(
        ComponentId.WEBSOCKET_PRIVATE,
        event_name="ws_private_message_normalized",
        message="private ws payload normalized",
        decision=outcome.value,
        inputs={
            "topic": topic,
            "connection_instance_id": connection_instance_id,
            "connection_generation": connection_generation,
            "message_id": message_id,
            "raw_row_count": raw_row_count,
            "valid_row_count": valid_count,
            "invalid_row_count": invalid_count,
        },
        level="INFO" if outcome == NormalizationOutcome.SUCCESS else "WARNING",
    )