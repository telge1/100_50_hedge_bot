from decimal import Decimal
from types import SimpleNamespace

import pytest

from research_charts import (
    hlm_live_real_exit_lifecycle_v1 as lifecycle,
)
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_instrument_precision_v1 import (
    prime_instrument_cache,
)
from research_charts.hlm_test_isolation_v1 import (
    apply_hlm_test_isolation,
)
from research_charts.hlm_central_post_fill_reconcile_v1 import (
    STATUS_CONFIRMED,
)

D = Decimal
SYMBOL = "DOGEUSDT"
SETUP = "hlm-tg103-test"

META = {
    "symbol": SYMBOL,
    "price_scale": 5,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "source": "test",
}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)

    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)

    prime_instrument_cache(SYMBOL, META)


def accounting(side, stage):
    hedge_qty = {
        "hedge": D("250"),
        "partial": D("125"),
        "rehedge": D("250"),
    }[stage]

    fees = {
        "hedge": D("0.02022488"),
        "partial": D("0.02359569"),
        "rehedge": D("0.02700000"),
    }[stage]

    realized = (
        D("0") if stage == "hedge" else D("0.0025")
    )

    if side == "long":
        long_qty, short_qty = D("500"), hedge_qty
        long_avg, short_avg = D("0.04902"), D("0.04905")
    else:
        long_qty, short_qty = hedge_qty, D("500")
        long_avg, short_avg = D("0.04902"), D("0.04905")

    return HlmAccountingState(
        hedge_setup_id=SETUP,
        symbol=SYMBOL,
        original_main_position_qty=D("500"),
        long_qty=long_qty,
        long_avg=long_avg,
        short_qty=short_qty,
        short_avg=short_avg,
        realized_gross_pnl=realized,
        fees_paid=fees,
        funding_net=D("0"),
        fill_count={"hedge": 2, "partial": 3, "rehedge": 4}[stage],
        ledger_revision=f"tg103-{side}-{stage}",
        data_source="TEST",
        accounting_status="ok",
    )


def session(side, acct):
    return {
        "symbol": SYMBOL,
        "live_setup_id": SETUP + "-live",
        "primary_side": side,
        "trade_generation": 103,
        "dynamic_exits_armed": True,
        "confirmed_position_snapshot": {
            "status": STATUS_CONFIRMED,
            "schema": "hlm_confirmed_position_snapshot_v1",
            "ledger_revision": acct.ledger_revision,
            "position_revision": acct.ledger_revision,
            "long_qty": str(acct.long_qty),
            "short_qty": str(acct.short_qty),
            "long_avg": str(acct.long_avg),
            "short_avg": str(acct.short_avg),
        },
    }


def active_legs(side):
    if side == "long":
        return "long_tp", "short_sl"
    return "short_tp", "long_sl"


def stale_state(monkeypatch):
    state = SimpleNamespace(
        long_tp_price=D("0.04924"),
        short_sl_price=None,
        short_tp_price=D("0.04880"),
        long_sl_price=None,
    )

    monkeypatch.setattr(
        lifecycle,
        "load_exit_state",
        lambda *args, **kwargs: state,
    )


def prepare(side, acct, doc):
    out = lifecycle.plan_real_dynamic_exit_sync(
        symbol=SYMBOL,
        setup_id=SETUP,
        session_doc=doc,
        preview={
            "primary_side": side,
            "strategy": {"primary_side": side},
        },
        ledger=acct,
        position_snapshot=None,
        existing_legs={},
    )

    assert out.get("ok"), out

    sync = out["sync_plan"]
    assert sync.get("status") == "PREPARED", sync

    center = D(str(
        sync["approved_decisions"]["DL-007"]
        ["center_be_tradeable"]
    ))

    tp_leg, sl_leg = active_legs(side)

    tp_body = sync["legs"][tp_leg]["body"]
    sl_body = sync["legs"][sl_leg]["body"]

    tp = D(str(tp_body["takeProfit"]))
    sl = D(str(sl_body["stopLoss"]))

    targets = lifecycle.exit_targets_from_plan(
        sync,
        out["exit_levels"],
    )

    print(
        f"SIDE={side} "
        f"REV={acct.ledger_revision} "
        f"BE={center} TP={tp} SL={sl} "
        f"TARGETS={targets}"
    )

    assert D(str(targets[tp_leg])) == tp
    assert D(str(targets[sl_leg])) == sl

    return center, tp, sl


@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize(
    "stage", ["hedge", "partial", "rehedge"]
)
def test_automatic_shared_be(monkeypatch, side, stage):
    stale_state(monkeypatch)

    acct = accounting(side, stage)
    doc = session(side, acct)

    center, tp, sl = prepare(side, acct, doc)

    assert tp == center, (
        "STALE_PRIMARY_TP", side, stage, tp, center
    )

    assert sl == center, (
        "STALE_HEDGE_SL", side, stage, sl, center
    )


@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize("selected", ["tp", "sl"])
def test_manual_override_is_independent(
    monkeypatch, side, selected
):
    stale_state(monkeypatch)

    acct = accounting(side, "hedge")
    doc = session(side, acct)

    tp_leg, sl_leg = active_legs(side)

    leg = tp_leg if selected == "tp" else sl_leg

    manual = (
        D("0.04940") if side == "long"
        else D("0.04880")
    )

    lifecycle.bind_manual_override_meta(
        doc, leg=leg, price=str(manual)
    )

    center, tp, sl = prepare(side, acct, doc)

    if selected == "tp":
        assert tp == manual
        assert sl == center
    else:
        assert sl == manual
        assert tp == center


@pytest.mark.parametrize("side", ["long", "short"])
def test_confirmed_fill_resets_manual_prices(
    monkeypatch, side
):
    stale_state(monkeypatch)

    acct = accounting(side, "hedge")
    doc = session(side, acct)

    tp_leg, sl_leg = active_legs(side)

    lifecycle.bind_manual_override_meta(
        doc, leg=tp_leg, price="0.04940"
    )

    lifecycle.bind_manual_override_meta(
        doc, leg=sl_leg, price="0.04880"
    )

    assert not lifecycle.clear_manual_overrides_on_confirmed_fill(
        doc, applied_execution_ids=[]
    )

    assert set(doc["manual_exit_overrides"]) == {
        tp_leg, sl_leg
    }

    assert lifecycle.clear_manual_overrides_on_confirmed_fill(
        doc, applied_execution_ids=["confirmed-partial-fill"]
    )

    assert not doc.get("manual_exit_overrides")

    acct = accounting(side, "partial")

    doc["confirmed_position_snapshot"] = session(
        side, acct
    )["confirmed_position_snapshot"]

    center, tp, sl = prepare(side, acct, doc)

    assert tp == center
    assert sl == center


@pytest.mark.parametrize("side", ["long", "short"])
def test_initial_phase_is_not_modified(side):
    acct = accounting(side, "hedge")
    doc = session(side, acct)

    profile = lifecycle.direction_profile_for_real(
        doc, {"primary_side": side}
    )

    payload = {
        "exit_phase": "initial",
        "long_tp_price": "0.04924",
        "short_tp_price": "0.04880",
    }

    out = lifecycle._normalize_dynamic_exit_levels_payload(
        payload,
        state=None,
        profile=profile,
        overrides={},
        dynamic=False,
    )

    assert out == payload

    out = lifecycle._normalize_dynamic_exit_levels_payload(
        payload,
        state=None,
        profile=profile,
        overrides={},
        dynamic=True,
    )

    assert out == payload
