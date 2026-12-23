"""SHORT P1C — TG55 bind_manual_override_meta mirrors short_tp on confirmed amend path."""

from __future__ import annotations

from research_charts.hlm_live_real_exit_lifecycle_v1 import bind_manual_override_meta
pytest_plugins = ["research_charts.tests.test_hlm_real_initial_long_tp_lifecycle_v1"]
from research_charts.hlm_live_real_exit_lifecycle_v1 import bind_manual_override_meta
from research_charts.hlm_live_real_store_v1 import load_real_session, resolve_real_exec_dir, save_real_session

_SYM = "DOGEUSDT"
_LIVE = "hlm-short-p1c-live"
_OVR = "0.04390"


def _short_primary_doc() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "primary_side": "short",
        "trade_generation": 55,
        "real_session_active": True,
        "exit_legs": {
            "short_tp": {
                "leg": "short_tp",
                "confirmed_price": "0.04400",
                "exchange_confirmed_price": "0.04400",
                "confirmation_status": "exchange_confirmed",
            },
        },
        "confirmed_position_snapshot": {"position_revision": "rev-1", "trade_generation": 55},
    }


def test_bind_manual_override_meta_mirrors_short_tp_exit_leg(init_env):
    doc = _short_primary_doc()
    bind_manual_override_meta(doc, leg="short_tp", price=_OVR)
    row = doc["exit_legs"]["short_tp"]
    assert row["exchange_confirmed_price"] == _OVR
    assert row["confirmation_status"] == "exchange_confirmed"


def test_tg55_short_operator_persist_updates_confirmed_on_stale_rest(init_env, monkeypatch):
    from research_charts.hlm_live_initial_long_tp_operator_amend_v1 import (
        _persist_operator_initial_primary_tp_session,
    )

    root = resolve_real_exec_dir()
    save_real_session(_short_primary_doc(), root=root)
    out = _persist_operator_initial_primary_tp_session(
        _SYM,
        _LIVE,
        exit_leg_key="short_tp",
        leg_row={"confirmation_status": "exchange_confirmed", "exchange_confirmed_price": _OVR},
        applied_exit_revision=None,
        confirmed_price=_OVR,
        exec_root=root,
    )
    assert out.get("ok")
    after = load_real_session(_SYM, _LIVE, root=root) or {}
    assert after["exit_legs"]["short_tp"]["confirmed_price"] == _OVR