from dataclasses import replace
from decimal import Decimal

import pytest

from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import (
    init_env,
    _ledger,
    _session,
    _executor,
    InitialTpTransportOM,
    _SYM,
    _LIVE,
    _SETUP,
)

from research_charts.hlm_exit_phase_v1 import (
    persist_initial_long_tp,
    persist_initial_short_tp,
)
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    plan_real_initial_long_tp_sync,
)
from research_charts.hlm_live_real_exit_sync_v1 import (
    sync_dynamic_exits_to_real_exchange,
)
from research_charts.hlm_live_real_initial_tp_authorization_v1 import (
    initial_long_tp_worker_writes_authorized,
)
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_INITIAL_LONG_TP_SYNC,
    evaluate_trade_coordinator,
)
from research_charts.hlm_live_real_store_v1 import (
    save_real_session,
    load_real_session,
)
from research_charts.hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
)
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PENDING_TRIGGER


@pytest.mark.parametrize(
    "side,pending,target",
    [
        ("long", False, "0.07000"),
        ("long", True, "0.07000"),
        ("short", False, "0.04894"),
        ("short", True, "0.04894"),
        ("short", False, "0.04890"),
        ("short", True, "0.04890"),
    ],
)
def test_initial_tp_execution(init_env, monkeypatch, side, pending, target):

    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")

    short = side == "short"
    idx = 2 if short else 1
    leg_key = "short_tp" if short else "long_tp"
    price = Decimal(target)
    entry = "0.04925" if short else "0.06000"

    ledger = _ledger(
        long="0" if short else "500",
        short="500" if short else "0",
    )

    ledger = replace(
        ledger,
        original_main_position_qty=Decimal("500"),
        short_avg=Decimal(entry) if short else None,
        long_avg=None if short else Decimal(entry),
    )

    persist = persist_initial_short_tp if short else persist_initial_long_tp

    persist(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        price=price,
    )

    session = _session(ledger, primary_side=side)

    session["confirmed_position_snapshot"].update({
        "long_avg": None if short else entry,
        "short_avg": entry if short else None,
    })

    session["position_authority"].update({
        "long_state": CONFIRMED_FLAT if short else CONFIRMED_ACTIVE,
        "short_state": CONFIRMED_ACTIVE if short else CONFIRMED_FLAT,
    })

    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "hedge_setup_id": _SETUP,
        "primary_side": side,
        "strategy": {
            "primary_side": side,
            "exit_phase": "initial",
            "initial_long_tp_price": None if short else str(price),
            "initial_short_tp_price": str(price) if short else None,
        },
    }

    orders = []

    if pending:
        session["hedge_lifecycle_p1hfg"].update({
            "hedge_state": HEDGE_PENDING_TRIGGER,
            "hedge_cum_filled_qty": "0",
        })

        orders.append({
            "orderId": "mock-hedge-1",
            "orderLinkId": f"{_SETUP}:hedge-open-50",
            "symbol": _SYM,
            "side": "Buy" if short else "Sell",
            "positionIdx": 1 if short else 2,
            "qty": "250",
            "orderStatus": "Untriggered",
            "reduceOnly": False,
        })

    save_real_session(session)
    session = load_real_session(_SYM, _LIVE)

    coord = evaluate_trade_coordinator(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
        open_orders=orders,
        open_orders_snapshot_ok=True,
        preview=preview,
    )

    expected_state = (
        "S4_HEDGE_PENDING" if pending
        else f"S3_{side.upper()}_CONFIRMED"
    )

    print("CASE", side, expected_state, flush=True)

    assert coord["main_state"] == expected_state, coord

    assert ACTION_INITIAL_LONG_TP_SYNC in {
        row["action"] for row in coord.get("allowed_actions", [])
    }, coord

    def authorize():
        return initial_long_tp_worker_writes_authorized(
            session_doc=session,
            symbol=_SYM,
            live_setup_id=_LIVE,
            accounting=ledger,
            open_orders=orders,
            open_orders_snapshot_ok=True,
            preview=preview,
            setup_id=_SETUP,
        )

    auth = authorize()

    assert auth.get("authorized"), auth
    assert auth.get("enforcement") == "on", auth

    class DirectionalTransport(InitialTpTransportOM):

        def __init__(self):
            super().__init__()
            self.tp = ""

        def _post(self, path, body, timeout=10):
            import json

            data = json.loads(body) if isinstance(body, str) else dict(body)

            assert path.endswith("/position/trading-stop"), path
            assert int(data["positionIdx"]) == idx, data

            self.trading_stop_posts.append(data)
            self.tp = str(data["takeProfit"])

            return {"retCode": 0, "retMsg": "OK", "result": {}}

        def fetch_open_orders(self, symbol, category="linear"):
            return list(orders)

        def fetch_positions(self, symbol, category="linear"):
            return [{
                "symbol": _SYM,
                "positionIdx": idx,
                "size": "500",
                "avgPrice": entry,
                "side": "Sell" if short else "Buy",
                "takeProfit": self.tp,
            }]

    om = DirectionalTransport()
    ex = _executor(om)

    def reconcile(symbol, **kwargs):
        rows = om.fetch_positions(symbol)
        return {
            "ok": True,
            "positions": {
                "ok": True,
                "symbol": _SYM,
                "long": [] if short else rows,
                "short": rows if short else [],
            },
        }

    ex.reconcile_positions = reconcile

    def plan(legs):
        return plan_real_initial_long_tp_sync(
            symbol=_SYM,
            setup_id=_SETUP,
            session_doc=session,
            preview=preview,
            ledger=ledger,
            position_snapshot=None,
            existing_legs=legs,
        )

    def submit(prep, legs):
        return sync_dynamic_exits_to_real_exchange(
            symbol=_SYM,
            setup_id=_SETUP,
            accounting=ledger,
            position_snapshot=None,
            existing_legs=legs,
            live_setup_id=_LIVE,
            executor=ex,
            exit_levels=prep["exit_levels"],
            sync_plan=prep["sync_plan"],
            composite_exit_revision=prep["composite_exit_revision"],
            session_doc=session,
            preview=preview,
            open_orders=orders,
            open_orders_snapshot_ok=True,
            skip_automatic_sync=bool(prep.get("skip_automatic_sync")),
        )

    prep = plan({})

    assert prep.get("ok"), prep

    out = submit(prep, {})

    assert out.get("actual_exchange_writes") == 1, out
    assert len(om.trading_stop_posts) == 1

    body = om.trading_stop_posts[0]

    assert int(body["positionIdx"]) == idx, body
    assert body["tpslMode"] == "Full", body
    assert Decimal(body["takeProfit"]) == price, body

    leg = out["legs"][leg_key]

    assert leg.get("exit_phase_owner") == "initial", leg
    assert leg.get("confirmation_status") == "exchange_confirmed", leg
    assert Decimal(leg["exchange_confirmed_price"]) == price, leg

    print("MOCK_TP_CONFIRMED", side, idx, price, flush=True)

    session["applied_exit_revision"] = prep["composite_exit_revision"]

    repeat = plan(out["legs"])

    assert repeat.get("skip_automatic_sync"), repeat

    duplicate = submit(repeat, out["legs"])

    assert duplicate.get("actual_exchange_writes") == 0, duplicate
    assert len(om.trading_stop_posts) == 1

    changed_price = price + Decimal("0.00001")

    persist(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        price=changed_price,
    )

    preview["strategy"][f"initial_{side}_tp_price"] = str(changed_price)

    changed = plan(out["legs"])

    assert changed.get("ok"), changed
    assert not changed.get("skip_automatic_sync"), changed
    assert Decimal(changed["exit_levels"][leg_key + "_price"]) == changed_price

    print("CHANGED_PRICE_NOT_SUPPRESSED", side, changed_price, flush=True)

    session["dynamic_exits_armed"] = True

    assert not authorize().get("authorized")
    assert len(om.trading_stop_posts) == 1

    print("PASS", side, expected_state, "NO_DUPLICATE", flush=True)
