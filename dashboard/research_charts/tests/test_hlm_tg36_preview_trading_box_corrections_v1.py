"""TG36 — T1 trading box order-map pick (retained) and outstanding R1 revision-loss reproductions."""

from __future__ import annotations

import threading

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_FILLED, TP_ACTIVE
from research_charts.hlm_hedge_overlay_exclusivity_v1 import sim_hline_suppressed_for_canonical_real
from research_charts.hlm_live_store_v1 import load_preview, save_preview
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trading_box_v2_authority_v1 import build_trading_box_v2_authoritative

_SYM = "DOGEUSDT"
_SID = "hlm-tg36-fix-live"


def _preview() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "preview_id": "hlm-prev-tg36",
        "revision": 1,
        "action_lines": [
            {
                "live_line_ref": "ll-tp",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04700",
            }
        ],
    }


@pytest.fixture
def tg36_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "tg36")
    yield paths


def test_outstanding_worker_blind_save_preview_regresses_revision(tg36_env) -> None:
    """167a86cc baseline: worker tick save_preview has no revision merge — defect documented, not fixed."""
    root = tg36_env["preview"]
    on_disk = {
        **_preview(),
        "revision": 9,
        "action_lines": [{"live_line_ref": "ll-a", "hedge_action": "hedge_open_50", "trigger_price_exchange": "0.05"}],
    }
    save_preview(on_disk, root=root)
    stale_worker = {
        **_preview(),
        "revision": 7,
        "strategy": {"hedge_open_pct": "50", "worker_tick": True},
        "action_lines": [{"live_line_ref": "ll-a", "hedge_action": "hedge_open_50", "trigger_price_exchange": "0.049"}],
    }
    save_preview(stale_worker, root=root)
    loaded = load_preview(_SYM, _SID, root=root)
    assert int(loaded["revision"]) == 7
    row = loaded["action_lines"][0]
    assert row["trigger_price_exchange"] == "0.049"
    assert loaded["strategy"]["worker_tick"] is True


def test_outstanding_worker_blind_save_preview_concurrent_operator_race(tg36_env) -> None:
    """Documents blind worker save_preview vs operator bump (167a86cc — no merge layer)."""
    root = tg36_env["preview"]
    save_preview({**_preview(), "revision": 8}, root=root)
    errors: list[str] = []

    def _operator() -> None:
        try:
            doc = load_preview(_SYM, _SID, root=root) or {}
            doc["revision"] = 9
            doc["execution_locked"] = True
            save_preview(doc, root=root)
        except Exception as exc:
            errors.append(str(exc))

    def _worker() -> None:
        try:
            stale = load_preview(_SYM, _SID, root=root) or {}
            stale = dict(stale)
            stale["revision"] = 7
            stale["strategy"] = {"from_worker": True}
            save_preview(stale, root=root)
        except Exception as exc:
            errors.append(str(exc))

    t1 = threading.Thread(target=_operator)
    t2 = threading.Thread(target=_worker)
    t1.start()
    t2.start()
    t1.join(timeout=3)
    t2.join(timeout=3)
    assert not errors
    final = load_preview(_SYM, _SID, root=root)
    assert int(final["revision"]) in (7, 9)


def test_trading_box_binds_entry_link_generation_not_trade_generation(tg36_env) -> None:
    session = {
        "real_session_active": True,
        "trade_generation": 36,
        "entry_order_link_generation": 18,
        "order_map": {
            "ll-tp": {
                "hedge_action": "hedge_close_25",
                "order_id": "tp-live-oid",
                "generation": 18,
                "confirmed_trigger_price": "0.04749",
                "execution_status": "ACTIVE",
                "qty": "125",
            },
        },
        "hedge_lifecycle_p1hfg": {"tp_state": TP_ACTIVE, "tp_submitted_qty": "125"},
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=session)
    card = box["cards"]["hedge_close_25"]
    assert card["exchange_order_id"] == "tp-live-oid"
    assert card["trigger_price"] == "0.04749"
    assert card["status_phase"] == "active"


def test_trading_box_rejects_prior_trade_generation_stamp_on_row(tg36_env) -> None:
    session = {
        "real_session_active": True,
        "trade_generation": 36,
        "entry_order_link_generation": 18,
        "order_map": {
            "stale-tp": {
                "hedge_action": "hedge_close_25",
                "order_id": "stale-oid",
                "generation": 18,
                "trade_generation": 35,
                "confirmed_trigger_price": "0.04000",
                "execution_status": "ACTIVE",
            },
        },
        "hedge_lifecycle_p1hfg": {"tp_state": TP_ACTIVE},
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=session)
    assert box["cards"]["hedge_close_25"].get("exchange_order_id") is None


def test_hedge_open_sim_hline_suppressed_after_hedge_filled_167a86cc_overlay(tg36_env) -> None:
    sess = {
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "hedge_cum_filled_qty": "500"},
    }
    meta = {"hedge_action": "hedge_open_50", "owner": "HLM_SIM"}
    assert sim_hline_suppressed_for_canonical_real(sess, {}, "d-hedge-open", meta)


def test_partial_tp_sim_hline_suppressed_when_canonical_binding_active_167a86cc(tg36_env) -> None:
    preview = {
        **_preview(),
        "action_lines": [
            {
                "live_line_ref": "ll-tp",
                "sim_drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04700",
            }
        ],
    }
    meta = {"hedge_action": "hedge_close_25", "owner": "HLM_SIM", "sim_drawing_id": "d-tp"}
    sess_lifecycle_only = {
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"tp_state": TP_FILLED, "tp_filled_qty": "125"},
    }
    assert not sim_hline_suppressed_for_canonical_real(sess_lifecycle_only, preview, "d-tp", meta)
    sess_bound = {
        **sess_lifecycle_only,
        "order_map": {
            "ll-tp": {
                "hedge_action": "hedge_close_25",
                "order_id": "tp-live-oid",
                "drawing_id": "d-tp",
                "confirmed_trigger_price": "0.04700",
            }
        },
    }
    assert sim_hline_suppressed_for_canonical_real(sess_bound, preview, "d-tp", meta)