"""IST/SOLL oracles and milestone evaluation for TG44 trace-driven replay Phase 2."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from research_charts.tests import hlm_tg44_replay_fixtures_v1 as p0

TG44_ENTRY_EXEC = "df5bcab2-c63c-593c-b223-57717d2c3a3d"
TG44_HEDGE_EXEC = "e0d90222-8a18-52cb-a26f-b328babad492"
TG44_PARTIAL_EXEC = "e0f07eb2-0372-574b-94ae-0032293ed803"
TG44_ENTRY_OID = "ce5d4145-4bc6-4c35-bb7c-1eb7401d7f04"
TG44_HEDGE_OID = "13b379a2-2312-4c1a-bbfd-1ec96188c3c4"
TG44_PARTIAL_OID = "75155d36-f259-441f-a70b-3e1ba7b41589"

MILESTONE_CHAIN: list[str] = [f"M{i:02d}" for i in range(1, 15)]


def load_ist() -> dict[str, Any]:
    return p0.load_ist_oracle()


def load_soll() -> dict[str, Any]:
    return p0.load_soll_contract()


def dedupe_key(exec_id: str, order_id: str, side: str) -> tuple[str, str, str]:
    return (str(exec_id or ""), str(order_id or ""), str(side or ""))


def terminal_collision_ingress_keys(terminal: dict[str, Any]) -> list[tuple[str, str, str]]:
    return [
        dedupe_key(r.get("execId"), r.get("orderId"), r.get("side"))
        for r in terminal.get("executions") or []
    ]


def count_duplicate_exec_id_rows(terminal: dict[str, Any], exec_id: str) -> int:
    return sum(1 for r in terminal.get("executions") or [] if str(r.get("execId")) == exec_id)


@dataclass
class ReplayEvalContext:
    symbol: str
    live_setup_id: str
    hedge_setup_id: str
    session: dict[str, Any]
    engine_state: Any
    om: Any | None
    live_start_outcome: dict[str, Any] | None
    last_tick: dict[str, Any] | None
    last_reconcile: dict[str, Any] | None
    ws_ingress_total: int = 0
    ws_ingress_historical: int = 0
    ws_ingress_terminal_rest: int = 0
    worker_tick_count: int = 0
    trace_order_events: list[str] = field(default_factory=list)
    chain_blocker: str | None = None
    flat_reconcile: dict[str, Any] | None = None
    accounting_recovery_pending: bool | None = None
    preview_variant: str = "post_finalize"


def _fills(ctx: ReplayEvalContext) -> list[Any]:
    st = ctx.engine_state
    return list(getattr(st, "fills", None) or [])


def _fill_by_exec(ctx: ReplayEvalContext, exec_id: str) -> Any | None:
    for f in _fills(ctx):
        if str(getattr(f, "execution_id", "") or "") == exec_id:
            return f
    return None


def _ledger_actions(ctx: ReplayEvalContext) -> list[str]:
    return [str(getattr(f, "action", "") or "") for f in _fills(ctx)]


def _om_posts_paths(ctx: ReplayEvalContext) -> list[str]:
    if ctx.om is None:
        return []
    return [str(p) for p, _ in getattr(ctx.om, "posts", []) or []]


def _update_chain_blocker(ctx: ReplayEvalContext, mid: str, verdict: str, notes: str) -> None:
    if verdict in ("FAIL", "BLOCKED") and mid in ("M01", "M02"):
        if ctx.chain_blocker is None:
            ctx.chain_blocker = f"{mid}: {notes or verdict}"


def evaluate_milestone(mid: str, ctx: ReplayEvalContext) -> tuple[str, str, dict[str, Any]]:
    """Return (verdict, notes, observed_detail) from productive paths only."""
    if ctx.chain_blocker and mid not in ("M01",):
        return (
            "BLOCKED",
            f"prerequisite: {ctx.chain_blocker}",
            {"chain_blocker": ctx.chain_blocker},
        )

    sess = ctx.session
    lc = sess.get("hedge_lifecycle_p1hfg") or {}
    fills = _fills(ctx)
    detail: dict[str, Any] = {
        "ledger_fill_count": len(fills),
        "ledger_exec_ids": [str(getattr(f, "execution_id", "")) for f in fills],
        "ledger_actions": _ledger_actions(ctx),
        "hedge_state": lc.get("hedge_state"),
        "tp_state": lc.get("tp_state"),
        "real_session_active": sess.get("real_session_active"),
        "entry_submit_status": sess.get("entry_submit_status"),
    }

    if mid == "M01":
        start = ctx.live_start_outcome or {}
        active = bool(sess.get("real_session_active"))
        accepted = str(start.get("entry_submit_status") or "") in (
            "EXCHANGE_ACCEPTED",
            "ORDER_CONFIRMED",
            "SUBMITTED",
        ) or start.get("ok")
        blocked = bool(start.get("blocked"))
        notes = ""
        if ctx.preview_variant == "stale":
            ok = blocked and str(start.get("reason")) == "preview_not_ready_for_start"
            notes = "negative control: STALE preview must stay blocked"
            verdict = "PASS" if ok else "FAIL"
        else:
            reason = str(start.get("reason") or "")
            if reason == "real_session_already_active" and active:
                ok = True
                notes = "idempotent start: session already active"
            else:
                ok = active and (accepted or not blocked)
                notes = "" if ok else f"live_start blocked={blocked} reason={reason} active={active}"
            verdict = "PASS" if ok else "FAIL"
        _update_chain_blocker(ctx, mid, verdict, notes)
        detail["live_start"] = {k: start.get(k) for k in ("blocked", "reason", "entry_submit_status", "ok")}
        return verdict, notes, detail

    if mid == "M02":
        f = _fill_by_exec(ctx, TG44_ENTRY_EXEC)
        promoted = (ctx.last_reconcile or {}).get("pending_entry_reconcile", {}).get("promoted_to_real_session")
        ok = f is not None or promoted is True
        verdict = "PASS" if ok else "FAIL"
        notes = "" if ok else "entry exec not in ledger and reconcile did not promote"
        if f is not None:
            detail["entry_fill"] = {
                "exec_id": TG44_ENTRY_EXEC,
                "order_id": str(getattr(f, "order_id", "")),
                "side": str(getattr(f, "side", "")),
                "qty": str(getattr(f, "qty", "")),
                "action": str(getattr(f, "action", "")),
            }
        _update_chain_blocker(ctx, mid, verdict, notes)
        return verdict, notes, detail

    if mid == "M03":
        posts = _om_posts_paths(ctx)
        hedge_create = any(p.endswith("/order/create") for p in posts)
        omap = sess.get("order_map") or {}
        has_hedge = any(
            str(v.get("hedge_action") or "") == "hedge_open_50" for v in omap.values() if isinstance(v, dict)
        )
        tick_ev = ((ctx.last_tick or {}).get("p1hfg_hedge_tick") or {}).get("hedge_events") or []
        ok = hedge_create or has_hedge or bool(tick_ev)
        verdict = "PASS" if ok else "BLOCKED"
        notes = "" if ok else "no hedge order create observed on productive path"
        detail["hedge_create_posts"] = sum(1 for p in posts if p.endswith("/order/create"))
        return verdict, notes, detail

    if mid == "M04":
        posts = _om_posts_paths(ctx)
        tp_stop = any("trading-stop" in p or "position/trading-stop" in p for p in posts)
        ok = tp_stop or lc.get("initial_long_tp_armed") or sess.get("initial_long_tp_exchange_order_id")
        verdict = "PASS" if ok else "BLOCKED"
        notes = "" if ok else "initial TP transport not observed"
        detail["trading_stop_posts"] = [p for p in posts if "trading-stop" in p]
        return verdict, notes, detail

    if mid == "M05":
        f = _fill_by_exec(ctx, TG44_HEDGE_EXEC)
        ok = (
            f is not None
            and str(getattr(f, "order_id", "")) == TG44_HEDGE_OID
            and str(getattr(f, "side", "")).lower() in ("sell", "short")
            and Decimal(str(getattr(f, "qty", 0) or 0)) == Decimal("250")
        )
        if f is not None:
            detail["hedge_fill"] = {
                "exec_id": TG44_HEDGE_EXEC,
                "order_id": str(getattr(f, "order_id", "")),
                "action": str(getattr(f, "action", "")),
                "qty": str(getattr(f, "qty", "")),
                "hedge_state": lc.get("hedge_state"),
            }
        soll_ok = str(getattr(f, "action", "")) == "HEDGE_OPEN_50" if f else False
        if ok and not soll_ok:
            ok = False
            notes = f"fill present but action={getattr(f, 'action', None)!r}"
        else:
            notes = "" if ok else "expected hedge fill e0d90222 / 250 Sell / HEDGE_OPEN_50"
        return ("PASS" if ok else "FAIL"), notes, detail

    if mid == "M06":
        tick = ctx.last_tick or {}
        be = tick.get("dynamic_be_exit_tick") or tick.get("real_be_exit_tick") or {}
        ok = bool(be) or lc.get("be_center_price") or sess.get("be_exit_pending_intent")
        verdict = "PASS" if ok else "BLOCKED"
        notes = "" if ok else "dynamic BE path not reached in replay"
        detail["dynamic_be_tick_keys"] = list(be.keys()) if isinstance(be, dict) else []
        return verdict, notes, detail

    if mid == "M07":
        amend_failed = "order_amend_confirm_failed" in ctx.trace_order_events
        amend_posts = [a for a in getattr(ctx.om, "amend_log", []) or [] if isinstance(a, dict)]
        ok = amend_posts or amend_failed
        verdict = "PASS" if ok else "BLOCKED"
        notes = "" if ok else "partial amend not observed"
        detail["amend_log_count"] = len(amend_posts)
        detail["trace_amend_failed"] = amend_failed
        return verdict, notes, detail

    if mid == "M08":
        idx_fail = ctx.trace_order_events.index("order_amend_confirm_failed") if "order_amend_confirm_failed" in ctx.trace_order_events else -1
        idx_partial = -1
        for i, e in enumerate(ctx.trace_order_events):
            if "partial" in e or e == "order_create_confirmed":
                idx_partial = i
        ok = idx_fail >= 0 and (idx_partial < 0 or idx_fail <= idx_partial + 2)
        verdict = "PASS" if ok else "BLOCKED"
        notes = "" if ok else "amend/fill race ordering not evidenced"
        return verdict, notes, detail

    if mid == "M09":
        f = _fill_by_exec(ctx, TG44_PARTIAL_EXEC)
        ok = f is not None or lc.get("tp_state") == "TP_FILLED"
        verdict = "PASS" if ok else "BLOCKED"
        notes = "" if ok else "partial fill / TP_FILLED not observed"
        if f:
            detail["partial_fill"] = {"exec_id": TG44_PARTIAL_EXEC, "action": str(getattr(f, "action", ""))}
        return verdict, notes, detail

    if mid == "M10":
        posts = _om_posts_paths(ctx)
        cr = lc.get("close_rest_state") or lc.get("hedge_state")
        ok = any("order/create" in p for p in posts) and (
            lc.get("close_rest_state") == "CLOSE_REST_ACTIVE" or CLOSE_REST_hint(sess)
        )
        verdict = "PASS" if ok else "BLOCKED"
        notes = "" if ok else "close rest submit not observed"
        detail["close_rest_state"] = cr
        return verdict, notes, detail

    if mid == "M11":
        posts = _om_posts_paths(ctx)
        be_posts = [p for p in posts if "trading-stop" in p]
        ok = len(be_posts) >= 2 or bool(sess.get("be_recenter_transport_count"))
        verdict = "PASS" if ok else "BLOCKED"
        notes = "" if ok else "BE recenter transport not observed"
        detail["trading_stop_post_count"] = len(be_posts)
        return verdict, notes, detail

    if mid == "M12":
        hist = ctx.ws_ingress_historical
        term = ctx.ws_ingress_terminal_rest
        booked = {str(getattr(f, "execution_id", "")) for f in fills}
        terminal_execs = {TG44_HEDGE_EXEC}  # subset; full terminal ids from REST fixture evaluated in tests
        detail.update(
            {
                "ws_ingress_historical": hist,
                "ws_ingress_terminal_rest_labeled": term,
                "terminal_fills_booked": sorted(booked & terminal_execs),
            }
        )
        soll = load_soll()["ledger_includes_all_owned_terminal_fills"]
        ist = load_ist()
        if term == 0:
            return "BLOCKED", "terminal REST-labeled ingress not fed yet", detail
        if soll and not ist["terminal_fills_booked_in_ledger"]:
            return "FAIL", "IST: terminal ingress does not fully book (SOLL requires all)", detail
        return "PASS", "", detail

    if mid == "M13":
        om = ctx.om
        long_q = str(getattr(om, "_long_qty", "") if om else "")
        short_q = str(getattr(om, "_short_qty", "") if om else "")
        fr = ctx.flat_reconcile or {}
        flat_ok = long_q in ("0", "0.0", "") and short_q in ("0", "0.0", "")
        recon_ok = fr.get("status") == "FLAT_CONFIRMED" or fr.get("flat_confirmed") is True
        acc = getattr(ctx.engine_state, "accounting", None)
        resid_long = str(getattr(acc, "long_qty", "") if acc else "")
        resid_short = str(getattr(acc, "short_qty", "") if acc else "")
        detail.update(
            {
                "mock_long_qty": long_q,
                "mock_short_qty": short_q,
                "ledger_long_qty": resid_long,
                "ledger_short_qty": resid_short,
                "flat_reconcile": fr,
            }
        )
        ok = flat_ok and recon_ok
        if flat_ok and not recon_ok:
            return "FAIL", "exchange mock flat but productive flat reconcile not confirmed", detail
        if not flat_ok:
            return "FAIL", f"position not flat mock L={long_q} S={short_q}", detail
        return "PASS", "", detail

    if mid == "M14":
        pending = ctx.accounting_recovery_pending
        if pending is None:
            from research_charts.hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending

            pending = session_accounting_recovery_pending(sess)
        inactive = not bool(sess.get("real_session_active"))
        detail["accounting_recovery_pending"] = pending
        detail["real_session_active"] = sess.get("real_session_active")
        soll = not load_soll()["no_accounting_recovery_pending_after_flat"]
        if pending and soll:
            return "FAIL", "IST: accounting recovery still pending after flat", detail
        if pending:
            return "FAIL", "accounting recovery pending", detail
        if not inactive:
            return "BLOCKED", "session still active — retirement incomplete", detail
        return "PASS", "", detail

    return "BLOCKED", f"unknown milestone {mid}", detail


def CLOSE_REST_hint(sess: dict[str, Any]) -> bool:
    lc = sess.get("hedge_lifecycle_p1hfg") or {}
    st = str(lc.get("close_rest_state") or lc.get("hedge_state") or "")
    return "CLOSE_REST" in st


def milestone_verdict_counts(milestones: list[Any]) -> dict[str, int]:
    out = {"PASS": 0, "FAIL": 0, "XFAIL": 0, "XPASS": 0, "BLOCKED": 0}
    for ms in milestones:
        v = getattr(ms, "verdict", None) or (ms.get("verdict") if isinstance(ms, dict) else "BLOCKED")
        out[str(v)] = out.get(str(v), 0) + 1
    return out