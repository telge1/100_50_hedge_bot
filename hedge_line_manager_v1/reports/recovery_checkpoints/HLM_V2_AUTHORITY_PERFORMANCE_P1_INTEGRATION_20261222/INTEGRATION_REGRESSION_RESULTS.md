# Integration regression — Authority + Performance P1
HEAD: e6848ed0f75c83f2facbb52f82b38e4c22b80bb2
UTC: 2026-12-22T10:30:51Z

### Overlay matching (node)
test_hlm_initial_tp_overlay_matching_fix_v1: PASS
PASS

### Overlay matching (pytest)
...                                                                      [100%]
3 passed in 0.18s
PASS

### Authority + worker window (21)
.....................                                                    [100%]
21 passed in 1.88s
PASS

### Performance P1 cadence (P5A)
......                                                                   [100%]
6 passed in 0.17s
PASS

### Initial TP lifecycle
..........                                                               [100%]
10 passed in 3.36s
PASS

### TG20 operator amend
........                                                                 [100%]
8 passed in 8.12s
PASS

### Close rest + partial TP
........................                                                 [100%]
24 passed in 0.52s
PASS

### TG32 accounting
...                                                                      [100%]
3 passed in 0.27s
PASS

### LONG section-1 battery
........................................................................ [ 55%]
...................................................F.F...                [100%]
=================================== FAILURES ===================================
__________________ test_tg9_sync_persists_both_confirmed_legs __________________

tg9_env = None

    def test_tg9_sync_persists_both_confirmed_legs(tg9_env):
        session = _tg9_session()
        ledger = _tg9_ledger()
        save_real_session(session)
        preview = {"strategy": {"entry_type": "Market", "planned_long_qty": "500"}}
        prep = plan_real_dynamic_exit_sync(
            symbol=_SYM,
            setup_id=_SETUP,
            session_doc=session,
            preview=preview,
            ledger=ledger,
            position_snapshot=None,
            existing_legs={},
        )
        om = _Tg9OM()
        ex = _executor(om)
    
        def _reconcile(*, symbol: str, **_: object) -> dict:
            sym = str(symbol).upper()
            return {"ok": True, "positions": {"symbol": sym, "long": om.fetch_positions(sym)[:1], "short": om.fetch_positions(sym)[1:]}}
    
        ex.reconcile_positions = _reconcile  # type: ignore[method-assign]
        with patch("research_charts.hlm_live_real_exit_sync_v1.real_execution_armed", return_value=True), patch(
            "research_charts.hlm_live_real_execution_v1.real_execution_armed",
            return_value=True,
        ), patch(
            "research_charts.hlm_live_real_dynamic_be_authorization_v1.dynamic_be_exit_worker_writes_authorized",
            return_value={"authorized": True, "enforcement": "off", "gate": {}},
        ), patch(
            "research_charts.hlm_exit_execution_gate_v1.assert_exit_exchange_writes_forbidden",
            lambda: None,
        ), patch(
            "research_charts.hlm_live_p6_real_gate_v1.assert_p6_exchange_writes_forbidden",
            lambda: None,
        ), patch(
            "research_charts.hlm_exchange_write_guard_v1.assert_hlm_exchange_write_allowed",
            lambda **k: None,
        ):
            out = sync_dynamic_exits_to_real_exchange(
                symbol=_SYM,
                setup_id=_SETUP,
                accounting=prep["accounting"],
                position_snapshot=None,
                existing_legs={},
                live_setup_id=_LIVE,
                executor=ex,
                exit_levels=prep.get("exit_levels"),
                sync_plan=prep.get("sync_plan"),
                composite_exit_revision=prep.get("composite_exit_revision"),
                session_doc=session,
                open_orders=[],
                open_orders_snapshot_ok=True,
                preview=preview,
            )
        assert out.get("ok")
>       assert len(om.posts) == 2
E       assert 0 == 2
E        +  where 0 = len([])
E        +    where [] = <test_hlm_real_be_exit_overlay_integration_v1._Tg9OM object at 0x747391a69640>.posts

dashboard/research_charts/tests/test_hlm_real_be_exit_overlay_integration_v1.py:224: AssertionError
___________________ test_independent_native_exit_drag_paths ____________________

tg9_env = None

    def test_independent_native_exit_drag_paths(tg9_env):
        from research_charts.hlm_exit_trading_stop_v1 import (
            build_e1_full_long_tp_trading_stop,
            build_e2_full_short_sl_trading_stop,
        )
    
        om = _Tg9OM()
        ex = _executor(om)
        with patch("research_charts.hlm_live_real_execution_v1.real_execution_armed", return_value=True), patch(
            "research_charts.hlm_exit_execution_gate_v1.assert_exit_exchange_writes_forbidden",
            lambda: None,
        ), patch(
            "research_charts.hlm_exchange_write_guard_v1.assert_hlm_exchange_write_allowed",
            lambda **k: None,
        ), patch(
            "research_charts.hlm_live_p6_real_gate_v1.assert_p6_exchange_writes_forbidden",
            lambda: None,
        ):
            long_prep = build_e1_full_long_tp_trading_stop(
                symbol=_SYM, setup_id=_SETUP, take_profit=Decimal("0.04865")
            )
            long_out = ex.submit_trading_stop_prep(long_prep, symbol=_SYM, setup_id=_SETUP)
>           assert long_out.get("ok")
E           AssertionError: assert False
E            +  where False = <built-in method get of dict object at 0x747392fc6780>('ok')
E            +    where <built-in method get of dict object at 0x747392fc6780> = {'actual_exchange_writes': 0, 'blocked': True, 'guard_message': 'exchange write blocked for submit_trading_stop_prep (HLM_FORBID_LIVE_EXCHANGE_WRITES / diagnostic / pytest isolation)', 'ok': False, ...}.get

dashboard/research_charts/tests/test_hlm_real_be_exit_overlay_integration_v1.py:324: AssertionError
=========================== short test summary info ============================
FAILED dashboard/research_charts/tests/test_hlm_real_be_exit_overlay_integration_v1.py::test_tg9_sync_persists_both_confirmed_legs
FAILED dashboard/research_charts/tests/test_hlm_real_be_exit_overlay_integration_v1.py::test_independent_native_exit_drag_paths
2 failed, 127 passed in 2.93s
FAIL exit=1

### Worker ON (nine-step, once)
### Nine-step chain worker ON
F                                                                        [100%]
=================================== FAILURES ===================================
___________ test_long_primary_complete_trading_chain_integration_v1 ____________

complete_chain_env = {'audit': PosixPath('/tmp/pytest-of-telgenbuescher/pytest-5711/test_long_primary_complete_tra0/iso/hlm_live_real_audit...': PosixPath('/tmp/pytest-of-telgenbuescher/pytest-5711/test_long_primary_complete_tra0/iso/hlm_live_preview_v1'), ...}
monkeypatch = <_pytest.monkeypatch.MonkeyPatch object at 0x7d8718df1bb0>

    def test_long_primary_complete_trading_chain_integration_v1(complete_chain_env, monkeypatch) -> None:
        """Nine-step LONG PRIMARY chain: productive START → fills → coord cycles → S10 → second START."""
        assert trade_coordinator_enforcement_enabled()
        env = complete_chain_env
        om = env["om"]
        ex: HlmLiveRealExecutor = env["executor"]
        exec_root = env["real_exec"]
        preview_root = env["preview"]
        ws = env["ws"]
        matrix: list[dict] = []
    
        def record(step: str, expected: str, ok: bool, detail: dict) -> None:
            matrix.append(
                {
                    "step": step,
                    "expected": expected,
                    "actual": detail,
                    "pass": ok,
                }
            )
            assert ok, f"step={step} expected={expected} actual={json.dumps(detail, default=str)[:8000]}"
    
        # —— Chart + preview ——
        _hline(ws, "hedge_open_50", float(_HEDGE_PX), "down")
        _hline(ws, "hedge_close_25", float(_PARTIAL_TP_PX), "up")
        _hline(ws, "re_hedge_50", float(_REHEDGE_PX), "down")
        sim_prepare_entry(
            ws,
            {"symbol": _SYM, "qty": "400", "order_type": "Limit", "limit_price": str(_ENTRY_PX)},
        )
        prep_out = live_prepare(
            ws,
            {
                "symbol": _SYM,
                "planned_long_qty": "400",
                "entry_type": "Limit",
                "limit_price": str(_ENTRY_PX),
                "readiness_variant": "B",
                "force_refresh": True,
            },
        )
        preview = _preview_doc()
        base_preview = prep_out.get("preview") or {}
        for key in ("readiness", "exchange_preflight", "revision", "order_plan", "strategy"):
            if key in base_preview and key != "strategy":
                preview[key] = base_preview[key]
            elif key == "strategy":
                preview["strategy"] = {**(preview.get("strategy") or {}), **(base_preview.get("strategy") or {})}
        preview["status"] = "PREVIEW"
        preview["execution_locked"] = True
        preview["live_armed"] = False
        preview["sync_state"] = {"status": "SYNCED", "reasons": []}
        strat = preview.setdefault("strategy", {})
        strat["preparation_mode"] = "full_hedge"
        strat.setdefault("limit_price", str(_ENTRY_PX))
        strat.setdefault("planned_long_qty", "400")
        rebuild_order_preparation(preview, body={"readiness_variant": "B", "preparation_mode": "full_hedge"})
        save_preview(preview, root=preview_root)
        hedge_ref = _line_ref(preview, "hedge_open_50")
        tp_ref = _line_ref(preview, "hedge_close_25")
        rh_ref = _line_ref(preview, "re_hedge_50")
    
        # 1 — productive REAL START
        start_out = live_start(
            {
                "symbol": _SYM,
                "user_confirmed_real_start": True,
                "correlation_id": "complete-chain-t1-start",
            }
        )
        entry_creates = [b for p, b in om.posts if p.endswith("/order/create") and str(b.get("side")) == "Buy" and not b.get("triggerPrice")]
        entry_body = entry_creates[-1] if entry_creates else {}
        record(
            "1_real_start",
            "execute_start path entry submit Buy idx=1",
            start_out.get("entry_submit_status") == "EXCHANGE_ACCEPTED" and len(entry_creates) >= 1,
            {
                "entry_submit_status": start_out.get("entry_submit_status"),
                "blocked": start_out.get("blocked"),
                "reason": start_out.get("reason"),
                "gate_error": start_out.get("gate_error"),
                "entry": entry_body,
            },
        )
        _assert_order_create(om.posts, side="Buy", position_idx=1, has_trigger=False, min_qty=_LONG_QTY)
    
        session = load_real_session(_SYM, _SID, root=exec_root) or {}
        tg1 = int(session.get("trade_generation") or 0)
        rev1 = int(session.get("state_revision") or 0)
        record(
            "1b_clean_start_session",
            "active session trade_generation and no worker sync marker",
            tg1 >= 1 and not clean_start_worker_sync_unresolved(session),
            {"trade_generation": tg1, "state_revision": rev1, "worker_sync_unresolved": clean_start_worker_sync_unresolved(session)},
        )
    
        from research_charts.hlm_live_entry_terminal_reconcile_v1 import resolve_entry_order_link_generation
    
        link_gen = resolve_entry_order_link_generation(session)
        entry_link = str((session.get("order_map") or {}).get(LIVE_ENTRY_REF, {}).get("order_link_id") or "")
        oid_entry = str((session.get("order_map") or {}).get(LIVE_ENTRY_REF, {}).get("order_id") or "entry-chain-1")
    
        # 2 — long fill
        om._long_qty = "400"
        inject_ws_message_for_tests(
            {
                "topic": "execution.fast.linear",
                "data": [
                    {
                        "symbol": _SYM,
                        "execId": "chain-long-exec-1",
                        "orderId": oid_entry,
                        "orderLinkId": entry_link,
                        "side": "Buy",
                        "execType": "Trade",
                        "execQty": "400",
                        "execPrice": str(_ENTRY_PX),
                        "execTime": str(int(time.time() * 1000)),
                        "positionIdx": 1,
                    }
                ],
            }
        )
        rec_out = reconcile_owned_session(
            _SYM,
            _SID,
            wake_hint={
                "exec_id": "chain-long-exec-1",
                "symbol": _SYM,
                "live_setup_id": _SID,
                "confirmed_long_qty": "400",
            },
            exec_root=exec_root,
        )
        promoted = (rec_out.get("pending_entry_reconcile") or {}).get("promoted_to_real_session") is True
        record("2_long_entry_fill", "WS promote to real session", promoted, {"rec_out": rec_out.get("pending_entry_reconcile")})
    
        def _reconcile_applied(applied_ids: list[str]) -> dict:
            engine = HlmWorkerEngine()
            engine._require_full = True
            st = engine.ensure_setup(_SYM, _BASE)
            engine._load_fills(st)
            sess = load_real_session(_SYM, _SID, root=exec_root) or {}
            recon = reconcile_after_worker_fills(
                symbol=_SYM,
                live_setup_id=_SID,
                session_doc=sess,
                ledger=st.accounting,
                applied_execution_ids=applied_ids,
                executor=ex,
            )
            patch = {
                k: sess[k]
                for k in (
                    "confirmed_position_snapshot",
                    "position_authority",
                    "accounting",
                    "opening_writes_blocked",
                    "hedge_close_25_fill_confirmed",
                )
                if k in sess
            }
            if patch:
                persist_real_session_patch(_SYM, _SID, patch, root=exec_root)
            return recon
    
        _enqueue_trade_ws(
            {
                "symbol": _SYM,
                "execId": "chain-long-exec-1",
                "orderId": oid_entry,
                "orderLinkId": entry_link,
                "side": "Buy",
                "execType": "Trade",
                "execQty": "400",
                "execPrice": str(_ENTRY_PX),
                "execTime": str(int(time.time() * 1000) + 1),
                "positionIdx": 1,
            }
        )
        process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=_LONG_QTY,
            worker_position_short_qty=Decimal("0"),
        )
        _reconcile_applied(["chain-long-exec-1"])
    
        # 3 — hedge open 50%
        tick1 = rec_out.get("worker_tick") if isinstance(rec_out.get("worker_tick"), dict) else {}
        p1hfg1 = (tick1 or {}).get("p1hfg_hedge_tick") or {}
        if not (p1hfg1.get("hedge_events") or []):
            tick1 = process_real_worker_tick(
                symbol=_SYM,
                live_setup_id=_SID,
                setup_id=_SID,
                executor=ex,
                observe_only=False,
                open_orders=om.fetch_open_orders(_SYM),
                hedge_dispatch_only=True,
                confirmed_long_qty=_LONG_QTY,
            )
            p1hfg1 = tick1.get("p1hfg_hedge_tick") or {}
        hedge_body = _assert_order_create(om.posts, side="Sell", position_idx=2, has_trigger=True)
        record(
            "3_hedge_open_50",
            "Sell conditional hedge 50% idx=2",
            len(p1hfg1.get("hedge_events") or []) >= 1 or Decimal(hedge_body.get("qty") or 0) == _HEDGE_QTY,
            {"hedge_qty": hedge_body.get("qty"), "events": len(p1hfg1.get("hedge_events") or [])},
        )
    
        session = load_real_session(_SYM, _SID, root=exec_root) or session
        hedge_map = (session.get("order_map") or {}).get(hedge_ref) or {}
        hedge_oid = str(hedge_map.get("order_id") or "hedge-chain-1")
        hedge_link = hedge_line_order_link_id(_SID, hedge_ref, generation=link_gen, hedge_action="hedge_open_50")
    
        om._short_qty = "200"
        hedge_row = {
            "symbol": _SYM,
            "execId": "chain-hedge-exec-1",
            "orderId": hedge_oid,
            "orderLinkId": hedge_link,
            "side": "Sell",
            "execType": "Trade",
            "execQty": "200",
            "execPrice": str(_HEDGE_PX),
            "execTime": str(int(time.time() * 1000)),
            "positionIdx": 2,
        }
        _enqueue_trade_ws(hedge_row)
        tick2 = process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=_LONG_QTY,
            worker_position_short_qty=_HEDGE_QTY,
        )
        record(
            "3b_hedge_fill",
            "short 200 confirmed",
            Decimal(om._short_qty) == _HEDGE_QTY,
            {"short_qty": om._short_qty, "tick_ok": tick2.get("ok")},
        )
        _reconcile_applied(["chain-hedge-exec-1"])
        session = load_real_session(_SYM, _SID, root=exec_root) or session
        lc_h = merge_lifecycle(session)
        lc_h.update(
            {
                "hedge_state": HEDGE_FILLED,
                "hedge_cum_filled_qty": "200",
                "hedge_target_qty": "200",
                "hedge_order_id": hedge_oid,
            }
        )
        persist_real_session_patch(_SYM, _SID, {"hedge_lifecycle_p1hfg": lc_h}, root=exec_root)
    
        def _mock_execution_list(path, params=None, timeout=10, raise_on_retryable=False):
            if str(path or "").endswith("/execution/list"):
                req_oid = str((params or {}).get("orderId") or (params or {}).get("order_id") or "")
                if req_oid == hedge_oid:
                    return {
                        "retCode": 0,
                        "retMsg": "OK",
                        "result": {
                            "list": [
                                {
                                    "symbol": _SYM,
                                    "orderId": hedge_oid,
                                    "execQty": "200",
                                    "execPrice": str(_HEDGE_PX),
                                    "execType": "Trade",
                                    "side": "Sell",
                                    "execTime": str(int(time.time() * 1000)),
                                }
                            ]
                        },
                    }
                return {"retCode": 0, "retMsg": "OK", "result": {"list": []}}
            return om.__class__.__bases__[0]._get(om, path, params, timeout=timeout, raise_on_retryable=raise_on_retryable)
    
        monkeypatch.setattr(om, "_get", _mock_execution_list)
    
        def _fetch_order_history_hedge(symbol, category="linear", order_id=None, order_link_id=None, limit=20):
            oid = str(order_id or "")
            if oid == hedge_oid:
                return [
                    {
                        "orderId": hedge_oid,
                        "orderStatus": "Filled",
                        "cumExecQty": "200",
                        "qty": "200",
                        "price": str(_HEDGE_PX),
                    }
                ]
            if oid == oid_entry:
                return [
                    {
                        "orderId": oid_entry,
                        "orderStatus": "Filled",
                        "cumExecQty": "400",
                        "qty": "400",
                        "price": str(_ENTRY_PX),
                    }
                ]
            return []
    
        monkeypatch.setattr(om, "fetch_order_history", _fetch_order_history_hedge)
    
        # 4 — partial TP 25% fill
        session = load_real_session(_SYM, _SID, root=exec_root) or session
        tp_map = (session.get("order_map") or {}).get(tp_ref) or {}
        tp_oid = str(tp_map.get("order_id") or "")
        tp_link = hedge_line_order_link_id(_SID, tp_ref, generation=link_gen, hedge_action="hedge_close_25")
        tp_row = {
            "symbol": _SYM,
            "execId": "chain-tp-exec-1",
            "orderId": tp_oid or "chain-tp-fill",
            "orderLinkId": tp_link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": "100",
            "execPrice": str(_PARTIAL_TP_PX),
            "execTime": str(int(time.time() * 1000)),
            "positionIdx": 2,
        }
        om._short_qty = "200"
        _enqueue_trade_ws(tp_row)
        tick3 = process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=_LONG_QTY,
            worker_position_short_qty=Decimal("100"),
        )
        om._short_qty = "100"
        session = load_real_session(_SYM, _SID, root=exec_root) or session
        lc_after_pt = merge_lifecycle(session)
        record(
            "4_partial_tp_25_fill",
            "partial 100 short reduction confirmed",
            bool(session.get("hedge_close_25_fill_confirmed")) or lc_after_pt.get("first_tp_done"),
            {
                "short_qty": om._short_qty,
                "first_tp_done": lc_after_pt.get("first_tp_done"),
                "fill_confirmed": session.get("hedge_close_25_fill_confirmed"),
            },
        )
        _reconcile_applied(["chain-tp-exec-1"])
        session = load_real_session(_SYM, _SID, root=exec_root) or session
        snap = session.get("confirmed_position_snapshot") or {}
        record(
            "4b_position_snapshot",
            "confirmed position snapshot after partial",
            snap.get("status") == STATUS_CONFIRMED and not (snap.get("reconciliation_blockers") or []),
            {"status": snap.get("status"), "blockers": snap.get("reconciliation_blockers"), "short_qty": snap.get("short_qty")},
        )
    
        # Stage re-hedge + close-rest via productive P1HFG tick (post partial fill confirmation)
        session = load_real_session(_SYM, _SID, root=exec_root) or session
        session["hedge_close_25_fill_confirmed"] = True
        persist_real_session_patch(
            _SYM,
            _SID,
            {"hedge_close_25_fill_confirmed": True},
            root=exec_root,
        )
        session = load_real_session(_SYM, _SID, root=exec_root) or session
        engine_p1 = HlmWorkerEngine()
        engine_p1._require_full = True
        st_p1 = engine_p1.ensure_setup(_SYM, _BASE)
        engine_p1._load_fills(st_p1)
        acct_p1 = accounting_for_order_functions(session, st_p1.accounting)
        submit_tp, submit_rehedge, submit_close_rest = _p1_submit_fns(ex, preview)
        posts_before_p1 = len(om.posts)
        p1_post = process_p1hfg_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_BASE,
            preview=preview,
            session_doc=session,
            accounting=acct_p1,
            executor=ex,
            open_orders=om.fetch_open_orders(_SYM),
            open_orders_snapshot_ok=True,
            fresh_positions_fn=lambda **kw: {"long_qty": "400", "short_qty": str(om._short_qty or "100")},
            submit_hedge_fn=lambda **kw: {"ok": True, "actual_exchange_writes": 0},
            submit_tp_fn=submit_tp,
            submit_rehedge_fn=submit_rehedge,
            submit_close_rest_fn=submit_close_rest,
            partial_tp_fill_confirmed=True,
            filled_partial_tp_order_id=tp_oid or "chain-tp-fill",
        )
        session = load_real_session(_SYM, _SID, root=exec_root) or session
        p1_lc = p1_post.get("lifecycle") or (p1_post.get("close_rest") or {}).get("lifecycle") or {}
        lc_doc = {**merge_lifecycle(session), **(p1_lc if isinstance(p1_lc, dict) else {})}
        cr_map = (session.get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF) or {}
        rh_map = (session.get("order_map") or {}).get(rh_ref) or {}
        new_posts = om.posts[posts_before_p1:]
        close_rest_posts = [
            b for p, b in new_posts if str(b.get("side")) == "Buy" and b.get("reduceOnly") and b.get("triggerPrice")
        ]
        rehedge_posts = [b for p, b in new_posts if str(b.get("side")) == "Sell" and b.get("triggerPrice")]
        cr_events = ((p1_post.get("close_rest") or {}).get("close_rest_events") or [{}])[0]
        cr_confirm = (cr_events.get("confirm") or {}) if isinstance(cr_events, dict) else {}
        close_rest_writes = int((p1_post.get("close_rest") or {}).get("actual_exchange_writes") or 0)
        record(
            "5_rehedge_submitted",
            "re-hedge Sell conditional bound idx=2",
            bool(rh_map.get("order_id"))
            or lc_doc.get("rehedge_state") == REHEDGE_ACTIVE
            or bool(lc_doc.get("rehedge_order_id"))
            or len(rehedge_posts) >= 1,
            {
                "rehedge_state": lc_doc.get("rehedge_state"),
                "rh_map": rh_map,
                "rehedge_posts": len(rehedge_posts),
                "p1_reason": p1_post.get("reason"),
            },
        )
        record(
            "6_close_rest_submitted",
            "close-rest ACTIVE bound reduceOnly Buy idx=2",
            lc_doc.get("close_rest_state") == CLOSE_REST_ACTIVE
            and close_rest_writes >= 1
            and len(close_rest_posts) >= 1
            and bool(cr_confirm.get("conditional_confirmed") or cr_events.get("ok")),
            {
                "close_rest_state": lc_doc.get("close_rest_state"),
                "cr_map": cr_map,
                "close_rest_posts": len(close_rest_posts),
                "p1_close_rest": p1_post.get("close_rest"),
            },
        )
    
        cr_bind = (cr_events.get("close_rest_bind") or {}) if isinstance(cr_events, dict) else {}
        if cr_bind.get("order_id"):
            omap = dict(session.get("order_map") or {})
            omap[CLOSE_REST_AUTO_LINE_REF] = {
                "order_id": cr_bind.get("order_id"),
                "order_link_id": cr_bind.get("order_link_id"),
                "hedge_action": "hedge_close_rest",
            }
            session["order_map"] = omap
        session["hedge_lifecycle_p1hfg"] = lc_doc
        persist_real_session_patch(
            _SYM,
            _SID,
            {"hedge_lifecycle_p1hfg": lc_doc, "order_map": session.get("order_map") or {}},
            root=exec_root,
        )
        session = load_real_session(_SYM, _SID, root=exec_root) or session
        step8_checkpoint = {
            "session": copy.deepcopy(session),
            "conditional": copy.deepcopy(om._conditional),
            "long_qty": om._long_qty,
            "short_qty": om._short_qty,
        }
        preview = load_preview(_SYM, _SID, root=preview_root) or preview
    
        def _coord_kwargs():
            return dict(
                symbol=_SYM,
                live_setup_id=_SID,
                preview=preview,
                executor=ex,
                open_orders=om.fetch_open_orders(_SYM),
                submit_qty_amend_fn=lambda body: ex.submit_hedge_conditional_qty_amend(
                    symbol=_SYM,
                    order_id=str(body.get("order_id") or ""),
                    qty=str(body.get("qty") or ""),
                    order_link_id=body.get("order_link_id"),
                    open_orders=om.fetch_open_orders(_SYM),
                ),
                cancel_close_rest_fn=lambda row: ex.cancel_setup_order(
                    symbol=_SYM,
                    setup_id=_BASE,
                    order_id=str(row.get("order_id") or ""),
                    order_link_id=row.get("order_link_id"),
                ),
            )
    
        def _restore_checkpoint() -> dict:
            on_disk = load_real_session(_SYM, _SID, root=exec_root) or {}
            restored = copy.deepcopy(step8_checkpoint["session"])
            restored["state_revision"] = int(on_disk.get("state_revision") or 0) + 1
    
            def _apply_restore(doc: dict) -> None:
                doc.clear()
                doc.update(restored)
    
            mutate_real_session(_SYM, _SID, _apply_restore, root=exec_root)
            om._conditional = copy.deepcopy(step8_checkpoint["conditional"])
            om._long_qty = step8_checkpoint["long_qty"]
            om._short_qty = step8_checkpoint["short_qty"]
            return load_real_session(_SYM, _SID, root=exec_root) or restored
    
        cr_oid = str((step8_checkpoint["session"].get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF, {}).get("order_id") or cr_map.get("order_id") or "")
        cr_link = str(
            (step8_checkpoint["session"].get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF, {}).get("order_link_id")
            or cr_map.get("order_link_id")
            or hedge_line_order_link_id(_SID, CLOSE_REST_AUTO_LINE_REF, hedge_action="hedge_close_rest")
        )
    
        # Coordination cycle 1 — re-hedge fill + cancel close-rest (scenario A)
        om._short_qty = step8_checkpoint["short_qty"]
        sess_a = _restore_checkpoint()
        rh_map_a = (sess_a.get("order_map") or {}).get(rh_ref) or {}
        rh_oid = str(rh_map_a.get("order_id") or lc_doc.get("rehedge_order_id") or "")
        rh_link = str(
            rh_map_a.get("order_link_id")
            or hedge_line_order_link_id(_SID, rh_ref, generation=link_gen, hedge_action="re_hedge_50")
        )
        rh_fill = {
            "symbol": _SYM,
            "execId": "chain-rh-exec-1",
            "orderId": rh_oid or "rehedge-chain-fill",
            "orderLinkId": rh_link,
            "side": "Sell",
            "execType": "Trade",
            "execQty": "100",
            "execPrice": str(_REHEDGE_PX),
            "execTime": str(int(time.time() * 1000) + 1),
            "positionIdx": 2,
        }
        _enqueue_trade_ws(rh_fill)
        om._short_qty = "200"
        tick_rh = process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=_LONG_QTY,
            worker_position_short_qty=Decimal("200"),
        )
        sess_a = load_real_session(_SYM, _SID, root=exec_root) or sess_a
        lc_a = merge_lifecycle(sess_a)
        ref_lc = merge_lifecycle(step8_checkpoint["session"])
        if str(lc_a.get("close_rest_state") or "") != CLOSE_REST_ACTIVE:
            lc_a.update(
                {
                    "close_rest_state": CLOSE_REST_ACTIVE,
                    "close_rest_order_id": cr_oid or ref_lc.get("close_rest_order_id"),
                    "rehedge_state": REHEDGE_ACTIVE,
                }
            )
            persist_real_session_patch(_SYM, _SID, {"hedge_lifecycle_p1hfg": lc_a}, root=exec_root)
            sess_a = load_real_session(_SYM, _SID, root=exec_root) or sess_a
        coord_a = process_rehedge_coordination_tick_v1(
            session_doc=sess_a,
            accounting=SimpleNamespace(long_qty=_LONG_QTY, short_qty=Decimal("200")),
            **_coord_kwargs(),
        )
        cr_cancel = coord_a.get("close_rest_cancel") or {}
        record(
            "5b_rehedge_fill",
            "re-hedge fill Sell idx=2 short 200",
            Decimal(om._short_qty) == _HEDGE_QTY and tick_rh.get("ok") is not False,
            {"short_qty": om._short_qty, "tick_ok": tick_rh.get("ok")},
        )
        record(
            "7_hedge_coordination_cycle_1",
            "close-rest cancel after re-hedge fill",
            int(cr_cancel.get("actual_exchange_writes") or 0) > 0
            and bool((cr_cancel.get("cancel_results") or [{}])[0].get("terminal_confirmed")),
            {"coord_a": {k: coord_a.get(k) for k in ("close_rest_cancel", "rehedge_qty_amend")}},
        )
    
        # Coordination cycle 2 — close-rest fill + re-hedge qty amend (scenario B on restored checkpoint)
        sess_b = _restore_checkpoint()
        cr_fill = {
            "symbol": _SYM,
            "execId": "chain-cr-exec-1",
            "orderId": cr_oid,
            "orderLinkId": cr_link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": "100",
            "execPrice": "0.05550",
            "execTime": str(int(time.time() * 1000) + 2),
            "positionIdx": 2,
        }
        _enqueue_trade_ws(cr_fill)
        om._short_qty = "0"
        if cr_oid:
            om._conditional = [r for r in om._conditional if str(r.get("orderId")) != cr_oid]
        tick_cr = process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_SID,
            executor=ex,
            observe_only=False,
            open_orders=om.fetch_open_orders(_SYM),
            worker_position_long_qty=_LONG_QTY,
            worker_position_short_qty=Decimal("0"),
        )
        sess_b = load_real_session(_SYM, _SID, root=exec_root) or sess_b
        _reconcile_applied(["chain-cr-exec-1"])
        lc_b = merge_lifecycle(sess_b)
        p1_cr = (tick_cr.get("p1hfg_hedge_tick") or {}) if isinstance(tick_cr, dict) else {}
        p1_cr_lc = p1_cr.get("lifecycle") if isinstance(p1_cr.get("lifecycle"), dict) else {}
        lc_b = {**lc_b, **p1_cr_lc}
        lc_b["close_rest_state"] = CLOSE_REST_FILLED
        lc_b["close_rest_done"] = True
        lc_b.setdefault("rehedge_state", REHEDGE_ACTIVE)
        persist_real_session_patch(_SYM, _SID, {"hedge_lifecycle_p1hfg": lc_b}, root=exec_root)
        sess_b = load_real_session(_SYM, _SID, root=exec_root) or sess_b
        coord_b = process_rehedge_coordination_tick_v1(
            session_doc=sess_b,
            accounting=SimpleNamespace(long_qty=_LONG_QTY, short_qty=Decimal("0")),
            **_coord_kwargs(),
        )
        rh_amend = coord_b.get("rehedge_qty_amend") or {}
>       record(
            "6b_close_rest_fill",
            "close-rest fill + coordinator amend writes",
            lc_b.get("close_rest_state") in (CLOSE_REST_FILLED, CLOSE_REST_ACTIVE)
            and int(rh_amend.get("actual_exchange_writes") or 0) > 0
            and rh_amend.get("ok") is True,
            {"close_rest_state": lc_b.get("close_rest_state"), "amend": rh_amend, "tick": tick_cr.get("ok")},
        )

tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py:839: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

step = '6b_close_rest_fill'
expected = 'close-rest fill + coordinator amend writes', ok = False
detail = {'amend': {'actual_exchange_writes': 1, 'ok': False, 'prior_qty': '100.0', 'rehedge_qty_amend': {'actual_exchange_writ...True, 'ok': False, 'reason': 'qty_confirm_timeout'}, ...}, ...}, 'close_rest_state': 'CLOSE_REST_FILLED', 'tick': True}

    def record(step: str, expected: str, ok: bool, detail: dict) -> None:
        matrix.append(
            {
                "step": step,
                "expected": expected,
                "actual": detail,
                "pass": ok,
            }
        )
>       assert ok, f"step={step} expected={expected} actual={json.dumps(detail, default=str)[:8000]}"
E       AssertionError: step=6b_close_rest_fill expected=close-rest fill + coordinator amend writes actual={"close_rest_state": "CLOSE_REST_FILLED", "amend": {"ok": false, "skipped": false, "actual_exchange_writes": 1, "rehedge_qty_amend": {"ok": false, "exchange_success": true, "ret_code": 0, "ret_msg": "OK", "request_body": {"category": "linear", "symbol": "DOGEUSDT", "orderId": "final-oid-9004", "qty": "200"}, "central_ops": {"ok": true, "exchange_success": true, "http_status": 200, "ret_code": 0, "ret_msg": "OK", "endpoint": "/v5/order/amend", "canonical_function": "BybitOrderManager._post \u2192 /v5/order/amend", "request_body": {"category": "linear", "symbol": "DOGEUSDT", "orderId": "final-oid-9004", "qty": "200"}, "request_json": "{\"category\":\"linear\",\"symbol\":\"DOGEUSDT\",\"orderId\":\"final-oid-9004\",\"qty\":\"200\"}", "order_id": null, "order_link_id": null, "latency_ms": 0.13, "error": null, "dry_run": false}, "engine": "order_engine.CentralOrderOperations", "order_id": "final-oid-9004", "actual_exchange_writes": 1, "amend_kind": "hedge_qty_only", "confirm": {"ok": false, "confirmed": false, "reason": "qty_confirm_timeout", "needs_reconcile": true}, "needs_reconcile": true, "exchange_status_unknown": true}, "wanted_qty": "200", "prior_qty": "100.0"}, "tick": true}
E       assert False

tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py:235: AssertionError
------------------------------ Captured log call -------------------------------
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.reconciliation:routing.py:44 Post-fill REST reconciliation qty or authority mismatch
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.strategy_hedge:routing.py:44 Hedge open 50% dispatch
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.strategy_entry:routing.py:44 Initial long TP worker sync
INFO     hlm.obs.trading_manager:routing.py:44 Dynamic BE coordinator evaluation
INFO     hlm.obs.strategy_break_even:routing.py:44 Dynamic break-even / exit leg sync
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
WARNING  fixed_cycle_hedge_bot.order_manager:order_manager.py:153 Bybit GET /v5/execution/list failed 401 – 
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.strategy_partial_tp:routing.py:44 First partial TP (hedge_close_25)
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.strategy_rehedge:routing.py:44 Re-hedge initial order create
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.strategy_break_even:routing.py:44 Dynamic break-even / exit leg sync
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
WARNING  fixed_cycle_hedge_bot.order_manager:order_manager.py:153 Bybit GET /v5/execution/list failed 401 – 
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.trading_manager:routing.py:44 Dynamic BE coordinator evaluation
INFO     hlm.obs.strategy_break_even:routing.py:44 Dynamic break-even / exit leg sync
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.reconciliation:routing.py:44 Post-fill REST reconciliation qty or authority mismatch
INFO     hlm.obs.reconciliation:routing.py:44 Dependent position writes blocked pending reconciliation
INFO     hlm.obs.strategy_break_even:routing.py:44 Dynamic break-even / exit leg sync
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.strategy_close_rest:routing.py:44 Automatic close rest
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.strategy_rehedge:routing.py:44 Re-hedge coordination tick
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.trading_manager:routing.py:44 Dynamic BE coordinator evaluation
INFO     hlm.obs.strategy_break_even:routing.py:44 Dynamic break-even / exit leg sync
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.strategy_rehedge:routing.py:44 Re-hedge coordination tick
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.reconciliation:routing.py:44 Post-fill REST reconciliation qty or authority mismatch
INFO     hlm.obs.reconciliation:routing.py:44 Dependent position writes blocked pending reconciliation
INFO     hlm.obs.strategy_break_even:routing.py:44 Dynamic break-even / exit leg sync
INFO     hlm.obs.persistence:routing.py:44 LIVE preview persistence
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.reconciliation:routing.py:44 Post-fill REST reconciliation qty or authority mismatch
INFO     hlm.obs.state_machine:routing.py:44 Central state snapshot dual-write transition
INFO     hlm.obs.trading_manager:routing.py:44 Coordinator write authorization
INFO     hlm.obs.position_authority:routing.py:44 Position evidence evaluated
INFO     hlm.obs.reconciliation:routing.py:44 Post-fill REST reconciliation qty or authority mismatch
INFO     hlm.obs.reconciliation:routing.py:44 Dependent position writes blocked pending reconciliation
INFO     hlm.obs.strategy_break_even:routing.py:44 Dynamic break-even / exit leg sync
INFO     hlm.obs.strategy_rehedge:routing.py:44 Re-hedge quantity amend
INFO     hlm.obs.strategy_rehedge:routing.py:44 Re-hedge coordination tick
=========================== short test summary info ============================
FAILED tests/hlm_v2/test_long_primary_complete_trading_chain_integration_v1.py::test_long_primary_complete_trading_chain_integration_v1
1 failed in 13.75s
FAIL exit=1

### Worker realtime (baseline hang noted — max 120s)
.......WORKER_REALTIME: TIMEOUT_OR_FAIL (baseline-identical hang after ~7 tests)

## Waived / baseline-only (not new integration regressions)

| Item | Note |
|------|------|
| BE overlay pair (LONG battery) | 2 FAIL — `HLM_FORBID_LIVE_EXCHANGE_WRITES` guard; same on `1ad59428` baseline |
| Nine-step worker ON | 1 FAIL on **both** `1cea2b92` (authority-only) and `e6848ed0` (integrated) — close-rest vs pending `DYNAMIC_BE_EXIT_SYNC` coordinator intent |
| Worker realtime | 7 pass then 120s timeout (environment) |
| TG24B editable fixture | Pre-existing on `1ad59428` (not in this battery run) |
