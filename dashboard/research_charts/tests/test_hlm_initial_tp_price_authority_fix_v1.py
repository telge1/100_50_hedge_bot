"""INITIAL_TP_PRICE_AUTHORITY_FIX — exchange leg authority without W4 chart coupling."""

from __future__ import annotations

import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_exit_phase_v1 import load_exit_state, persist_initial_long_tp
from research_charts.hlm_live_initial_long_tp_authority_v1 import (
    apply_authoritative_initial_long_tp_to_preview,
)
from research_charts.hlm_live_preview_sync_v1 import sync_initial_long_tp_strategy_from_chart
from research_charts.hlm_live_real_exit_leg_v1 import build_exit_leg_record, leg_is_exchange_confirmed
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import (
    InitialTpTransportOM,
    _executor,
    _ledger,
    _preview,
    _session,
    init_env,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-test-live"
_SETUP = "hlm-test"
_TG = 3
_CONFIRMED = "0.04732"
_STALE_CHART = "0.04753"
_NEW = "0.04760"


def _preview_real(*, tg: int = _TG, price: str = _STALE_CHART, revision: int = 12) -> dict:
    p = _preview()
    p["trade_generation"] = tg
    p["revision"] = revision
    p["strategy"] = {"initial_long_tp_price": price, "exit_phase": "initial"}
    return p


def _confirmed_leg(session: dict, price: str, *, executor: InitialTpTransportOM) -> dict:
    om = executor
    om._long_tp = price
    submit = {"ok": True, "exchange_success": True, "confirm": {"ok": True}}
    prep = {"body": {"takeProfit": price}}
    return build_exit_leg_record(
        leg="long_tp",
        symbol=_SYM,
        session_doc=session,
        prep=prep,
        submit=submit,
        existing=None,
        want_price=price,
        executor=_executor(om),
    )


def _in_flight_leg(session: dict, *, confirmed: str, requested: str) -> dict:
    existing = _confirmed_leg(session, confirmed, executor=InitialTpTransportOM())
    existing["rest_confirmed_trigger_price"] = confirmed
    submit = {"ok": True, "exchange_success": True}
    prep = {"body": {"takeProfit": requested}}
    leg = build_exit_leg_record(
        leg="long_tp",
        symbol=_SYM,
        session_doc=session,
        prep=prep,
        submit=submit,
        existing=existing,
        want_price=requested,
        executor=None,
    )
    leg["rest_confirmed_trigger_price"] = confirmed
    return leg


@pytest.fixture()
def authority_env(init_env, monkeypatch, tmp_path):
    ledger = _ledger()
    session_doc = _session(
        ledger,
        trade_generation=_TG,
        exit_legs={},
    )
    ws = SimpleNamespace(drawings=MagicMock())
    save_preview_calls: list = []
    persist_calls: list = []

    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1._load_real_session_for_preview",
        lambda preview, **k: dict(session_doc),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1.resolve_initial_long_tp_from_chart",
        lambda *a, **k: {"ok": True, "price": _STALE_CHART, "drawing_id": "d-stale"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("chart sync must not run")),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.save_preview",
        lambda doc, **k: save_preview_calls.append(dict(doc)),
    )
    _real_persist = persist_initial_long_tp

    def _track_persist(**kw):
        persist_calls.append(kw)
        return _real_persist(**kw)

    monkeypatch.setattr(
        "research_charts.hlm_exit_phase_v1.persist_initial_long_tp",
        _track_persist,
    )
    yield SimpleNamespace(
        ws=ws,
        session_doc=session_doc,
        ledger=ledger,
        save_preview_calls=save_preview_calls,
        persist_calls=persist_calls,
    )


def test_tg42_stale_chart_does_not_override_confirmed_exchange_leg(authority_env):
    om = InitialTpTransportOM()
    om._long_tp = _CONFIRMED
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(authority_env.session_doc, _CONFIRMED, executor=om),
    }
    preview = _preview_real(price=_STALE_CHART)
    out = apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("authority") == "exchange_leg"
    assert preview["strategy"]["initial_long_tp_price"] == _CONFIRMED
    assert authority_env.save_preview_calls == []


def test_no_chart_write_on_exchange_authority(authority_env):
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(authority_env.session_doc, _CONFIRMED, executor=InitialTpTransportOM()),
    }
    preview = _preview_real(price=_STALE_CHART)
    apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert authority_env.save_preview_calls == []


def test_exit_state_only_corrected_when_preview_matches_exchange_leg(authority_env):
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_NEW))
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(authority_env.session_doc, _CONFIRMED, executor=InitialTpTransportOM()),
    }
    preview = _preview_real(price=_CONFIRMED, revision=15)
    authority_env.persist_calls.clear()
    out = apply_authoritative_initial_long_tp_to_preview(
        authority_env.ws, preview, symbol=_SYM, persist_exit_state=True
    )
    assert out.get("exit_state_only_alignment") is True
    assert out.get("preview_updated") is False
    state = load_exit_state(_SETUP, symbol=_SYM)
    assert state is not None
    from research_charts.hlm_live_initial_long_tp_authority_v1 import _tp_prices_equal

    assert _tp_prices_equal(_SYM, state.initial_long_tp_price, _CONFIRMED)
    assert preview["strategy"]["initial_long_tp_price"] == _CONFIRMED
    assert preview["revision"] == 15
    assert len(authority_env.persist_calls) == 1
    assert authority_env.save_preview_calls == []

    authority_env.persist_calls.clear()
    for _ in range(2):
        again = apply_authoritative_initial_long_tp_to_preview(
            authority_env.ws, preview, symbol=_SYM, persist_exit_state=True
        )
        assert again.get("skipped") == "already_aligned"
    assert authority_env.persist_calls == []
    assert authority_env.save_preview_calls == []


def test_repeated_finalize_poll_no_extra_persist_when_aligned(authority_env, monkeypatch):
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_CONFIRMED))
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(authority_env.session_doc, _CONFIRMED, executor=InitialTpTransportOM()),
    }
    preview = _preview_real(price=_CONFIRMED, revision=12)
    authority_env.persist_calls.clear()
    for _ in range(3):
        out = apply_authoritative_initial_long_tp_to_preview(
            authority_env.ws, preview, symbol=_SYM, persist_exit_state=True
        )
        assert out.get("skipped") == "already_aligned"
    assert preview["revision"] == 12
    assert authority_env.persist_calls == []
    assert authority_env.save_preview_calls == []


def test_missing_drawing_id_exchange_path_ok_without_chart_dependency(authority_env):
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(authority_env.session_doc, _CONFIRMED, executor=InitialTpTransportOM()),
    }
    preview = _preview_real(price=_STALE_CHART)
    if "chart_line_unified" in preview:
        del preview["chart_line_unified"]
    out = sync_initial_long_tp_strategy_from_chart(authority_env.ws, preview, symbol=_SYM)
    assert out.get("ok") is True
    assert out.get("authority") == "exchange_leg"
    assert out.get("error") != "no_drawing_id"


def test_in_flight_leg_from_build_exit_leg_record_retains_prior_confirm(authority_env):
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _in_flight_leg(
            authority_env.session_doc, confirmed=_CONFIRMED, requested=_STALE_CHART
        ),
    }
    leg = authority_env.session_doc["exit_legs"]["long_tp"]
    assert leg.get("confirmation_status") in ("api_ack_pending_rest", "api_ack_only")
    assert not leg_is_exchange_confirmed(leg)
    preview = _preview_real(price=_STALE_CHART)
    out = apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("authority") == "exchange_leg"
    assert preview["strategy"]["initial_long_tp_price"] == _CONFIRMED


def test_rejected_amend_keeps_confirmed_strategy_price(authority_env):
    leg = _confirmed_leg(authority_env.session_doc, _CONFIRMED, executor=InitialTpTransportOM())
    leg["confirmation_status"] = "exchange_confirmed"
    authority_env.session_doc["exit_legs"] = {"long_tp": leg}
    preview = _preview_real(price=_STALE_CHART)
    apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert preview["strategy"]["initial_long_tp_price"] == _CONFIRMED


def test_successful_amend_adopts_new_confirmed_exchange_price(authority_env):
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(authority_env.session_doc, _NEW, executor=InitialTpTransportOM()),
    }
    preview = _preview_real(price=_CONFIRMED)
    apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    from research_charts.hlm_live_initial_long_tp_authority_v1 import _tp_prices_equal

    assert _tp_prices_equal(_SYM, preview["strategy"]["initial_long_tp_price"], _NEW)


def test_trade_generation_mismatch_skips_without_mutation(authority_env):
    authority_env.session_doc["trade_generation"] = 43
    authority_env.session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(
            {**authority_env.session_doc, "trade_generation": 43},
            "0.04000",
            executor=InitialTpTransportOM(),
        ),
    }
    preview = _preview_real(tg=42, price=_STALE_CHART)
    out = apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("skipped") == "trade_generation_mismatch"
    assert preview["strategy"]["initial_long_tp_price"] == _STALE_CHART


def test_pre_real_first_placement_uses_chart_authority(init_env, monkeypatch):
    ledger = _ledger()
    session_doc = _session(ledger, real_session_active=False, trade_generation=_TG, exit_legs={})
    ws = SimpleNamespace()
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "hedge_setup_id": _SETUP,
        "strategy": {},
    }
    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1._load_real_session_for_preview",
        lambda *a, **k: dict(session_doc),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1.resolve_initial_long_tp_from_chart",
        lambda *a, **k: {"ok": True, "price": "0.04800", "drawing_id": "d-pre"},
    )
    out = apply_authoritative_initial_long_tp_to_preview(ws, preview, symbol=_SYM, persist_exit_state=False)
    assert out.get("authority") == "chart"
    assert preview["strategy"]["initial_long_tp_price"] == "0.04800"


def test_dynamic_be_armed_skips_authority(authority_env):
    authority_env.session_doc["dynamic_exits_armed"] = True
    preview = _preview_real()
    preview["dynamic_exits_armed"] = True
    out = apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("skipped") == "dynamic_exits_armed"


def test_flat_inactive_session_chart_path_unchanged(init_env, monkeypatch):
    ledger = _ledger(long="0", short="0")
    session_doc = _session(ledger, real_session_active=False, trade_generation=_TG)
    session_doc["exit_legs"] = {
        "long_tp": _confirmed_leg(session_doc, _CONFIRMED, executor=InitialTpTransportOM()),
    }
    preview = _preview_real(price="0.04810")
    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1._load_real_session_for_preview",
        lambda *a, **k: dict(session_doc),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_authority_v1.resolve_initial_long_tp_from_chart",
        lambda *a, **k: {"ok": True, "price": "0.04810", "drawing_id": "d1"},
    )
    out = apply_authoritative_initial_long_tp_to_preview(
        SimpleNamespace(), preview, symbol=_SYM, persist_exit_state=False
    )
    assert out.get("authority") == "chart"


def test_ownership_retired_skips_without_error(authority_env):
    authority_env.session_doc["dynamic_exits_armed"] = False
    authority_env.session_doc["exit_legs"] = {
        "long_tp": {
            "confirmation_status": "exchange_confirmed",
            "exchange_confirmed_price": _CONFIRMED,
            "confirmed_price": _CONFIRMED,
            "exit_phase_owner": "dynamic",
            "trade_generation": _TG,
        }
    }
    preview = _preview_real(price=_STALE_CHART)
    out = apply_authoritative_initial_long_tp_to_preview(authority_env.ws, preview, symbol=_SYM)
    assert out.get("skipped") == "ownership_retired"