"""Merge fast + full Bybit execution events for HLM accounting."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Iterable, Literal

from .hlm_combined_be_v1 import compute_combined_be
from .hlm_fast_execution_v1 import (
    HlmRawExecution,
    composite_execution_identity,
    ingest_ws_message,
    merge_book_slot_key,
)  # noqa: F401 — ingest_raw_execution
from .hlm_position_model_v1 import HlmPositionSnapshot, utc_now_iso
from .hlm_setup_ledger_v1 import HlmSetupFill, apply_fill, replay_ledger

MergeStatus = Literal["applied", "duplicate", "ignored", "pending_full", "upgraded"]


@dataclass
class MergedExecution:
    exec_id: str
    symbol: str
    order_id: str
    order_link_id: str
    fast_seen: bool = False
    full_seen: bool = False
    qty: Decimal | None = None
    price: Decimal | None = None
    side: str = ""
    position_idx: int | None = None
    fee: Decimal | None = None
    fee_currency: str | None = None
    exec_time: str = ""
    partial_label: str = "UNKNOWN"
    accounting_applied: bool = False

    def enrich_from(self, raw: HlmRawExecution) -> None:
        if raw.ignored_reason:
            return
        if raw.source == "fast":
            self.fast_seen = True
        else:
            self.full_seen = True
        self.symbol = raw.symbol or self.symbol
        self.order_id = raw.order_id or self.order_id
        self.order_link_id = raw.order_link_id or self.order_link_id
        self.side = raw.side or self.side
        if raw.exec_qty > 0:
            self.qty = raw.exec_qty
        if raw.exec_price > 0:
            self.price = raw.exec_price
        if raw.position_idx is not None:
            self.position_idx = raw.position_idx
        if raw.fee is not None:
            self.fee = raw.fee
            self.fee_currency = raw.fee_currency
        if raw.exec_time:
            self.exec_time = raw.exec_time
        if raw.partial_label != "UNKNOWN":
            self.partial_label = raw.partial_label

    def ready_for_accounting(self) -> bool:
        if self.accounting_applied:
            return False
        if self.qty is None or self.price is None or self.qty <= 0:
            return False
        return self.full_seen or self.fast_seen

    def to_dict(self) -> dict[str, Any]:
        return {
            "exec_id": self.exec_id,
            "symbol": self.symbol,
            "fast_seen": self.fast_seen,
            "full_seen": self.full_seen,
            "qty": format(self.qty, "f") if self.qty is not None else None,
            "price": format(self.price, "f") if self.price is not None else None,
            "position_idx": self.position_idx,
            "fee": format(self.fee, "f") if self.fee is not None else None,
            "accounting_applied": self.accounting_applied,
            "partial_label": self.partial_label,
        }


@dataclass
class ExecutionMergeBook:
    """Fast hint + full enrichment; full data never discarded when execId matches."""

    seen_exec_ids: set[str] = field(default_factory=set)
    merges: dict[str, MergedExecution] = field(default_factory=dict)

    def ingest_message(self, message: dict[str, Any]) -> list[tuple[MergeStatus, MergedExecution]]:
        events = ingest_ws_message(message, seen_exec_ids=self.seen_exec_ids)
        results: list[tuple[MergeStatus, MergedExecution]] = []
        for ev in events:
            status, merged = self._ingest_one(ev)
            results.append((status, merged))
            try:
                from .hlm_execution_trace_v1 import trace_accounting_flow

                trace_accounting_flow(
                    event_type="ws_merge_status",
                    symbol=merged.symbol or None,
                    payload={
                        "path": "execution_merge_book",
                        "topic": message.get("topic"),
                        "merge_status": status,
                        "exec_id": merged.exec_id,
                        "order_link_id": merged.order_link_id,
                        "order_id": merged.order_id,
                        "fast_seen": merged.fast_seen,
                        "full_seen": merged.full_seen,
                        "position_idx": merged.position_idx,
                        "duplicate": ev.duplicate,
                        "ignored_reason": ev.ignored_reason,
                        "merged": merged.to_dict(),
                    },
                )
            except Exception:
                pass
        return results

    def _slot_key(self, ev: HlmRawExecution) -> str:
        return merge_book_slot_key(ev.exec_id, ev.order_id)

    def _ingest_one(self, ev: HlmRawExecution) -> tuple[MergeStatus, MergedExecution]:
        slot = self._slot_key(ev)
        if ev.ignored_reason:
            stub = self.merges.get(slot) or MergedExecution(
                exec_id=ev.exec_id, symbol=ev.symbol, order_id=ev.order_id, order_link_id=ev.order_link_id
            )
            return "ignored", stub
        if ev.duplicate and slot in self.merges:
            merged = self.merges[slot]
            had_full = merged.full_seen
            had_qty_price = merged.qty is not None and merged.price is not None
            if ev.source == "full" and not merged.full_seen:
                merged.enrich_from(ev)
                if not had_full and merged.fast_seen:
                    return "upgraded", merged
            elif not ev.ignored_reason:
                merged.enrich_from(ev)
            if (
                not merged.accounting_applied
                and merged.ready_for_accounting()
                and not had_qty_price
                and merged.qty is not None
                and merged.price is not None
            ):
                return "upgraded", merged
            return "duplicate", merged
        merged = self.merges.get(slot)
        if merged is None:
            merged = MergedExecution(
                exec_id=ev.exec_id,
                symbol=ev.symbol,
                order_id=ev.order_id,
                order_link_id=ev.order_link_id,
            )
            self.merges[slot] = merged
        had_full = merged.full_seen
        merged.enrich_from(ev)
        if ev.source == "full" and not had_full and merged.fast_seen:
            return "upgraded", merged
        if ev.source == "fast" and not merged.full_seen:
            return "pending_full", merged
        return "applied", merged

    def pending_count(self) -> int:
        return sum(
            1
            for m in self.merges.values()
            if m.ready_for_accounting() and not m.accounting_applied and m.fast_seen and not m.full_seen
        )

    def ingest_raw_execution(self, ev: HlmRawExecution) -> tuple[MergeStatus, MergedExecution]:
        """REST or synthetic full execution — same canonical merge path as WS."""
        return self._ingest_one(ev)

    def merged_for_exec_order(self, exec_id: str, order_id: str) -> MergedExecution | None:
        slot = merge_book_slot_key(str(exec_id or ""), str(order_id or ""))
        if not slot:
            return None
        return self.merges.get(slot)


def historical_plain_exec_identity_ambiguous(
    existing_fills: Iterable[Any],
    *,
    exec_id: str,
    order_id: str,
) -> bool:
    """Fail-closed when a plain historical ledger row shares execId but lacks resolvable orderId."""
    eid = str(exec_id or "").strip()
    oid = str(order_id or "").strip()
    if not eid:
        return False
    plain_rows = [
        f
        for f in existing_fills or ()
        if str(getattr(f, "execution_id", "") or "") == eid
        and not str(getattr(f, "order_id", "") or "").strip()
    ]
    if not plain_rows:
        return False
    if not oid:
        return True
    if any(str(getattr(f, "order_id", "") or "") == oid for f in existing_fills or () if str(getattr(f, "execution_id", "") or "") == eid):
        return False
    return True


def position_idx_for_fill_action(action: str, *, primary_side: str = "long") -> int | None:
    """Bybit WS often omits positionIdx on execution payloads; infer from HLM fill action."""
    from .hlm_setup_actions_v1 import (
        HEDGE_CLOSE_25,
        HEDGE_CLOSE_REST,
        HEDGE_FINAL_CLOSE,
        HEDGE_OPEN_50,
        MAIN_LONG_CLOSE,
        MAIN_LONG_OPEN,
        MAIN_SHORT_CLOSE,
        MAIN_SHORT_OPEN,
        RE_HEDGE_50,
    )

    side = str(primary_side or "long").strip().lower()
    if action in (MAIN_LONG_OPEN, MAIN_LONG_CLOSE):
        return 1
    if action in (MAIN_SHORT_OPEN, MAIN_SHORT_CLOSE):
        return 2
    if action in (HEDGE_OPEN_50, RE_HEDGE_50, HEDGE_CLOSE_25, HEDGE_CLOSE_REST, HEDGE_FINAL_CLOSE):
        return 1 if side == "short" else 2
    return None


def resolve_merged_position_idx(
    merged: MergedExecution,
    action: str,
    *,
    primary_side: str = "long",
) -> int | None:
    if merged.position_idx is not None:
        return int(merged.position_idx)
    return position_idx_for_fill_action(action, primary_side=primary_side)


def raw_to_setup_fill(
    merged: MergedExecution,
    *,
    hedge_setup_id: str,
    action: str,
    data_source: str,
    primary_side: str = "long",
) -> HlmSetupFill | None:
    if merged.qty is None or merged.price is None:
        return None
    if not str(merged.order_id or "").strip():
        return None
    idx = resolve_merged_position_idx(merged, action, primary_side=primary_side)
    if idx is None:
        return None
    return HlmSetupFill(
        hedge_setup_id=hedge_setup_id,
        symbol=merged.symbol,
        execution_id=merged.exec_id,
        order_id=merged.order_id or None,
        order_link_id=merged.order_link_id or None,
        timestamp=merged.exec_time or utc_now_iso(),
        side=merged.side,
        position_idx=idx,
        action=action,
        qty=merged.qty,
        fill_price=merged.price,
        fee=merged.fee,
        fee_currency=merged.fee_currency or "USDT",
        data_source=data_source,
    )


def apply_merged_to_ledger(
    book: ExecutionMergeBook,
    merged: MergedExecution,
    *,
    state,
    action: str,
    seen: set[str],
    prefer_full: bool = True,
    primary_side: str = "long",
    ledger_fills: Iterable[Any] | None = None,
) -> MergeStatus:
    if merged.accounting_applied:
        return "duplicate"
    if prefer_full and merged.fast_seen and not merged.full_seen:
        return "pending_full"
    if historical_plain_exec_identity_ambiguous(
        ledger_fills if ledger_fills is not None else (),
        exec_id=merged.exec_id,
        order_id=str(merged.order_id or ""),
    ):
        return "ignored"
    fill = raw_to_setup_fill(
        merged,
        hedge_setup_id=state.hedge_setup_id,
        action=action,
        data_source="EXECUTION_WS",
        primary_side=primary_side,
    )
    if fill is None:
        return "ignored"
    if not apply_fill(state, fill, seen=seen):
        return "duplicate"
    merged.accounting_applied = True
    return "applied"


def combined_be_after_ledger(state, snapshot: HlmPositionSnapshot | None):
    return compute_combined_be(state, snapshot, calculated_at=utc_now_iso())


def replay_merge_fixture(
    messages: list[dict[str, Any]],
    *,
    hedge_setup_id: str,
    symbol: str,
    action_by_exec: dict[str, str],
) -> tuple[ExecutionMergeBook, Any]:
    book = ExecutionMergeBook()
    for msg in messages:
        book.ingest_message(msg)
    fills: list[HlmSetupFill] = []
    for exec_id, merged in book.merges.items():
        act = action_by_exec.get(exec_id)
        if not act:
            continue
        fill = raw_to_setup_fill(merged, hedge_setup_id=hedge_setup_id, action=act, data_source="FIXTURE")
        if fill:
            fills.append(fill)
    state = replay_ledger(fills, hedge_setup_id=hedge_setup_id, symbol=symbol, data_source="FIXTURE")
    return book, state