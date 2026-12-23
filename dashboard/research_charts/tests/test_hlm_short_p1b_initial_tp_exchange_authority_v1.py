"""SHORT P1B Step 0 — shared initial TP exchange price authority (profile-parametrized)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from hlm.core.direction.profile import LONG_PRIMARY_PROFILE, SHORT_PRIMARY_PROFILE
from research_charts.hlm_exit_phase_v1 import load_exit_state, persist_initial_short_tp, persist_initial_tp_for_profile
from research_charts.hlm_live_initial_long_tp_authority_v1 import (
    _tp_prices_equal,
    apply_authoritative_initial_long_tp_to_preview,
    apply_authoritative_initial_short_tp_to_preview,
)
from research_charts.hlm_live_real_exit_leg_v1 import build_exit_leg_record, leg_is_exchange_confirmed
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import (
    InitialTpTransportOM,
    _executor,
    _preview,
    _session,
    init_env,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-test-live"
_SETUP = "hlm-test"
_TG = 7
_CONFIRMED_LONG = "0.04732"
_STALE_CHART = "0.04753"
_CONFIRMED_SHORT = "0.04520"
_NEW_SHORT = "0.04540"


def _preview_long(*, tg: int = _TG, price: str = _STALE_CHART) -> dict:
    p = _preview()
    p["primary_side"] = "long"
    p["trade_generation"] = tg
    p["revision"] = 12
    p["strategy"] = {"initial_long_tp_price": price, "exit_phase": "initial"}
    return p


def _preview_short(*, tg: int = _TG, price: str = _STALE_CHART) -> dict:
    p = _preview()
    p["primary_side"] = "short"
    p["trade_generation"] = tg
    p["revision"] = 12
    p["strategy"] = {"initial_short_tp_price": price, "exit_phase": "initial"}
    return p


def _confirmed_leg(session: dict, price: str, *, leg: str, executor: InitialTpTransportOM) -> dict:
    if leg == "short_tp":
        return {
            "leg": "short_tp",
            "confirmation_status": "exchange_confirmed",
            "exchange_confirmed_price": price,
            "confirmed_price": price,
            "trade_generation": session.get("trade_generation"),
        }
    om = executor
    om._long_tp = price
    submit = {"ok": True, "exchange_success": True, "confirm": {"ok": True}}
    prep = {"body": {"takeProfit": price}}
    return build_exit_leg_record(
        leg=leg,
        symbol=_SYM,
        session_doc=session,
        prep=prep,
        submit=submit,
        existing=None,
        want_price=price,
        executor=_executor(om),
    )


def _in_flight_leg(session: dict, *, leg: str, confirmed: str, requested: str) -> dict:
    if leg == "short_tp":
        return {
            "confirmation_status": "api_ack_pending_rest",
            "rest_confirmed_trigger_price": confirmed,
            "requested_normalized_price": requested,
            "trade_generation": session.get("trade_generation"),
        }
    existing = _confirmed_leg(session, confirmed, leg=leg, executor=InitialTpTransportOM())
    existing["rest_confirmed_trigger_price"] = confirmed
    submit = {"ok": True, "exchange_success": True}
    prep = {"body": {"takeProfit": requested}}
    leg_row = build_exit_leg_record(
        leg=leg,
        symbol=_SYM,
        session_doc=session,
        prep=prep,
        submit=submit,
        existing=existing,
        want_price=requested,
        executor=None,
    )
    leg_row["rest_confirmed_trigger_price"] = confirmed
    return leg_row


@pytest.fixture()
def authority_env(init_env, monkeypatch, tmp_path):
    ledger = _ledger_short_ready()
    session_doc = _session(
        ledger,
        trade_generation=_TG,
        exit_legs={},
    )
    ws = SimpleNamespace(drawings=MagicMock())
    persist_calls: list = []

    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1._load_real_session_for_preview",
        lambda preview, **k: dict(session_doc),
    )
    _chart_stub = {"ok": True, "price": _STALE_CHART, "drawing_id": "d-stale"}

    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1.resolve_initial_long_tp_from_chart",
        lambda *a, **k: dict(_chart_stub),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1.resolve_initial_tp_from_chart",
        lambda *a, **k: dict(_chart_stub),
    )

    from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp, persist_initial_tp_for_profile as _pip

    _real_long = persist_initial_long_tp
    _real_profile = _pip

    def _track_long(**kw):
        persist_calls.append(("long", kw))
        return _real_long(**kw)

    def _track_profile(**kw):
        persist_calls.append(("profile", kw))
        return _real_profile(**kw)

    monkeypatch.setattr("research_charts.hlm_exit_phase_v1.persist_initial_long_tp", _track_long)
    monkeypatch.setattr("research_charts.hlm_exit_phase_v1.persist_initial_tp_for_profile", _track_profile)
    yield SimpleNamespace(
        ws=ws,
        session_doc=session_doc,
        persist_calls=persist_calls,
    )


def _ledger_short_ready():
    from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import _ledger

    return _ledger(short="500", long="0")


# --- LONG parity (1cea2b92 semantics) ---


def test_long_exchange_leg_overrides_stale_chart(authority_env):
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(
            authority_env.session_doc, _CONFIRMED_LONG, leg="long_tp", executor=InitialTpTransportOM()
        ),
    }
    preview = _preview_long(price=_STALE_CHART)
    out = apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("authority") == "exchange_leg"
    assert preview["strategy"]["initial_long_tp_price"] == _CONFIRMED_LONG


def test_long_api_ack_without_confirm_skips_exchange_price(authority_env):
    leg = {
        "confirmation_status": "api_ack_only",
        "requested_normalized_price": _STALE_CHART,
        "trade_generation": _TG,
    }
    authority_env.session_doc["exit_legs"] = {"long_tp": leg}
    preview = _preview_long(price="0.04000")
    assert leg_is_exchange_confirmed(leg) is False
    out = apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("skipped") == "initial_tp_amend_in_flight"
    assert preview["strategy"]["initial_long_tp_price"] == "0.04000"


def test_long_in_flight_retains_rest_confirmed_price(authority_env):
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _in_flight_leg(
            authority_env.session_doc, leg="long_tp", confirmed=_CONFIRMED_LONG, requested=_STALE_CHART
        ),
    }
    preview = _preview_long(price=_STALE_CHART)
    out = apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("authority") == "exchange_leg"
    assert preview["strategy"]["initial_long_tp_price"] == _CONFIRMED_LONG


def test_long_trade_generation_mismatch_skips(authority_env):
    authority_env.session_doc["trade_generation"] = 99
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(
            {**authority_env.session_doc, "trade_generation": 99},
            "0.04000",
            leg="long_tp",
            executor=InitialTpTransportOM(),
        ),
    }
    preview = _preview_long(tg=_TG, price=_STALE_CHART)
    out = apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("skipped") == "trade_generation_mismatch"


def test_long_exit_state_only_alignment_uses_profile_persist(authority_env):
    persist_initial_tp_for_profile(
        hedge_setup_id=_SETUP,
        symbol=_SYM,
        price=Decimal("0.04800"),
        profile=LONG_PRIMARY_PROFILE,
    )
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(
            authority_env.session_doc, _CONFIRMED_LONG, leg="long_tp", executor=InitialTpTransportOM()
        ),
    }
    preview = _preview_long(price=_CONFIRMED_LONG)
    authority_env.persist_calls.clear()
    out = apply_authoritative_initial_long_tp_to_preview(
        authority_env.ws, preview, symbol=_SYM, persist_exit_state=True
    )
    assert out.get("exit_state_only_alignment") is True
    state = load_exit_state(_SETUP, symbol=_SYM)
    assert _tp_prices_equal(
        _SYM, state.initial_long_tp_price, _CONFIRMED_LONG, strategy_price_key="initial_long_tp_price"
    )


# --- SHORT primary (same authority function) ---


def test_short_exchange_leg_overrides_stale_chart(authority_env):
    authority_env.session_doc["exit_legs"] = {
        "short_tp": _confirmed_leg(
            authority_env.session_doc, _CONFIRMED_SHORT, leg="short_tp", executor=InitialTpTransportOM()
        ),
    }
    preview = _preview_short(price=_STALE_CHART)
    out = apply_authoritative_initial_short_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("authority") == "exchange_leg"
    assert _tp_prices_equal(
        _SYM, preview["strategy"]["initial_short_tp_price"], _CONFIRMED_SHORT, strategy_price_key="initial_short_tp_price"
    )
    assert out.get("hedge_action") == "initial_short_tp"


def test_short_uses_short_tp_leg_not_long_tp(authority_env):
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(
            authority_env.session_doc, _CONFIRMED_LONG, leg="long_tp", executor=InitialTpTransportOM()
        ),
    }
    preview = _preview_short(price=_STALE_CHART)
    out = apply_authoritative_initial_short_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("authority") == "chart"
    assert preview["strategy"]["initial_short_tp_price"] == _STALE_CHART


def test_short_in_flight_retains_rest_confirmed(authority_env):
    authority_env.session_doc["exit_legs"] = {
        "short_tp": _in_flight_leg(
            authority_env.session_doc, leg="short_tp", confirmed=_CONFIRMED_SHORT, requested=_STALE_CHART
        ),
    }
    preview = _preview_short(price=_STALE_CHART)
    out = apply_authoritative_initial_short_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("authority") == "exchange_leg"
    assert _tp_prices_equal(
        _SYM, preview["strategy"]["initial_short_tp_price"], _CONFIRMED_SHORT, strategy_price_key="initial_short_tp_price"
    )


def test_short_exit_state_persist_fields(authority_env):
    persist_initial_short_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_NEW_SHORT))
    authority_env.session_doc["exit_legs"] = {
        "short_tp": _confirmed_leg(
            authority_env.session_doc, _CONFIRMED_SHORT, leg="short_tp", executor=InitialTpTransportOM()
        ),
    }
    preview = _preview_short(price=_CONFIRMED_SHORT)
    authority_env.persist_calls.clear()
    out = apply_authoritative_initial_short_tp_to_preview(
        authority_env.ws, preview, symbol=_SYM, persist_exit_state=True
    )
    assert out.get("exit_state_only_alignment") is True
    state = load_exit_state(_SETUP, symbol=_SYM)
    assert state is not None
    assert _tp_prices_equal(
        _SYM, state.initial_short_tp_price, _CONFIRMED_SHORT, strategy_price_key="initial_short_tp_price"
    )


def test_short_api_ack_only_no_exchange_authority(authority_env):
    leg = {
        "confirmation_status": "api_ack_only",
        "requested_normalized_price": _STALE_CHART,
        "trade_generation": _TG,
    }
    authority_env.session_doc["exit_legs"] = {"short_tp": leg}
    preview = _preview_short(price="0.04400")
    out = apply_authoritative_initial_short_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("skipped") == "initial_tp_amend_in_flight"
    assert preview["strategy"]["initial_short_tp_price"] == "0.04400"