"""Bybit fast execution WS payloads — parse + execId dedupe (HLM, no network)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

TOPIC_FAST_LINEAR = "execution.fast.linear"
TOPIC_FAST = "execution.fast"
TOPIC_FULL = "execution"
TOPIC_FULL_LINEAR = "execution.linear"

EXEC_ORDER_COMPOSITE_SEP = "#eo#"


def composite_execution_identity(exec_id: str, order_id: str | None) -> str:
    """Canonical ledger/dedupe identity when exchange execId is shared across orders."""
    eid = str(exec_id or "").strip()
    oid = str(order_id or "").strip()
    if not eid:
        return ""
    if oid:
        return f"{eid}{EXEC_ORDER_COMPOSITE_SEP}{oid}"
    return eid


def merge_book_slot_key(exec_id: str, order_id: str) -> str:
    eid = str(exec_id or "").strip()
    oid = str(order_id or "").strip()
    if not eid:
        return ""
    if not oid:
        return f"{eid}{EXEC_ORDER_COMPOSITE_SEP}__pending_order__"
    return composite_execution_identity(eid, oid)


@dataclass(frozen=True)
class HlmRawExecution:
    source: Literal["fast", "full"]
    symbol: str
    exec_id: str
    order_id: str
    order_link_id: str
    side: str
    exec_type: str
    exec_qty: Decimal
    exec_price: Decimal
    exec_time: str
    seq: int | None
    position_idx: int | None
    fee: Decimal | None
    fee_currency: str | None
    is_maker: bool | None
    duplicate: bool
    ignored_reason: str | None
    partial_label: str
    raw: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "symbol": self.symbol,
            "exec_id": self.exec_id,
            "order_id": self.order_id,
            "order_link_id": self.order_link_id,
            "side": self.side,
            "exec_type": self.exec_type,
            "exec_qty": format(self.exec_qty, "f"),
            "exec_price": format(self.exec_price, "f"),
            "exec_time": self.exec_time,
            "seq": self.seq,
            "positionIdx": self.position_idx,
            "fee": format(self.fee, "f") if self.fee is not None else None,
            "fee_currency": self.fee_currency,
            "is_maker": self.is_maker,
            "duplicate": self.duplicate,
            "ignored_reason": self.ignored_reason,
            "partial_label": self.partial_label,
        }


def _dec(x: Any) -> Decimal | None:
    if x is None or x == "":
        return None
    try:
        d = Decimal(str(x))
        if d <= 0:
            return None
        return d
    except (InvalidOperation, ValueError):
        return None


def _int(x: Any) -> int | None:
    try:
        if x is None or x == "":
            return None
        return int(x)
    except (TypeError, ValueError):
        return None


def partial_fill_label(item: dict[str, Any]) -> str:
    try:
        leaves = _dec(item.get("leavesQty"))
        order_qty = _dec(item.get("orderQty"))
        if leaves is not None and order_qty is not None:
            return "YES" if leaves > 0 else "NO"
    except Exception:
        pass
    cum = _dec(item.get("cumExecQty"))
    order_qty = _dec(item.get("orderQty"))
    if cum is not None and order_qty is not None and order_qty > 0:
        return "YES" if cum < order_qty else "NO"
    return "UNKNOWN"


def topic_kind(topic: str) -> Literal["fast", "full", "unknown"]:
    t = str(topic or "").strip().lower()
    if t in (TOPIC_FAST_LINEAR, TOPIC_FAST):
        return "fast"
    if t in (TOPIC_FULL, TOPIC_FULL_LINEAR):
        return "full"
    return "unknown"


def iter_execution_items(message: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    topic = str(message.get("topic") or "")
    kind = topic_kind(topic)
    data = message.get("data")
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return kind, []
    rows = [x for x in data if isinstance(x, dict)]
    return kind, rows


def classify_raw_execution(
    item: dict[str, Any],
    *,
    source: Literal["fast", "full"],
    seen_exec_ids: set[str],
) -> HlmRawExecution | None:
    exec_type = str(item.get("execType") or item.get("exec_type") or "Trade").strip()
    if exec_type and exec_type.lower() != "trade":
        return HlmRawExecution(
            source=source,
            symbol=str(item.get("symbol") or "").upper(),
            exec_id=str(item.get("execId") or ""),
            order_id=str(item.get("orderId") or ""),
            order_link_id=str(item.get("orderLinkId") or ""),
            side=str(item.get("side") or ""),
            exec_type=exec_type,
            exec_qty=Decimal("0"),
            exec_price=Decimal("0"),
            exec_time=str(item.get("execTime") or ""),
            seq=_int(item.get("seq")),
            position_idx=_int(item.get("positionIdx")),
            fee=_dec(item.get("execFee")),
            fee_currency=str(item.get("feeCurrency") or "") or None,
            is_maker=None,
            duplicate=False,
            ignored_reason=f"non-trade execType={exec_type}",
            partial_label="UNKNOWN",
            raw=item,
        )
    qty = _dec(item.get("execQty"))
    if qty is None:
        return None
    price = _dec(item.get("execPrice")) or Decimal("0")
    exec_id = str(item.get("execId") or "").strip()
    order_id = str(item.get("orderId") or "").strip()
    slot_key = merge_book_slot_key(exec_id, order_id) if exec_id else ""
    duplicate = bool(slot_key) and slot_key in seen_exec_ids
    if slot_key and not duplicate:
        seen_exec_ids.add(slot_key)
    fee = _dec(item.get("execFee"))
    return HlmRawExecution(
        source=source,
        symbol=str(item.get("symbol") or "").upper(),
        exec_id=exec_id,
        order_id=str(item.get("orderId") or ""),
        order_link_id=str(item.get("orderLinkId") or ""),
        side=str(item.get("side") or ""),
        exec_type=exec_type or "Trade",
        exec_qty=qty,
        exec_price=price,
        exec_time=str(item.get("execTime") or ""),
        seq=_int(item.get("seq")),
        position_idx=_int(item.get("positionIdx")),
        fee=fee,
        fee_currency=str(item.get("feeCurrency") or "") or None,
        is_maker=None,
        duplicate=duplicate,
        ignored_reason=None,
        partial_label=partial_fill_label(item),
        raw=item,
    )


def ingest_ws_message(
    message: dict[str, Any],
    *,
    seen_exec_ids: set[str],
) -> list[HlmRawExecution]:
    from .hlm_ws_execution_telemetry_v1 import record_parser_rejection, record_parsed_execution

    topic = str(message.get("topic") or "")
    kind, rows = iter_execution_items(message)
    if kind == "unknown":
        record_parser_rejection("unknown_topic_or_shape", topic=topic)
        try:
            from .hlm_execution_trace_v1 import trace_ws_parser_rejection

            trace_ws_parser_rejection("unknown_topic_or_shape", topic=topic)
        except Exception:
            pass
        return []
    out: list[HlmRawExecution] = []
    for row in rows:
        view = classify_raw_execution(row, source=kind, seen_exec_ids=seen_exec_ids)
        if view is not None:
            record_parsed_execution(
                source=kind,
                duplicate=bool(view.duplicate),
                ignored=bool(view.ignored_reason),
            )
            try:
                from .hlm_execution_trace_v1 import trace_emit

                trace_emit(
                    stage="ws_parser",
                    event_type="ws_execution_parsed",
                    payload=view.to_dict(),
                )
            except Exception:
                pass
            out.append(view)
        else:
            record_parser_rejection("classify_rejected", topic=topic)
            try:
                from .hlm_execution_trace_v1 import trace_ws_parser_rejection

                trace_ws_parser_rejection(
                    "classify_rejected",
                    topic=topic,
                    detail={"row_keys": list(row.keys())[:40] if isinstance(row, dict) else []},
                )
            except Exception:
                pass
    return out