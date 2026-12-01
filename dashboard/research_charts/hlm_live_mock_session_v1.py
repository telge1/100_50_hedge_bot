"""LIVE mock worker session — queue, book, worker engine, persistence."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from .hlm_combined_be_v1 import compute_combined_be
from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_live_execution_store_v1 import load_session, resolve_mock_exec_dir, save_session
from .hlm_live_gate_v1 import assert_live_execution_locked, require_live_preview_enabled, require_mock_execution_enabled
from .hlm_live_hedge_line_drag_sync_v1 import prepare_hedge_line_cancel_replace
from .hlm_live_mock_exchange_adapter_v1 import MockExchangeBook
from .hlm_live_order_prepare_v1 import exchange_snapshot_for_preview, rebuild_order_preparation
from .hlm_live_store_v1 import load_preview
from .hlm_live_worker_queue_v1 import serialized_setup
from .hlm_worker_engine_v1 import HlmWorkerEngine


class LiveMockSession:
    def __init__(self, *, symbol: str, live_setup_id: str, preview: dict[str, Any], root: Path | None = None) -> None:
        require_mock_execution_enabled()
        require_live_preview_enabled()
        assert_live_execution_locked()
        self.symbol = symbol.upper()
        self.live_setup_id = live_setup_id
        self.preview = preview
        self.root = root or resolve_mock_exec_dir()
        self.base_setup_id = live_setup_id.replace("-live", "")
        self.book = MockExchangeBook(symbol=self.symbol, base_setup_id=self.base_setup_id)
        self.engine = HlmWorkerEngine()
        self.engine._require_full = True
        self.revision = int(preview.get("revision") or 0)
        self._register_worker_setup()

    def _register_worker_setup(self) -> None:
        import research_charts.hlm_setup_registry_v1 as reg

        data = {}
        path_fn = reg._registry_path
        try:
            p = path_fn()
            if p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, AttributeError):
            data = {}
        data[self.symbol] = self.base_setup_id
        try:
            path_fn().write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass

    def start_mock(self, *, body: dict[str, Any] | None = None) -> dict[str, Any]:
        from .hlm_live_conditional_prepare_v1 import prepare_main_long_open

        with serialized_setup(self.symbol, self.live_setup_id):
            body = body or {"readiness_variant": "B"}
            rebuild_order_preparation(self.preview, body=body)
            placed: list[dict[str, Any]] = []
            strat = self.preview.get("strategy") or {}
            q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
            if self.book.long_qty <= 0 and q0 > 0:
                lim = strat.get("limit_price")
                prep = prepare_main_long_open(
                    symbol=self.symbol,
                    live_setup_id=self.live_setup_id,
                    live_line_ref="mock-entry",
                    revision=int(self.preview.get("revision") or 0),
                    entry_type=str(strat.get("entry_type") or "Market"),
                    qty=q0,
                    limit_price=Decimal(str(lim)) if lim is not None else None,
                )
                if prep.get("ok"):
                    row = self.book.place_prepared(prep, hedge_action="main_long_open")
                    if row.get("ok"):
                        placed.append(row)
            self._persist()
            return {
                "ok": True,
                "mock_armed": True,
                "execution_locked": True,
                "placed_orders": placed,
                "preview_revision": self.preview.get("revision"),
                "mock_write_count": self.book.mock_write_count,
                "actual_exchange_writes": 0,
            }

    def fill_order(self, order_id: str, *, price: str | None = None) -> dict[str, Any]:
        with serialized_setup(self.symbol, self.live_setup_id):
            px = Decimal(price) if price else None
            fast, full = self.book.fill(order_id, price=px)
            self.engine.ingest_ws_message(fast)
            results = self.engine.ingest_ws_message(full)
            self._sync_positions_to_engine()
            st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
            acct = st.accounting
            be = compute_combined_be(acct, None, calculated_at="mock") if acct else None
            dynamic_exit = None
            if acct and be and be.price is not None:
                from .hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
                from .hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop, build_e2_full_short_sl_trading_stop

                px = format(be.price, "f")
                levels = {"long_tp": px, "short_sl": px}
                sync = plan_dynamic_be_exit_sync(
                    symbol=self.symbol,
                    setup_id=self.base_setup_id,
                    accounting=acct,
                    position_snapshot=None,
                    calculated_at="mock",
                    exit_levels=levels,
                    existing_legs={},
                )
                dynamic_exit = {
                    "ok": True,
                    "prepare_only": True,
                    "dynamic_exit_sync": sync,
                    "long_tp_prepare": build_e1_full_long_tp_trading_stop(
                        symbol=self.symbol,
                        setup_id=self.base_setup_id,
                        take_profit=be.price,
                    ),
                    "short_sl_prepare": build_e2_full_short_sl_trading_stop(
                        symbol=self.symbol,
                        setup_id=self.base_setup_id,
                        short_qty=acct.short_qty,
                        stop_loss=be.price,
                    )
                    if acct.short_qty > 0
                    else None,
                    "safety_blockers": ["F0G"],
                    "exchange_writes": 0,
                    "actual_exchange_writes": 0,
                }
            self._persist()
            return {
                "ok": True,
                "worker_results": results,
                "accounting": acct.to_dict() if acct else None,
                "combined_be": be.to_dict() if be else None,
                "dynamic_exit_prepare": dynamic_exit,
                "book": self.book.snapshot(),
                "actual_exchange_writes": 0,
            }

    def execute_hedge_line_cr(
        self,
        *,
        line_ref: str | None,
        sim_drawing_id: str | None,
        new_trigger: str,
        existing_order_id: str | None = None,
    ) -> dict[str, Any]:
        from .hlm_live_drawing_ref_v1 import resolve_preview_line

        with serialized_setup(self.symbol, self.live_setup_id):
            line = resolve_preview_line(
                self.preview,
                live_line_ref=line_ref,
                sim_drawing_id=sim_drawing_id,
            )
            old = Decimal(str(line.get("trigger_price_exchange") or "0"))
            new_px = Decimal(str(new_trigger))
            snap = exchange_snapshot_for_preview(
                self.preview,
                {
                    "mock_long_qty": self.book.long_qty,
                    "mock_short_qty": self.book.short_qty,
                    "readiness_variant": "B",
                },
            )
            plan = prepare_hedge_line_cancel_replace(
                preview=self.preview,
                line=line,
                old_trigger=old,
                new_trigger=new_px,
                snap=snap,
                existing_order={"orderId": existing_order_id} if existing_order_id else None,
            )
            if existing_order_id:
                cancel = self.book.cancel(existing_order_id)
                if not cancel.get("ok") and cancel.get("error") == "order_already_filled":
                    return {"ok": False, "blocked": True, "reason": "one_shot_filled", "plan": plan}
                if not cancel.get("ok"):
                    return {"ok": False, "error": cancel.get("error"), "plan": plan}
            line["trigger_price_exchange"] = format(new_px, "f")
            self.preview["revision"] = int(self.preview.get("revision") or 0) + 1
            rebuild_order_preparation(
                self.preview,
                body={
                    "readiness_variant": "B",
                    "mock_long_qty": self.book.long_qty,
                    "mock_short_qty": self.book.short_qty,
                },
            )
            rep = None
            for prep in self.preview.get("prepared_orders") or []:
                if prep.get("live_line_ref") == line.get("live_line_ref") and prep.get("ok"):
                    rep = self.book.place_prepared(prep, hedge_action=str(line.get("hedge_action")))
                    break
            self._persist()
            return {
                "ok": True,
                "cancel_replace_plan": plan,
                "replacement": rep,
                "mock_write_count": self.book.mock_write_count,
                "actual_exchange_writes": 0,
            }

    def _sync_positions_to_engine(self) -> None:
        st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
        st.position_long = {"size": format(self.book.long_qty, "f"), "avgPrice": format(self.book.long_avg or 0, "f")}
        st.position_short = {"size": format(self.book.short_qty, "f"), "avgPrice": format(self.book.short_avg or 0, "f")}

    def _persist(self) -> None:
        doc = {
            "symbol": self.symbol,
            "live_setup_id": self.live_setup_id,
            "preview_revision": self.preview.get("revision"),
            "mock_exchange": self.book.to_dict(),
            "worker_setup_id": self.base_setup_id,
        }
        save_session(doc, root=self.root)

    @classmethod
    def load(cls, *, symbol: str, live_setup_id: str, preview: dict[str, Any], root: Path | None = None) -> "LiveMockSession":
        sess = cls(symbol=symbol, live_setup_id=live_setup_id, preview=preview, root=root)
        raw = load_session(symbol, live_setup_id, root=root)
        if raw and raw.get("mock_exchange"):
            sess.book = MockExchangeBook.from_dict(raw["mock_exchange"])
        return sess


def open_mock_session(symbol: str, live_setup_id: str) -> LiveMockSession:
    preview = load_preview(symbol, live_setup_id)
    if not preview:
        raise HlmHedgeValidationError("no live preview")
    return LiveMockSession.load(symbol=symbol, live_setup_id=live_setup_id, preview=preview)