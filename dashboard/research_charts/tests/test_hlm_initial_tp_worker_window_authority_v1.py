"""INITIAL_TP worker race — drag persist order vs worker price authority (variant-independent)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_exit_phase_v1 import load_exit_state, persist_initial_long_tp
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
from research_charts.hlm_live_preview_sync_v1 import apply_initial_long_tp_drag_to_preview
from research_charts.hlm_live_real_initial_tp_authorization_v1 import (
    initial_long_tp_worker_writes_authorized,
)
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1 import (
    InitialTpTransportOM,
    _executor,
    _ledger,
    _preview,
    _session,
    init_env,
)
from research_charts.tests.test_hlm_tg20_initial_long_tp_operator_amend_v1 import (
    RejectTpTransportOM,
    _operator_amend,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-test-live"
_SETUP = "hlm-test"
_CONFIRMED = "0.04732"
_NEW = "0.04760"
_DRAW = "d-init-tp-wrace"


def _worker_auth(*, session: dict, preview: dict, setup_id: str = _SETUP) -> dict:
    ledger = _ledger()
    return initial_long_tp_worker_writes_authorized(
        session_doc=session,
        symbol=_SYM,
        live_setup_id=_LIVE,
        accounting=ledger,
        open_orders=None,
        open_orders_snapshot_ok=True,
        preview=preview,
        setup_id=setup_id,
    )


def test_repro_unconfirmed_drag_default_persist_polluted_exit_state(init_env):
    """Pre-fix defect: default apply persisted preview price into exit-state before confirm."""
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_CONFIRMED))
    preview = _preview()
    preview["strategy"] = {"initial_long_tp_price": _NEW, "exit_phase": "initial"}
    apply_initial_long_tp_drag_to_preview(
        preview,
        price_exchange=Decimal(_NEW),
        price_raw=Decimal(_NEW),
        persist_exit_state=True,
    )
    st = load_exit_state(_SETUP, symbol=_SYM)
    assert st is not None and st.initial_long_tp_price == Decimal(_NEW)


def test_real_drag_skips_exit_persist_preview_and_worker_stay_confirmed(init_env, monkeypatch, tmp_path):
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_CONFIRMED))
    ledger = _ledger()
    legs = {
        "long_tp": {
            "exchange_confirmed_price": _CONFIRMED,
            "confirmation_status": "exchange_confirmed",
            "exit_phase_owner": "initial",
        }
    }
    session = _session(ledger, exit_legs=legs)
    save_real_session(session)
    preview = _preview()
    preview["strategy"] = {"initial_long_tp_price": _CONFIRMED, "exit_phase": "initial"}
    preview["revision"] = 1

    apply_initial_long_tp_drag_to_preview(
        preview,
        price_exchange=Decimal(_NEW),
        price_raw=Decimal(_NEW),
        persist_exit_state=False,
    )
    assert preview["strategy"]["initial_long_tp_price"] == _NEW
    st = load_exit_state(_SETUP, symbol=_SYM)
    assert st is not None and st.initial_long_tp_price == Decimal(_CONFIRMED)

    preview["strategy"]["initial_long_tp_price"] = _NEW
    auth = _worker_auth(session=session, preview=preview)
    assert auth.get("authorized")
    assert auth.get("initial_long_tp_price") == _CONFIRMED


def test_prepare_drag_still_persists_exit_state(init_env):
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_CONFIRMED))
    preview = _preview()
    preview["live_setup_id"] = ""
    preview["hedge_setup_id"] = _SETUP
    apply_initial_long_tp_drag_to_preview(
        preview,
        price_exchange=Decimal(_NEW),
        price_raw=Decimal(_NEW),
        persist_exit_state=True,
    )
    st = load_exit_state(_SETUP, symbol=_SYM)
    assert st is not None and st.initial_long_tp_price == Decimal(_NEW)


def test_reject_amend_after_real_drag_exit_unchanged_without_finalize(init_env, monkeypatch):
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_CONFIRMED))
    ledger = _ledger()
    legs = {
        "long_tp": {
            "exchange_confirmed_price": _CONFIRMED,
            "confirmation_status": "exchange_confirmed",
            "exit_phase_owner": "initial",
        }
    }
    session = _session(ledger, exit_legs=legs, applied_exit_revision="rev0")
    preview = _preview()
    preview["strategy"] = {"initial_long_tp_price": _NEW, "exit_phase": "initial"}
    apply_initial_long_tp_drag_to_preview(
        preview,
        price_exchange=Decimal(_NEW),
        price_raw=Decimal(_NEW),
        persist_exit_state=False,
    )
    om = RejectTpTransportOM()
    out = _operator_amend(session=session, preview=preview, price=_NEW, om=om)
    assert not out.get("ok")
    st = load_exit_state(_SETUP, symbol=_SYM)
    assert st is not None and st.initial_long_tp_price == Decimal(_CONFIRMED)
    auth = _worker_auth(session=session, preview=preview)
    assert auth.get("initial_long_tp_price") == _CONFIRMED


def test_success_amend_persists_confirmed_via_operator_path(init_env):
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_CONFIRMED))
    ledger = _ledger()
    session = _session(ledger)
    preview = _preview()
    preview["strategy"] = {"initial_long_tp_price": _NEW, "exit_phase": "initial"}
    apply_initial_long_tp_drag_to_preview(
        preview,
        price_exchange=Decimal(_NEW),
        price_raw=Decimal(_NEW),
        persist_exit_state=False,
    )
    om = InitialTpTransportOM()
    out = _operator_amend(session=session, preview=preview, price=_NEW, om=om)
    assert out.get("ok")
    st = load_exit_state(_SETUP, symbol=_SYM)
    assert st is not None and st.initial_long_tp_price == Decimal(_NEW)


def test_lock_reject_operator_amend_no_exit_state_adoption(init_env):
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_CONFIRMED))
    ledger = _ledger()
    legs = {
        "long_tp": {
            "requested_normalized_price": _NEW,
            "confirmation_status": "api_ack_pending_rest",
            "exit_phase_owner": "initial",
        }
    }
    session = _session(ledger, exit_legs=legs)
    preview = _preview()
    preview["strategy"] = {"initial_long_tp_price": _NEW, "exit_phase": "initial"}
    apply_initial_long_tp_drag_to_preview(
        preview,
        price_exchange=Decimal(_NEW),
        price_raw=Decimal(_NEW),
        persist_exit_state=False,
    )
    om = InitialTpTransportOM()
    out = _operator_amend(session=session, preview=preview, price=_NEW, om=om)
    assert not out.get("ok")
    assert len(om.trading_stop_posts) == 0
    st = load_exit_state(_SETUP, symbol=_SYM)
    assert st is not None and st.initial_long_tp_price == Decimal(_CONFIRMED)


def test_real_preview_drag_operator_path_skips_pre_confirm_exit_persist(
    init_env, monkeypatch, tmp_path
):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "drag")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    persist_initial_long_tp(hedge_setup_id=_SETUP, symbol=_SYM, price=Decimal(_CONFIRMED))
    ledger = _ledger()
    sess_doc = _session(
        ledger,
        exit_legs={
            "long_tp": {
                "exchange_confirmed_price": _CONFIRMED,
                "confirmation_status": "exchange_confirmed",
            }
        },
    )
    preview = _preview()
    preview["revision"] = 1
    preview["strategy"] = {"initial_long_tp_price": _CONFIRMED, "exit_phase": "initial"}

    persist_calls: list = []
    _real_persist = persist_initial_long_tp

    def _track_persist(**kw):
        persist_calls.append(kw)
        return _real_persist(**kw)

    monkeypatch.setattr("research_charts.hlm_exit_phase_v1.persist_initial_long_tp", _track_persist)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda sym, sid: sym == _SYM and sid == _LIVE,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda *a, **k: dict(sess_doc),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_initial_long_tp_operator_amend_v1.execute_initial_long_tp_operator_amend",
        lambda **kw: {
            "ok": True,
            "actual_exchange_writes": 1,
            "adapter": "initial_long_tp_operator",
            "projection_ok": True,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        lambda *a, **k: True,
    )
    ws = SimpleNamespace(drawings=MagicMock())
    ws.drawings.get_drawing = lambda _id: SimpleNamespace(
        metadata={"hedge_action": "initial_long_tp", "trigger_direction": "up", "confirmed_price": _CONFIRMED}
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.resolve_preview_drag_target",
        lambda session, prev, body: {
            "kind": "initial_long_tp",
            "sim_drawing_id": _DRAW,
            "hedge_action": "initial_long_tp",
            "trigger_direction": "up",
            "confirmed_price": _CONFIRMED,
        },
    )

    out = preview_drag_update_price(
        ws,
        preview,
        {"sim_drawing_id": _DRAW, "trigger_price": _NEW, "symbol": _SYM, "revision": 1},
        preview_root=iso["preview"],
    )
    assert out.get("ok") is True
    assert not any(Decimal(str(c["price"])) == Decimal(_NEW) for c in persist_calls)
    st = load_exit_state(_SETUP, symbol=_SYM)
    assert st is not None and st.initial_long_tp_price == Decimal(_CONFIRMED)


def test_worker_preview_fallback_only_when_exit_state_missing(init_env):
    """Without exit-state, worker reads preview; with exit-state, confirmed exit wins over preview."""
    setup_alt = "hlm-worker-fallback"
    ledger = _ledger()
    session = _session(ledger)
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "hedge_setup_id": setup_alt,
        "strategy": {"initial_long_tp_price": _NEW, "exit_phase": "initial"},
    }
    auth_no_exit = _worker_auth(session=session, preview=preview, setup_id=setup_alt)
    assert auth_no_exit.get("initial_long_tp_price") == _NEW

    persist_initial_long_tp(hedge_setup_id=setup_alt, symbol=_SYM, price=Decimal(_CONFIRMED))
    auth_with_exit = _worker_auth(session=session, preview=preview, setup_id=setup_alt)
    assert auth_with_exit.get("initial_long_tp_price") == _CONFIRMED