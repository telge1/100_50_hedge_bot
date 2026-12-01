"""Simulated fill ledgers and Combined BE enrichment for HLM dev."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_combined_be_v1 import compute_combined_be
from .hlm_position_model_v1 import HlmPositionSnapshot, utc_now_iso
from .hlm_position_simulation_v1 import compute_hedge_ratio_pct
from .hlm_setup_actions_v1 import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_OPEN,
    RE_HEDGE_50,
)
from .hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger, replay_ledger_prefix

_DS = "SIMULATION"
_DOG = "DOGEUSDT"


def _fill(
    *,
    setup: str,
    sym: str,
    exec_id: str,
    ts: str,
    action: str,
    side: str,
    idx: int,
    qty: str,
    price: str,
    fee: str | None = None,
) -> HlmSetupFill:
    notional = Decimal(qty) * Decimal(price)
    return HlmSetupFill(
        hedge_setup_id=setup,
        symbol=sym,
        execution_id=exec_id,
        order_id=exec_id,
        order_link_id=None,
        timestamp=ts,
        side=side,
        position_idx=idx,
        action=action,
        qty=Decimal(qty),
        fill_price=Decimal(price),
        fee=Decimal(fee) if fee is not None else None,
        fee_currency="USDT",
        data_source=_DS,
    )


def fixture_doge_ref_a(*, setup_id: str = "hlm-sim-doge-a") -> list[HlmSetupFill]:
    return [
        _fill(
            setup=setup_id,
            sym=_DOG,
            exec_id="doge-a-long-1",
            ts="2026-01-01T00:00:01Z",
            action=MAIN_LONG_OPEN,
            side="Buy",
            idx=1,
            qty="10000",
            price="0.060000",
        ),
        _fill(
            setup=setup_id,
            sym=_DOG,
            exec_id="doge-a-short-1",
            ts="2026-01-01T00:00:02Z",
            action=HEDGE_OPEN_50,
            side="Sell",
            idx=2,
            qty="5000",
            price="0.058000",
        ),
    ]


def fixture_doge_cycle_b(*, setup_id: str = "hlm-sim-doge-cycle") -> list[HlmSetupFill]:
    s = setup_id
    return [
        _fill(setup=s, sym=_DOG, exec_id="cyc-1", ts="2026-01-01T01:00:00Z", action=MAIN_LONG_OPEN, side="Buy", idx=1, qty="10000", price="0.060000"),
        _fill(setup=s, sym=_DOG, exec_id="cyc-2", ts="2026-01-01T01:01:00Z", action=HEDGE_OPEN_50, side="Sell", idx=2, qty="5000", price="0.058000"),
        _fill(setup=s, sym=_DOG, exec_id="cyc-3", ts="2026-01-01T01:02:00Z", action=HEDGE_CLOSE_25, side="Buy", idx=2, qty="2500", price="0.055000"),
        _fill(setup=s, sym=_DOG, exec_id="cyc-4", ts="2026-01-01T01:03:00Z", action=RE_HEDGE_50, side="Sell", idx=2, qty="2500", price="0.054000"),
        _fill(setup=s, sym=_DOG, exec_id="cyc-5", ts="2026-01-01T01:04:00Z", action=HEDGE_CLOSE_25, side="Buy", idx=2, qty="2500", price="0.052000"),
        _fill(setup=s, sym=_DOG, exec_id="cyc-6", ts="2026-01-01T01:05:00Z", action=HEDGE_FINAL_CLOSE, side="Buy", idx=2, qty="2500", price="0.054000"),
    ]


def fixture_bnb_25pct(*, setup_id: str = "hlm-sim-bnb-b") -> list[HlmSetupFill]:
    return [
        _fill(setup=setup_id, sym="BNBUSDT", exec_id="bnb-l1", ts="2026-01-02T00:00:00Z", action=MAIN_LONG_OPEN, side="Buy", idx=1, qty="10000", price="0.060000"),
        _fill(setup=setup_id, sym="BNBUSDT", exec_id="bnb-s1", ts="2026-01-02T00:00:01Z", action=HEDGE_OPEN_50, side="Sell", idx=2, qty="2500", price="0.058000"),
    ]


def fixture_xrp_no_short(*, setup_id: str = "hlm-sim-xrp-c") -> list[HlmSetupFill]:
    return [
        _fill(setup=setup_id, sym="XRPUSDT", exec_id="xrp-l1", ts="2026-01-03T00:00:00Z", action=MAIN_LONG_OPEN, side="Buy", idx=1, qty="10000", price="0.060000"),
    ]


_LEDGER_BY_SYMBOL: dict[str, str] = {
    "DOGEUSDT": "A",
    "BNBUSDT": "B",
    "XRPUSDT": "C",
}


def _fills_for_symbol(symbol: str, hedge_setup_id: str | None) -> list[HlmSetupFill] | None:
    sym = symbol.upper()
    key = _LEDGER_BY_SYMBOL.get(sym)
    setup = hedge_setup_id or f"hlm-sim-{sym.lower()}"
    if key == "A":
        from .hlm_dev_ledger_fixture_v1 import load_dev_ledger_fixture

        fix = load_dev_ledger_fixture(sym)
        if fix and fix.get("fixture") == "cycle_b":
            step = int(fix.get("step") or 0)
            fills = fixture_doge_cycle_b(setup_id=setup)
            if step <= 0:
                return fixture_doge_ref_a(setup_id=setup)
            subset = sorted(fills, key=lambda f: (f.timestamp, f.execution_id))[:step]
            return subset if subset else fixture_doge_ref_a(setup_id=setup)
        if fix and fix.get("fixture") == "ref_a":
            return fixture_doge_ref_a(setup_id=setup)
        return fixture_doge_ref_a(setup_id=setup)
    if key == "B":
        return fixture_bnb_25pct(setup_id=setup)
    if key == "C":
        return fixture_xrp_no_short(setup_id=setup)
    return None


def resolve_simulation_accounting(
    *,
    symbol: str,
    hedge_setup_id: str | None,
) -> tuple[Any, list[HlmSetupFill] | None]:
    from .hlm_setup_ledger_v1 import HlmAccountingState

    if not hlm_dev.dev_mode_enabled():
        st = HlmAccountingState(
            hedge_setup_id=hedge_setup_id or "",
            symbol=symbol,
            original_main_position_qty=None,
            long_qty=Decimal("0"),
            long_avg=None,
            short_qty=Decimal("0"),
            short_avg=None,
            realized_gross_pnl=Decimal("0"),
            fees_paid=Decimal("0"),
            funding_net=Decimal("0"),
            fill_count=0,
            ledger_revision="",
            data_source=_DS,
            accounting_status="unavailable",
        )
        return st, None
    from .hlm_manual_sim_lab_v1 import load_bundle

    from .hlm_manual_sim_status_v1 import blocks_dev_scenario

    bundle = load_bundle(symbol=symbol, hedge_setup_id=hedge_setup_id)
    if bundle is not None and blocks_dev_scenario(bundle) and bundle.pending_entry and not bundle.fills:
        st = replay_ledger(
            [],
            hedge_setup_id=bundle.sim_setup_id,
            symbol=symbol,
            data_source=_DS,
        )
        st.accounting_status = "ok"
        return st, []
    if bundle is not None and bundle.fills:
        try:
            st = replay_ledger(bundle.fills, hedge_setup_id=bundle.sim_setup_id, symbol=symbol, data_source=_DS)
            return st, bundle.fills
        except ValueError:
            st = replay_ledger([], hedge_setup_id=bundle.sim_setup_id, symbol=symbol, data_source=_DS)
            st.accounting_status = "error"
            return st, bundle.fills
    if bundle is not None and blocks_dev_scenario(bundle):
        st = replay_ledger([], hedge_setup_id=bundle.sim_setup_id, symbol=symbol, data_source=_DS)
        st.accounting_status = "ok"
        return st, []
    fills = _fills_for_symbol(symbol, hedge_setup_id)
    if not fills:
        st = replay_ledger(
            [],
            hedge_setup_id=hedge_setup_id or f"hlm-sim-{symbol.lower()}",
            symbol=symbol,
        )
        st.accounting_status = "missing_ledger"
        return st, None
    setup = hedge_setup_id or fills[0].hedge_setup_id
    try:
        st = replay_ledger(fills, hedge_setup_id=setup, symbol=symbol)
        return st, fills
    except ValueError:
        st = replay_ledger([], hedge_setup_id=setup, symbol=symbol)
        st.accounting_status = "error"
        return st, fills


def enrich_status_with_combined_be(
    status: dict[str, Any],
    snapshot: HlmPositionSnapshot | None,
) -> dict[str, Any]:
    sym = str(status.get("symbol") or "").upper()
    setup = status.get("hedge_setup_id")
    acct, _fills = resolve_simulation_accounting(symbol=sym, hedge_setup_id=setup)
    calc_at = utc_now_iso()
    if snapshot and snapshot.snapshot_status in ("missing", "inactive", "stale"):
        if snapshot.snapshot_status == "missing":
            acct.accounting_status = "missing_ledger"
        elif snapshot.snapshot_status == "stale":
            pass
    be = compute_combined_be(acct, snapshot, calculated_at=calc_at)
    out = dict(status)
    out["accounting"] = acct.to_dict()
    out["combined_be"] = be.to_dict()
    out["calculation_status"] = be.calculation_status
    out["accounting_status"] = acct.accounting_status
    out["calculation_revision"] = be.calculation_revision
    out["calculated_at"] = calc_at
    pnl = dict(out.get("pnl") or {})
    if be.calculation_status == "ok" and be.price is not None:
        pnl["break_even"] = format(be.price, "f")
        pnl["realized_hedge_pnl"] = format(be.realized_gross_pnl, "f")
        pnl["fees_paid"] = format(be.fees_paid, "f")
        pnl["fees_exit_expected"] = format(be.fees_exit_at_be, "f")
        pnl["combined_net_at_mark"] = (
            format(be.net_pnl_at_mark, "f") if be.net_pnl_at_mark is not None else None
        )
        if be.funding_net is not None and be.funding_net != 0:
            pnl["fees_funding"] = format(be.funding_net, "f")
        else:
            pnl["fees_funding"] = format(be.fees_paid, "f") if be.fees_paid else None
        pnl["total_net_pnl"] = (
            format(be.net_pnl_at_mark, "f") if be.net_pnl_at_mark is not None else pnl.get("total_net_pnl")
        )
    else:
        pnl["break_even"] = None
        pnl["realized_hedge_pnl"] = None
        pnl["fees_paid"] = None
        pnl["fees_exit_expected"] = None
    out["pnl"] = pnl
    if snapshot and acct.original_main_position_qty:
        ratio = compute_hedge_ratio_pct(
            short_size=acct.short_qty,
            original_main_qty=acct.original_main_position_qty,
        )
        pos = dict(out.get("position") or {})
        if ratio is not None:
            pos["current_hedge_pct"] = float(ratio)
        out["position"] = pos
    return out


def cycle_b_state_after_step(step: int, setup_id: str = "hlm-sim-doge-cycle") -> Any:
    fills = fixture_doge_cycle_b(setup_id=setup_id)
    return replay_ledger_prefix(fills, hedge_setup_id=setup_id, symbol=_DOG, through_step=step)