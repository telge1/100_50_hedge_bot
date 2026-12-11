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
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_mock_exit_sync_v1 import execute_exit_drag_on_book, exit_legs_meta_from_book, sync_dynamic_exits_to_mock_book
from .hlm_live_mock_invariants_v1 import check_mock_book_invariants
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
        self.worker_paused = False
        self.manual_exit_overrides: dict[str, str] = {}
        self.emergency_lock = False
        self._order_map: dict[str, dict[str, str]] = {}
        self.entry_cancelled = False
        self.disabled_line_refs: set[str] = set()
        self.dynamic_exits_armed = str((preview.get("strategy") or {}).get("exit_phase") or "") == "dynamic"
        if (preview.get("strategy") or {}).get("initial_long_tp_price"):
            self.dynamic_exits_armed = False
        self.deferred_disabled = False
        self.setup_completed = False
        self._fills_seen = 0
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

    def _run_mock_deferred(self, *, body: dict[str, Any]) -> dict[str, Any]:
        from .hlm_live_deferred_submit_v1 import run_deferred_submissions_mock

        if self.deferred_disabled or self.setup_completed:
            return {"ok": True, "skipped": "deferred_disabled", "pending_count": 0, "placed": []}
        rebuild_order_preparation(self.preview, body=body)
        return run_deferred_submissions_mock(
            preview=self.preview,
            book=self.book,
            rebuild_body=body,
            order_map=self._order_map,
            disabled_refs=set(self.disabled_line_refs),
            entry_cancelled=self.entry_cancelled,
        )

    def _mock_rebuild_body(self, **extra: Any) -> dict[str, Any]:
        body = {
            "readiness_variant": "B",
            "mock_long_qty": self.book.long_qty,
            "mock_short_qty": self.book.short_qty,
            "mock_close_25_confirmed": self.book.hedge_close_25_fill_confirmed,
        }
        body.update(extra)
        return body

    def start_mock(self, *, body: dict[str, Any] | None = None) -> dict[str, Any]:
        from .hlm_direction_config_v1 import primary_side_from_preview
        from .hlm_live_conditional_prepare_v1 import prepare_main_long_open, prepare_main_short_open

        with serialized_setup(self.symbol, self.live_setup_id):
            body = self._mock_rebuild_body(**(body or {}))
            rebuild_order_preparation(self.preview, body=body)
            placed: list[dict[str, Any]] = []
            strat = self.preview.get("strategy") or {}
            q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
            short_primary = primary_side_from_preview(self.preview) == "short"
            if short_primary:
                from .hlm_direction_config_v1 import (
                    bias_label_for_primary_side,
                    explicit_preview_primary_side,
                )
                from .hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir, save_real_session

                if explicit_preview_primary_side(self.preview) == "short":
                    sess = load_real_session(self.symbol, self.live_setup_id, root=resolve_real_exec_dir()) or {
                        "symbol": self.symbol,
                        "live_setup_id": self.live_setup_id,
                    }
                    if str(sess.get("primary_side") or "").strip().lower() != "long":
                        sess["primary_side"] = "short"
                        sess["bias"] = bias_label_for_primary_side("short")
                        save_real_session(sess, root=resolve_real_exec_dir())
            primary_open = self.book.short_qty <= 0 if short_primary else self.book.long_qty <= 0
            if primary_open and q0 > 0:
                lim = strat.get("limit_price")
                if short_primary:
                    prep = prepare_main_short_open(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        live_line_ref="mock-entry",
                        revision=int(self.preview.get("revision") or 0),
                        entry_type=str(strat.get("entry_type") or "Market"),
                        qty=q0,
                        limit_price=Decimal(str(lim)) if lim is not None else None,
                    )
                    hedge_action = "main_short_open"
                else:
                    prep = prepare_main_long_open(
                        symbol=self.symbol,
                        live_setup_id=self.live_setup_id,
                        live_line_ref="mock-entry",
                        revision=int(self.preview.get("revision") or 0),
                        entry_type=str(strat.get("entry_type") or "Market"),
                        qty=q0,
                        limit_price=Decimal(str(lim)) if lim is not None else None,
                    )
                    hedge_action = "main_long_open"
                if prep.get("ok"):
                    row = self.book.place_prepared(prep, hedge_action=hedge_action)
                    if row.get("ok"):
                        placed.append(row)
                        if row.get("order_id"):
                            from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

                            self._order_map[LIVE_ENTRY_REF] = {
                                "order_id": str(row["order_id"]),
                                "order_link_id": str(prep.get("order_link_id") or ""),
                            }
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

    def fill_order(
        self,
        order_id: str,
        *,
        price: str | None = None,
        qty: str | Decimal | None = None,
    ) -> dict[str, Any]:
        with serialized_setup(self.symbol, self.live_setup_id):
            long_before = self.book.long_qty
            px = Decimal(price) if price else None
            q = Decimal(str(qty)) if qty is not None else None
            fast, full = self.book.fill(order_id, price=px, qty=q)
            self.engine.ingest_ws_message(fast)
            results = self.engine.ingest_ws_message(full)
            self._sync_positions_to_engine()
            st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
            acct = st.accounting
            be = compute_combined_be(acct, None, calculated_at="mock") if acct else None
            self.manual_exit_overrides.clear()
            dynamic_exit = None
            row = self.book.orders.get(order_id) or {}
            if row.get("status") == "Filled" and str(row.get("hedge_action") or "") in (
                "hedge_close_25",
                "re_hedge_50",
            ):
                for ref, mapped in list(self._order_map.items()):
                    if str(mapped.get("order_id") or "") == str(order_id):
                        self._order_map.pop(ref, None)
            from .hlm_exit_phase_v1 import arm_dynamic_exits
            from .hlm_exit_state_v1 import load_exit_state, save_exit_state
            from .hlm_live_mock_initial_tp_v1 import (
                cancel_open_hedge_orders,
                exit_levels_for_mock_session,
                flatten_open_short_remainder,
                should_arm_dynamic,
            )

            if st.fills and len(st.fills) > self._fills_seen:
                new_fills = st.fills[self._fills_seen :]
                self._fills_seen = len(st.fills)
                if should_arm_dynamic(self, new_fills):
                    self.dynamic_exits_armed = True
                    ex_st = load_exit_state(self.base_setup_id, symbol=self.symbol)
                    if ex_st:
                        save_exit_state(arm_dynamic_exits(ex_st))
            deferred = (
                self._run_mock_deferred(body=self._mock_rebuild_body()) if acct and not self.worker_paused else None
            )
            if acct and long_before > 0 and acct.long_qty <= 0 and not self.setup_completed:
                if not self.dynamic_exits_armed:
                    from .hlm_exit_remainder_apply_v1 import reconcile_initial_long_tp_setup_completion

                    comp = reconcile_initial_long_tp_setup_completion(
                        symbol=self.symbol,
                        setup_id=self.base_setup_id,
                        accounting=acct,
                        book=self.book,
                        reference_price=px,
                    )
                    self.deferred_disabled = bool(comp.get("deferred_disabled"))
                    self.setup_completed = bool(comp.get("setup_completed"))
                    self._sync_positions_to_engine()
                else:
                    cancel_open_hedge_orders(self.book)
                    self.deferred_disabled = True
                    self.setup_completed = True
                self.preview["disabled_line_refs"] = [
                    *(self.preview.get("disabled_line_refs") or []),
                    *[str(l.get("live_line_ref") or "") for l in self.preview.get("action_lines") or []],
                ]
                self.disabled_line_refs = {str(x) for x in self.preview.get("disabled_line_refs") or []}
            if acct and be and be.price is not None and not self.worker_paused:
                dynamic_exit = sync_dynamic_exits_to_mock_book(
                    book=self.book,
                    symbol=self.symbol,
                    setup_id=self.base_setup_id,
                    accounting=acct,
                    existing_legs=exit_legs_meta_from_book(self.book),
                    exit_levels=exit_levels_for_mock_session(self),
                )
            inv = check_mock_book_invariants(book=self.book, setup_id=self.base_setup_id, symbol=self.symbol)
            self._persist()
            return {
                "ok": True,
                "worker_results": results,
                "accounting": acct.to_dict() if acct else None,
                "combined_be": be.to_dict() if be else None,
                "deferred_submit": deferred,
                "dynamic_exit_sync": dynamic_exit,
                "invariants": inv,
                "book": self.book.snapshot(),
                "trading_stops": {
                    k: v for k, v in self.book.trading_stops.items() if v.get("status") == "Active"
                },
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
            snap = exchange_snapshot_for_preview(self.preview, self._mock_rebuild_body())
            plan = prepare_hedge_line_cancel_replace(
                preview=self.preview,
                line=line,
                old_trigger=old,
                new_trigger=new_px,
                snap=snap,
                existing_order={"orderId": existing_order_id} if existing_order_id else None,
            )
            if existing_order_id:
                prior = self.book.orders.get(existing_order_id) or {}
                cancel = self.book.cancel(existing_order_id)
                row_after = self.book.orders.get(existing_order_id) or {}
                if row_after.get("status") == "Filled" or prior.get("status") == "Filled":
                    self._sync_positions_to_engine()
                    st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
                    if st.accounting:
                        sync_dynamic_exits_to_mock_book(
                            book=self.book,
                            symbol=self.symbol,
                            setup_id=self.base_setup_id,
                            accounting=st.accounting,
                            existing_legs=exit_legs_meta_from_book(self.book),
                        )
                    return {"ok": False, "blocked": True, "reason": "cancel_fill_race_or_filled", "plan": plan}
                if not cancel.get("ok") and cancel.get("error") == "order_already_filled":
                    return {"ok": False, "blocked": True, "reason": "one_shot_filled", "plan": plan}
                if not cancel.get("ok"):
                    return {"ok": False, "error": cancel.get("error"), "plan": plan}
            line["trigger_price_exchange"] = format(new_px, "f")
            self.preview["revision"] = int(self.preview.get("revision") or 0) + 1
            rebuild_order_preparation(self.preview, body=self._mock_rebuild_body())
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

    def _sync_book_positions_from_engine(self) -> None:
        st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
        acct = st.accounting
        if not acct:
            return
        self.book.long_qty = acct.long_qty
        self.book.short_qty = acct.short_qty
        self.book.long_avg = acct.long_avg
        self.book.short_avg = acct.short_avg

    def execute_exit_line_cr(self, *, leg: str, new_price: str, manual: bool = True) -> dict[str, Any]:
        with serialized_setup(self.symbol, self.live_setup_id):
            lg = leg if leg in ("long_tp", "short_sl") else None
            if not lg:
                return {"ok": False, "error": "invalid_leg"}
            px = round_trade_price(self.symbol, Decimal(str(new_price)))
            st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
            acct = st.accounting
            if acct is None:
                return {"ok": False, "error": "no_accounting"}
            if manual:
                self.manual_exit_overrides[lg] = format(px, "f")
            out = execute_exit_drag_on_book(
                book=self.book,
                leg=lg,
                symbol=self.symbol,
                setup_id=self.base_setup_id,
                target_price=px,
                long_qty=acct.long_qty,
                short_qty=acct.short_qty,
            )
            inv = check_mock_book_invariants(book=self.book, setup_id=self.base_setup_id, symbol=self.symbol)
            self._persist()
            out["invariants"] = inv
            return out

    def pause_mock_worker(self) -> dict[str, Any]:
        with serialized_setup(self.symbol, self.live_setup_id):
            self.worker_paused = True
            self._persist()
            return {"ok": True, "worker_paused": True, "actual_exchange_writes": 0}

    def resume_mock_worker(self) -> dict[str, Any]:
        with serialized_setup(self.symbol, self.live_setup_id):
            self.worker_paused = False
            st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
            synced = None
            if st.accounting:
                synced = sync_dynamic_exits_to_mock_book(
                    book=self.book,
                    symbol=self.symbol,
                    setup_id=self.base_setup_id,
                    accounting=st.accounting,
                    existing_legs=exit_legs_meta_from_book(self.book),
                    manual_drag_leg=None,
                )
            recon = self.mock_reconcile()
            self._persist()
            return {"ok": True, "worker_paused": False, "exit_sync": synced, "reconcile": recon, "actual_exchange_writes": 0}

    def mock_reconcile(self) -> dict[str, Any]:
        """Reconcile worker accounting vs mock book positions (mock-only)."""
        st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
        acct = st.accounting
        if not acct:
            return {"ok": False, "reason": "no_accounting"}
        mismatches: list[str] = []
        if format(acct.long_qty, "f") != format(self.book.long_qty, "f"):
            mismatches.append("long_qty")
        if format(acct.short_qty, "f") != format(self.book.short_qty, "f"):
            mismatches.append("short_qty")
        stale_orders: list[str] = []
        for oid, row in self.book.orders.items():
            if row.get("status") in ("New", "Created", "Canceling"):
                stale_orders.append(oid)
        self._sync_book_positions_from_engine()
        return {
            "ok": not mismatches,
            "mismatches": mismatches,
            "stale_open_orders": stale_orders,
            "invariants": check_mock_book_invariants(book=self.book, setup_id=self.base_setup_id, symbol=self.symbol),
        }

    def ingest_golden_ws_fill(self, fast: dict[str, Any], full: dict[str, Any]) -> dict[str, Any]:
        with serialized_setup(self.symbol, self.live_setup_id):
            if self.worker_paused:
                return {"ok": False, "blocked": True, "reason": "worker_paused"}
            self.engine.ingest_ws_message(fast)
            results = self.engine.ingest_ws_message(full)
            self._sync_book_positions_from_engine()
            st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
            if st.accounting:
                sync_dynamic_exits_to_mock_book(
                    book=self.book,
                    symbol=self.symbol,
                    setup_id=self.base_setup_id,
                    accounting=st.accounting,
                    existing_legs=exit_legs_meta_from_book(self.book),
                )
            self._persist()
            return {"ok": True, "worker_results": results}

    def add_action_line(self, *, hedge_action: str, trigger_price: str, trigger_direction: str) -> dict[str, Any]:
        from .hlm_live_mock_line_lifecycle_v1 import add_action_line

        with serialized_setup(self.symbol, self.live_setup_id):
            out = add_action_line(
                self.preview,
                hedge_action=hedge_action,
                trigger_price=trigger_price,
                trigger_direction=trigger_direction,
                mock_long_qty=self.book.long_qty,
                mock_short_qty=self.book.short_qty,
                mock_close_25_confirmed=self.book.hedge_close_25_fill_confirmed,
            )
            self._persist()
            return out

    def delete_action_line(self, *, live_line_ref: str, order_id: str | None = None) -> dict[str, Any]:
        from .hlm_live_mock_line_lifecycle_v1 import delete_action_line

        with serialized_setup(self.symbol, self.live_setup_id):
            out = delete_action_line(
                self.preview,
                book=self.book,
                live_line_ref=live_line_ref,
                order_id=order_id,
                mock_long_qty=self.book.long_qty,
                mock_short_qty=self.book.short_qty,
                mock_close_25_confirmed=self.book.hedge_close_25_fill_confirmed,
            )
            self._persist()
            return out

    def run_emergency_hedge(self) -> dict[str, Any]:
        from .hlm_live_mock_emergency_v1 import execute_emergency_hedge_mock

        with serialized_setup(self.symbol, self.live_setup_id):
            out = execute_emergency_hedge_mock(
                book=self.book,
                symbol=self.symbol,
                setup_id=self.base_setup_id,
                long_qty=self.book.long_qty,
                short_qty=self.book.short_qty,
            )
            self._sync_positions_to_engine()
            self._persist()
            return out

    def run_emergency_lock(self) -> dict[str, Any]:
        from .hlm_live_mock_emergency_v1 import execute_emergency_lock_mock

        with serialized_setup(self.symbol, self.live_setup_id):
            out = execute_emergency_lock_mock(
                book=self.book,
                setup_id=self.base_setup_id,
                long_qty=self.book.long_qty,
                short_qty=self.book.short_qty,
            )
            if out.get("ok"):
                self.emergency_lock = True
            self._persist()
            return out

    def run_emergency_close(self) -> dict[str, Any]:
        from .hlm_live_mock_emergency_v1 import execute_emergency_close_mock

        with serialized_setup(self.symbol, self.live_setup_id):
            out = execute_emergency_close_mock(
                book=self.book,
                symbol=self.symbol,
                setup_id=self.base_setup_id,
                long_qty=self.book.long_qty,
                short_qty=self.book.short_qty,
            )
            self._sync_positions_to_engine()
            self._persist()
            return out

    def cancel_main_entry_order(self) -> dict[str, Any]:
        from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

        with serialized_setup(self.symbol, self.live_setup_id):
            mapped = self._order_map.get(LIVE_ENTRY_REF) or {}
            oid = mapped.get("order_id")
            cancel_out = None
            if oid and self.book.orders.get(str(oid), {}).get("status") not in ("Filled", "Cancelled"):
                cancel_out = self.book.cancel(str(oid))
            self._order_map.pop(LIVE_ENTRY_REF, None)
            self.entry_cancelled = True
            self.disabled_line_refs.add(LIVE_ENTRY_REF)
            self.preview.setdefault("disabled_line_refs", [])
            refs = [str(x) for x in self.preview.get("disabled_line_refs") or []]
            if LIVE_ENTRY_REF not in refs:
                refs.append(LIVE_ENTRY_REF)
            self.preview["disabled_line_refs"] = refs
            from .hlm_live_service_v1 import preview_root
            from .hlm_live_store_v1 import save_preview

            save_preview(self.preview, root=preview_root())
            self._persist()
            return {
                "ok": True,
                "cancel": cancel_out,
                "entry_cancelled": True,
                "actual_exchange_writes": 0,
            }

    def execute_main_entry_price_update(self, *, new_limit_price: str) -> dict[str, Any]:
        from .hlm_live_conditional_prepare_v1 import prepare_main_long_open
        from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
        from .hlm_live_service_v1 import preview_root
        from .hlm_live_store_v1 import save_preview

        with serialized_setup(self.symbol, self.live_setup_id):
            if self.entry_cancelled:
                return {"ok": False, "blocked": True, "reason": "entry_cancelled", "actual_exchange_writes": 0}
            strat = dict(self.preview.get("strategy") or {})
            if str(strat.get("entry_type") or "Market") != "Limit":
                return {"ok": False, "error": "entry_not_limit", "actual_exchange_writes": 0}
            px = Decimal(str(new_limit_price))
            mapped = self._order_map.get(LIVE_ENTRY_REF) or {}
            oid = mapped.get("order_id")
            cancel = None
            if oid:
                row = self.book.orders.get(str(oid)) or {}
                if row.get("status") not in ("Filled", "Cancelled"):
                    cancel = self.book.cancel(str(oid))
                elif row.get("status") == "PartiallyFilled":
                    return {"ok": False, "blocked": True, "reason": "entry_partially_filled", "actual_exchange_writes": 0}
                self._order_map.pop(LIVE_ENTRY_REF, None)
            strat["limit_price"] = format(px, "f")
            self.preview["strategy"] = strat
            self.preview["revision"] = int(self.preview.get("revision") or 0) + 1
            rebuild_order_preparation(self.preview, body=self._mock_rebuild_body())
            q0 = Decimal(str(strat.get("planned_long_qty") or "0"))
            prep = prepare_main_long_open(
                symbol=self.symbol,
                live_setup_id=self.live_setup_id,
                live_line_ref=LIVE_ENTRY_REF,
                revision=int(self.preview.get("revision") or 0),
                entry_type="Limit",
                qty=q0,
                limit_price=px,
            )
            if not prep.get("ok"):
                return {"ok": False, "error": prep.get("error"), "cancel": cancel, "actual_exchange_writes": 0}
            placed = self.book.place_prepared(prep, hedge_action="main_long_open")
            if placed.get("order_id"):
                self._order_map[LIVE_ENTRY_REF] = {
                    "order_id": str(placed["order_id"]),
                    "order_link_id": str(prep.get("order_link_id") or ""),
                }
            save_preview(self.preview, root=preview_root())
            self._persist()
            return {"ok": True, "cancel": cancel, "replace": placed, "actual_exchange_writes": 0}

    def _persist(self) -> None:
        doc = {
            "symbol": self.symbol,
            "live_setup_id": self.live_setup_id,
            "preview_revision": self.preview.get("revision"),
            "mock_exchange": self.book.to_dict(),
            "worker_setup_id": self.base_setup_id,
            "worker_paused": self.worker_paused,
            "manual_exit_overrides": dict(self.manual_exit_overrides),
            "emergency_lock": self.emergency_lock,
            "order_map": dict(self._order_map),
            "entry_cancelled": self.entry_cancelled,
            "disabled_line_refs": sorted(self.disabled_line_refs),
            "dynamic_exits_armed": self.dynamic_exits_armed,
            "deferred_disabled": self.deferred_disabled,
            "setup_completed": self.setup_completed,
            "fills_seen": self._fills_seen,
        }
        save_session(doc, root=self.root)

    def fill_long_hedge_partial_tp_trading_stop(
        self,
        *,
        price: str,
        qty: str | Decimal | None = None,
        leg: str = "long_partial_tp",
    ) -> dict[str, Any]:
        """Simulate native partial LONG hedge TP fill (SHORT-primary hedge_close_25)."""
        from .hlm_live_execution_store_v1 import new_exec_id, new_order_id

        with serialized_setup(self.symbol, self.live_setup_id):
            row = self.book.active_trading_stop(leg)
            if not row:
                return {"ok": False, "error": "no_active_trading_stop", "leg": leg, "actual_exchange_writes": 0}
            body = dict(row.get("body") or {})
            px = Decimal(str(price))
            q = Decimal(str(qty)) if qty is not None else Decimal(str(body.get("tpSize") or "0"))
            if q <= 0:
                return {"ok": False, "error": "qty_zero", "actual_exchange_writes": 0}
            if q > self.book.long_qty:
                return {"ok": False, "error": "over_close_long", "actual_exchange_writes": 0}
            self.book._reduce_long(q, px)
            self.book.hedge_close_25_fill_confirmed = True
            row["status"] = "Filled"
            link = str(row.get("order_link_id") or "")
            oid = str(row.get("leg_id") or new_order_id())
            eid = new_exec_id()
            q_s = format(q, "f")
            px_s = format(px, "f")
            fast = {
                "topic": "execution.fast.linear",
                "data": [
                    {
                        "symbol": self.symbol,
                        "execId": eid,
                        "orderId": oid,
                        "orderLinkId": link,
                        "side": "Sell",
                        "execQty": q_s,
                        "execPrice": px_s,
                        "execType": "Trade",
                        "execTime": "1700000002000",
                    }
                ],
            }
            full = {
                "topic": "execution.linear",
                "data": [
                    {
                        "symbol": self.symbol,
                        "execId": eid,
                        "orderId": oid,
                        "orderLinkId": link,
                        "side": "Sell",
                        "execQty": q_s,
                        "execPrice": px_s,
                        "execType": "Trade",
                        "execTime": "1700000002000",
                        "positionIdx": 1,
                    }
                ],
            }
            self.engine.ingest_ws_message(fast)
            results = self.engine.ingest_ws_message(full)
            self._sync_positions_to_engine()
            st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
            acct = st.accounting
            self._persist()
            return {
                "ok": True,
                "worker_results": results,
                "accounting": acct.to_dict() if acct else None,
                "book": self.book.snapshot(),
                "actual_exchange_writes": 0,
            }

    def fill_long_tp_trading_stop(self, *, price: str) -> dict[str, Any]:
        from .hlm_live_mock_initial_tp_v1 import reduce_long_to_zero, ws_long_tp_fill_payload

        with serialized_setup(self.symbol, self.live_setup_id):
            if self.book.long_qty <= 0:
                return {"ok": False, "error": "no_long_position", "actual_exchange_writes": 0}
            px = Decimal(str(price))
            qty = self.book.long_qty
            reduce_long_to_zero(self.book, qty=qty, price=px)
            fast, full = ws_long_tp_fill_payload(book=self.book, setup_id=self.base_setup_id, qty=qty, price=px)
            self.engine.ingest_ws_message(fast)
            results = self.engine.ingest_ws_message(full)
            return self._after_long_tp_fill(results)

    def _after_long_tp_fill(self, worker_results: list) -> dict[str, Any]:
        st = self.engine.ensure_setup(self.symbol, self.base_setup_id)
        acct = st.accounting
        from .hlm_live_mock_initial_tp_v1 import exit_levels_for_mock_session

        if acct and acct.long_qty <= 0:
            from .hlm_exit_remainder_apply_v1 import reconcile_initial_long_tp_setup_completion

            comp = reconcile_initial_long_tp_setup_completion(
                symbol=self.symbol,
                setup_id=self.base_setup_id,
                accounting=acct,
                book=self.book,
                reference_price=Decimal(str(self.book.long_avg or "0.07")),
            )
            self.deferred_disabled = bool(comp.get("deferred_disabled"))
            self.setup_completed = bool(comp.get("setup_completed"))
        self._sync_positions_to_engine()
        be = compute_combined_be(acct, None, calculated_at="mock") if acct else None
        dynamic_exit = None
        if acct and be and be.price is not None:
            dynamic_exit = sync_dynamic_exits_to_mock_book(
                book=self.book,
                symbol=self.symbol,
                setup_id=self.base_setup_id,
                accounting=acct,
                existing_legs=exit_legs_meta_from_book(self.book),
                exit_levels=exit_levels_for_mock_session(self),
            )
        self._persist()
        return {
            "ok": True,
            "worker_results": worker_results,
            "accounting": acct.to_dict() if acct else None,
            "setup_completed": self.setup_completed,
            "dynamic_exit_sync": dynamic_exit,
            "actual_exchange_writes": 0,
        }

    @classmethod
    def load(cls, *, symbol: str, live_setup_id: str, preview: dict[str, Any], root: Path | None = None) -> "LiveMockSession":
        sess = cls(symbol=symbol, live_setup_id=live_setup_id, preview=preview, root=root)
        raw = load_session(symbol, live_setup_id, root=root)
        if raw and raw.get("mock_exchange"):
            sess.book = MockExchangeBook.from_dict(raw["mock_exchange"])
        if raw:
            sess.worker_paused = bool(raw.get("worker_paused"))
            sess.manual_exit_overrides = dict(raw.get("manual_exit_overrides") or {})
            sess.emergency_lock = bool(raw.get("emergency_lock"))
            sess._order_map = dict(raw.get("order_map") or {})
            sess.entry_cancelled = bool(raw.get("entry_cancelled"))
            sess.disabled_line_refs = {str(x) for x in (raw.get("disabled_line_refs") or [])}
            sess.dynamic_exits_armed = bool(raw.get("dynamic_exits_armed"))
            sess.deferred_disabled = bool(raw.get("deferred_disabled"))
            sess.setup_completed = bool(raw.get("setup_completed"))
            sess._fills_seen = int(raw.get("fills_seen") or 0)
        return sess


def mock_session_active(symbol: str, live_setup_id: str) -> bool:
    raw = load_session(symbol, live_setup_id, root=resolve_mock_exec_dir())
    return bool(raw and raw.get("mock_exchange"))


def open_mock_session(symbol: str, live_setup_id: str) -> LiveMockSession:
    preview = load_preview(symbol, live_setup_id)
    if not preview:
        raise HlmHedgeValidationError("no live preview")
    return LiveMockSession.load(symbol=symbol, live_setup_id=live_setup_id, preview=preview)