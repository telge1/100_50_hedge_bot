"""UI-2A — confirmed exit_legs must survive applied_exit_revision persistence.

Isolated tmp_path only. No exchange transport. No production user_data writes.
"""

from __future__ import annotations

import inspect
import json
import re
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays
from research_charts.hlm_live_real_be_exit_overlay_v1 import (
    append_real_be_exit_overlays,
    confirmed_exit_price,
)
from research_charts.hlm_live_real_exit_leg_v1 import leg_is_exchange_confirmed
from research_charts.hlm_live_real_store_v1 import (
    load_real_session,
    persist_real_session_patch,
    save_real_session,
)
from research_charts.hlm_live_real_worker_bridge_v1 import _persist_exit_legs
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_SETUP = "hlm-dogeusdt-ui2a"
_LIVE = f"{_SETUP}-live"
_REV_1 = "exit-rev-ui2a-fill-1"
_REV_2 = "exit-rev-ui2a-fill-2"

_LONG_TP_1 = "0.04860"
_SHORT_SL_1 = "0.04858"
_LONG_TP_2 = "0.04872"
_SHORT_SL_2 = "0.04870"

_WIPE_PATTERN = re.compile(
    r"_persist_exit_legs\([^)]*\)\s*"
    r"if sess_doc\.get\([\"']applied_exit_revision[\"']\):\s*"
    r"try:\s*"
    r"persist_real_session_patch\(sym, live_setup_id, sess_doc\)",
    re.MULTILINE,
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_DEV_SIM_MODE", "1")
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path().write_text(json.dumps({_SYM: _SETUP}), encoding="utf-8")
    yield {"root": tmp_path}


def _confirmed_leg(price: str, *, position_idx: int) -> dict:
    return {
        "confirmed_price": price,
        "exchange_confirmed_price": price,
        "confirmation_status": "exchange_confirmed",
        "ws_confirmed": True,
        "position_idx": position_idx,
    }


def _session(
    *,
    exit_legs: dict | None = None,
    applied_exit_revision: str | None = None,
    dynamic_exits_armed: bool = True,
    short_qty: str = "250",
    fill_count: int = 9,
) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 16,
        "real_session_active": True,
        "dynamic_exits_armed": dynamic_exits_armed,
        "applied_exit_revision": applied_exit_revision,
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "trade_generation": 16,
            "long_qty": "500",
            "short_qty": short_qty,
            "long_avg": "0.04842",
            "short_avg": "0.04842",
            "fees_paid": "0.02000351",
            "realized_gross_pnl": "0",
            "funding_net": "0",
            "ledger_revision": "ui2a-ledger-rev",
            "position_revision": "ui2a-pos-rev",
            "fill_count": fill_count,
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_cum_filled_qty": short_qty,
            "hedge_state": "HEDGE_FILLED" if Decimal(short_qty) > 0 else "IDLE",
        },
        "exit_legs": dict(exit_legs or {}),
        "order_map": {"keep": {"order_id": "preserved"}},
    }


def _stale_worker_sess_doc(*, applied_exit_revision: str, dynamic_exits_armed: bool = True) -> dict:
    """In-memory session as loaded before _persist_exit_legs (empty legs)."""
    return _session(
        exit_legs={},
        applied_exit_revision=applied_exit_revision,
        dynamic_exits_armed=dynamic_exits_armed,
    )


def _assert_confirmed_pair(doc: dict, *, long_tp: str, short_sl: str, revision: str) -> None:
    legs = doc.get("exit_legs") or {}
    assert leg_is_exchange_confirmed(legs.get("long_tp"))
    assert leg_is_exchange_confirmed(legs.get("short_sl"))
    assert Decimal(str(legs["long_tp"]["exchange_confirmed_price"])) == Decimal(long_tp)
    assert Decimal(str(legs["short_sl"]["exchange_confirmed_price"])) == Decimal(short_sl)
    assert confirmed_exit_price(doc, "long_tp") == long_tp
    assert confirmed_exit_price(doc, "short_sl") == short_sl
    assert doc.get("applied_exit_revision") == revision
    assert (doc.get("order_map") or {}).get("keep", {}).get("order_id") == "preserved"


def _overlay_kinds(overlays: list[dict]) -> dict:
    return {(o.get("metadata") or {}).get("hlm_exit_kind"): o for o in overlays}


def _assert_chart_overlays(overlays: list[dict], *, long_tp: str, short_sl: str) -> None:
    kinds = _overlay_kinds(overlays)
    assert kinds["long_tp"]["price"] == pytest.approx(float(long_tp))
    assert kinds["short_sl"]["price"] == pytest.approx(float(short_sl))
    assert kinds["long_tp"]["metadata"]["draggable"] is True
    assert kinds["short_sl"]["metadata"]["draggable"] is True
    assert kinds["long_tp"]["id"] == overlay_id(_SETUP, "long_tp")
    assert kinds["short_sl"]["id"] == overlay_id(_SETUP, "short_sl")
    assert kinds["combined_be"]["metadata"]["draggable"] is False


def test_full_session_document_patch_wipes_confirmed_exit_legs(env):
    """Reproduce the confirmed worker-bridge overwrite (pre-correction mechanism)."""
    save_real_session(_session(exit_legs={}, applied_exit_revision=None))
    confirmed = {
        "long_tp": _confirmed_leg(_LONG_TP_1, position_idx=1),
        "short_sl": _confirmed_leg(_SHORT_SL_1, position_idx=2),
    }
    _persist_exit_legs(_SYM, _LIVE, confirmed)
    after_legs = load_real_session(_SYM, _LIVE) or {}
    assert leg_is_exchange_confirmed((after_legs.get("exit_legs") or {}).get("long_tp"))
    assert leg_is_exchange_confirmed((after_legs.get("exit_legs") or {}).get("short_sl"))

    stale = _stale_worker_sess_doc(applied_exit_revision=_REV_1)
    persist_real_session_patch(_SYM, _LIVE, stale)

    wiped = load_real_session(_SYM, _LIVE) or {}
    assert (wiped.get("exit_legs") or {}) == {}
    assert confirmed_exit_price(wiped, "long_tp") is None
    assert confirmed_exit_price(wiped, "short_sl") is None
    assert wiped.get("applied_exit_revision") == _REV_1


def test_scoped_persist_preserves_confirmed_long_tp_and_short_sl(env):
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _persist_exit_legs_and_applied_revision,
    )

    save_real_session(_session(exit_legs={}, applied_exit_revision=None))
    confirmed = {
        "long_tp": _confirmed_leg(_LONG_TP_1, position_idx=1),
        "short_sl": _confirmed_leg(_SHORT_SL_1, position_idx=2),
    }
    stale = _stale_worker_sess_doc(applied_exit_revision=_REV_1)
    _persist_exit_legs_and_applied_revision(
        _SYM, _LIVE, session_doc=stale, legs=confirmed
    )
    loaded = load_real_session(_SYM, _LIVE) or {}
    _assert_confirmed_pair(loaded, long_tp=_LONG_TP_1, short_sl=_SHORT_SL_1, revision=_REV_1)


def test_initial_tp_path_preserves_confirmed_long_tp(env):
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _persist_exit_legs_and_applied_revision,
    )

    save_real_session(
        _session(
            exit_legs={},
            applied_exit_revision=None,
            dynamic_exits_armed=False,
            short_qty="0",
            fill_count=1,
        )
    )
    legs_init = {"long_tp": _confirmed_leg(_LONG_TP_1, position_idx=1)}
    stale = _stale_worker_sess_doc(applied_exit_revision=_REV_1, dynamic_exits_armed=False)
    stale["confirmed_position_snapshot"]["short_qty"] = "0"
    stale["hedge_lifecycle_p1hfg"]["hedge_cum_filled_qty"] = "0"
    stale["dynamic_exits_armed"] = False
    _persist_exit_legs_and_applied_revision(
        _SYM, _LIVE, session_doc=stale, legs=legs_init
    )
    loaded = load_real_session(_SYM, _LIVE) or {}
    legs = loaded.get("exit_legs") or {}
    assert leg_is_exchange_confirmed(legs.get("long_tp"))
    assert confirmed_exit_price(loaded, "long_tp") == _LONG_TP_1
    assert loaded.get("applied_exit_revision") == _REV_1
    assert "short_sl" not in legs


def test_subsequent_fill_updates_both_confirmed_exit_prices(env):
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _persist_exit_legs_and_applied_revision,
    )

    save_real_session(_session(exit_legs={}, applied_exit_revision=None))
    first = {
        "long_tp": _confirmed_leg(_LONG_TP_1, position_idx=1),
        "short_sl": _confirmed_leg(_SHORT_SL_1, position_idx=2),
    }
    _persist_exit_legs_and_applied_revision(
        _SYM,
        _LIVE,
        session_doc=_stale_worker_sess_doc(applied_exit_revision=_REV_1),
        legs=first,
    )
    second = {
        "long_tp": _confirmed_leg(_LONG_TP_2, position_idx=1),
        "short_sl": _confirmed_leg(_SHORT_SL_2, position_idx=2),
    }
    _persist_exit_legs_and_applied_revision(
        _SYM,
        _LIVE,
        session_doc=_stale_worker_sess_doc(applied_exit_revision=_REV_2),
        legs=second,
    )
    loaded = load_real_session(_SYM, _LIVE) or {}
    _assert_confirmed_pair(loaded, long_tp=_LONG_TP_2, short_sl=_SHORT_SL_2, revision=_REV_2)


def test_revision_only_persist_does_not_wipe_existing_confirmed_legs(env):
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _persist_exit_legs_and_applied_revision,
    )

    save_real_session(
        _session(
            exit_legs={
                "long_tp": _confirmed_leg(_LONG_TP_1, position_idx=1),
                "short_sl": _confirmed_leg(_SHORT_SL_1, position_idx=2),
            },
            applied_exit_revision=_REV_1,
        )
    )
    _persist_exit_legs_and_applied_revision(
        _SYM,
        _LIVE,
        session_doc=_stale_worker_sess_doc(applied_exit_revision=_REV_2),
    )
    loaded = load_real_session(_SYM, _LIVE) or {}
    _assert_confirmed_pair(loaded, long_tp=_LONG_TP_1, short_sl=_SHORT_SL_1, revision=_REV_2)


def test_both_existing_chart_overlays_receive_persisted_prices(env, monkeypatch):
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _persist_exit_legs_and_applied_revision,
    )

    save_real_session(_session(exit_legs={}, applied_exit_revision=None))
    confirmed = {
        "long_tp": _confirmed_leg(_LONG_TP_1, position_idx=1),
        "short_sl": _confirmed_leg(_SHORT_SL_1, position_idx=2),
    }
    _persist_exit_legs_and_applied_revision(
        _SYM,
        _LIVE,
        session_doc=_stale_worker_sess_doc(applied_exit_revision=_REV_1),
        legs=confirmed,
    )
    loaded = load_real_session(_SYM, _LIVE) or {}
    be_overlays = append_real_be_exit_overlays(
        [], symbol=_SYM, setup_id=_LIVE, session=loaded
    )
    _assert_chart_overlays(be_overlays, long_tp=_LONG_TP_1, short_sl=_SHORT_SL_1)

    monkeypatch.setattr(
        "research_charts.hlm_hedge_service_v1.hlm_status",
        lambda *a, **k: {"hedge_setup_id": _SETUP, "symbol": _SYM, "mode": "REAL_ACTIVE"},
    )
    ws = SimpleNamespace(symbol=_SYM, snapshot=lambda: {"overlays": []})
    composed = append_hlm_exit_overlays([], _SYM, ws)
    _assert_chart_overlays(composed, long_tp=_LONG_TP_1, short_sl=_SHORT_SL_1)


def test_subsequent_fill_overlays_use_updated_prices(env, monkeypatch):
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _persist_exit_legs_and_applied_revision,
    )

    save_real_session(_session(exit_legs={}, applied_exit_revision=None))
    _persist_exit_legs_and_applied_revision(
        _SYM,
        _LIVE,
        session_doc=_stale_worker_sess_doc(applied_exit_revision=_REV_1),
        legs={
            "long_tp": _confirmed_leg(_LONG_TP_1, position_idx=1),
            "short_sl": _confirmed_leg(_SHORT_SL_1, position_idx=2),
        },
    )
    _persist_exit_legs_and_applied_revision(
        _SYM,
        _LIVE,
        session_doc=_stale_worker_sess_doc(applied_exit_revision=_REV_2),
        legs={
            "long_tp": _confirmed_leg(_LONG_TP_2, position_idx=1),
            "short_sl": _confirmed_leg(_SHORT_SL_2, position_idx=2),
        },
    )
    loaded = load_real_session(_SYM, _LIVE) or {}
    monkeypatch.setattr(
        "research_charts.hlm_hedge_service_v1.hlm_status",
        lambda *a, **k: {"hedge_setup_id": _SETUP, "symbol": _SYM, "mode": "REAL_ACTIVE"},
    )
    composed = append_hlm_exit_overlays(
        [], _SYM, SimpleNamespace(symbol=_SYM, snapshot=lambda: {"overlays": []})
    )
    _assert_chart_overlays(composed, long_tp=_LONG_TP_2, short_sl=_SHORT_SL_2)
    kinds = _overlay_kinds(append_real_be_exit_overlays([], symbol=_SYM, setup_id=_LIVE, session=loaded))
    assert kinds["long_tp"]["metadata"]["draggable"] is True
    assert kinds["short_sl"]["metadata"]["draggable"] is True


def test_scoped_persist_does_not_write_full_session_or_exchange(env):
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _persist_exit_legs_and_applied_revision,
    )

    save_real_session(_session(exit_legs={}, applied_exit_revision=None))
    captured: list[dict] = []

    def _capture(symbol, live_setup_id, patch, **kwargs):
        captured.append(dict(patch))
        return persist_real_session_patch(symbol, live_setup_id, patch, **kwargs)

    src = inspect.getsource(_persist_exit_legs_and_applied_revision)
    assert "executor" not in src
    assert "sync_dynamic_exits_to_real_exchange" not in src
    assert "submit_" not in src

    with patch(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        side_effect=_capture,
    ):
        _persist_exit_legs_and_applied_revision(
            _SYM,
            _LIVE,
            session_doc=_stale_worker_sess_doc(applied_exit_revision=_REV_1),
            legs={
                "long_tp": _confirmed_leg(_LONG_TP_1, position_idx=1),
                "short_sl": _confirmed_leg(_SHORT_SL_1, position_idx=2),
            },
        )
    assert captured
    for patch_body in captured:
        assert set(patch_body.keys()) <= {"exit_legs", "applied_exit_revision"}
        assert "order_map" not in patch_body
        assert "confirmed_position_snapshot" not in patch_body


def test_worker_bridge_initial_tp_and_dynamic_be_sites_use_scoped_helper():
    src = Path(
        "dashboard/research_charts/hlm_live_real_worker_bridge_v1.py"
    )
    if not src.is_file():
        src = Path(__file__).resolve().parents[1] / "hlm_live_real_worker_bridge_v1.py"
    text = src.read_text(encoding="utf-8")
    assert text.count("_persist_exit_legs_and_applied_revision(") >= 2
    assert _WIPE_PATTERN.search(text) is None
