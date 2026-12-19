"""P5B-S2 — presubmit preview drag must not invoke execute_hedge_line_cr."""

from __future__ import annotations

import threading
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
from research_charts.hlm_live_service_v1 import live_drag
from research_charts.hlm_live_store_v1 import load_preview, save_preview
from research_charts.hlm_live_worker_queue_v1 import serialized_setup
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def iso_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    return paths


def _ws(sym: str, sid: str, did: str, hedge_action: str):
    class D:
        metadata = {"hedge_action": hedge_action, "hedge_setup_id": sid}
        price = Decimal("0.05")
        symbol = sym

    class Drawings:
        def get_drawing(self, drawing_id: str):
            return D() if drawing_id == did else None

    class Ws:
        def snapshot(self):
            return {}

        drawings = Drawings()

    return Ws()


def _real_doc(sym: str, sid: str, *, gen: int = 5, lifecycle: dict | None = None):
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "real_session_active": True,
        "trade_generation": gen,
        "hedge_lifecycle_p1hfg": dict(lifecycle or {}),
        "order_map": {},
    }


def _preview(sym: str, sid: str, *, action: str, did: str, price: str = "0.05000", gen: int = 5):
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": gen,
        "revision": 1,
        "strategy": {"planned_long_qty": "200"},
        "action_lines": [
            {
                "hedge_action": action,
                "sim_drawing_id": did,
                "live_line_ref": f"line-{action}",
                "trigger_price_exchange": price,
                "trigger_direction": "down",
            }
        ],
    }


def _drag_mocks(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.fetch_live_price_snapshot",
        lambda s: type("P", (), {"last_price": Decimal("0.04")})(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        lambda *a, **k: {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_finalize_v1.finalize_preview_from_session",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.apply_sync_state",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.assess_preview_sync",
        lambda *a, **k: {},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_close_rest_offset_v1.close_rest_offset_status_for_preview",
        lambda *a, **k: {},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_service_v1.validate_preview_doc",
        lambda *a, **k: {"valid": True},
    )


def _install_cr_spy(monkeypatch) -> list[dict]:
    calls: list[dict] = []

    class Sess:
        def execute_hedge_line_cr(self, **kw):
            calls.append(kw)
            return {"ok": True, "actual_exchange_writes": 1}

        executor = MagicMock()

    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: Sess(),
    )
    return calls


@pytest.mark.parametrize("hedge_action", ["hedge_close_25", "re_hedge_50"])
def test_live_drag_presubmit_success_skips_cr(iso_env, monkeypatch, hedge_action):
    sym, sid = "DOGEUSDT", "hlm-p5b-s2-a-live"
    did = f"d-{hedge_action[:4]}"
    paths = iso_env
    preview = _preview(sym, sid, action=hedge_action, did=did)
    save_preview(preview, root=paths["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda s, i, root=None: _real_doc(s, i),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda s, i: True,
    )
    _drag_mocks(monkeypatch)
    cr_calls = _install_cr_spy(monkeypatch)
    out = live_drag(
        _ws(sym, sid, did, hedge_action),
        {
            "symbol": sym,
            "live_setup_id": sid,
            "sim_drawing_id": did,
            "hedge_action": hedge_action,
            "trigger_price": "0.049",
            "revision": 1,
        },
    )
    assert out.get("ok")
    assert out.get("authoritative_presubmit_preview_only") is True
    assert out.get("actual_exchange_writes") == 0
    assert "real_cancel_replace" not in out
    assert cr_calls == []
    stored = load_preview(sym, sid, root=paths["preview"])
    row = next(l for l in stored["action_lines"] if l["hedge_action"] == hedge_action)
    assert row["trigger_price_exchange"] == "0.049"


def test_live_drag_rejected_presubmit_no_cr(iso_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-p5b-s2-reject-live"
    did = "d-tp"
    paths = iso_env
    preview = _preview(sym, sid, action="hedge_close_25", did=did, price="0.051")
    save_preview(preview, root=paths["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda s, i, root=None: _real_doc(
            s, i, lifecycle={"tp_state": "TP_SUBMITTING"},
        ),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda s, i: True,
    )
    _drag_mocks(monkeypatch)
    cr_calls = _install_cr_spy(monkeypatch)
    with pytest.raises(HlmHedgeValidationError, match="partial_tp_preview_locked"):
        live_drag(
            _ws(sym, sid, did, "hedge_close_25"),
            {
                "symbol": sym,
                "live_setup_id": sid,
                "sim_drawing_id": did,
                "hedge_action": "hedge_close_25",
                "trigger_price": "0.050",
                "revision": 1,
            },
        )
    assert cr_calls == []


def test_worker_tick_after_presubmit_preview_no_post_lock_cr(iso_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-p5b-s2-worker-live"
    did = "d-rh"
    paths = iso_env
    preview = _preview(sym, sid, action="re_hedge_50", did=did)
    save_preview(preview, root=paths["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda s, i, root=None: _real_doc(s, i),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda s, i: True,
    )
    _drag_mocks(monkeypatch)
    cr_calls = _install_cr_spy(monkeypatch)

    def _worker_submit():
        with serialized_setup(sym, sid, blocking=True):
            p = load_preview(sym, sid, root=paths["preview"])
            assert any(l["trigger_price_exchange"] == "0.047" for l in p["action_lines"])

    out = live_drag(
        _ws(sym, sid, did, "re_hedge_50"),
        {
            "symbol": sym,
            "live_setup_id": sid,
            "sim_drawing_id": did,
            "hedge_action": "re_hedge_50",
            "trigger_price": "0.047",
            "revision": 1,
        },
    )
    t = threading.Thread(target=_worker_submit, daemon=True)
    t.start()
    t.join(timeout=3)
    assert out.get("authoritative_presubmit_preview_only") is True
    assert cr_calls == []


def test_live_drag_non_presubmit_still_invokes_cr(iso_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-p5b-s2-bound-live"
    did = "d-bound"
    paths = iso_env
    preview = _preview(sym, sid, action="hedge_open_50", did=did)
    save_preview(preview, root=paths["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda s, i: True,
    )
    cr_calls = _install_cr_spy(monkeypatch)

    def _fake_preview_drag(session, preview_in, body, *, preview_root):
        line = dict(preview_in["action_lines"][0])
        line["trigger_price_exchange"] = "0.048"
        return {
            "ok": True,
            "updated_line": line,
            "exchange_writes": 0,
        }

    monkeypatch.setattr(
        "research_charts.hlm_live_service_v1.preview_drag_update_price",
        _fake_preview_drag,
    )
    out = live_drag(
        _ws(sym, sid, did, "hedge_open_50"),
        {"symbol": sym, "live_setup_id": sid, "trigger_price": "0.048"},
    )
    assert out.get("authoritative_presubmit_preview_only") is not True
    assert len(cr_calls) == 1
    assert out.get("actual_exchange_writes") == 1


def test_trigger_blocked_presubmit_no_cr(iso_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-p5b-s2-block-live"
    did = "d-tp"
    paths = iso_env
    preview = _preview(sym, sid, action="hedge_close_25", did=did)
    save_preview(preview, root=paths["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda s, i, root=None: _real_doc(s, i),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda s, i: True,
    )
    _drag_mocks(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kw: {"blocked": True, "reason": "trigger_crossed"},
    )
    cr_calls = _install_cr_spy(monkeypatch)
    out = live_drag(
        _ws(sym, sid, did, "hedge_close_25"),
        {
            "symbol": sym,
            "live_setup_id": sid,
            "sim_drawing_id": did,
            "hedge_action": "hedge_close_25",
            "trigger_price": "0.049",
            "revision": 1,
        },
    )
    assert out.get("ok") is False
    assert out.get("actual_exchange_writes") == 0
    assert cr_calls == []


def test_preview_drag_sets_authoritative_flag(iso_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-p5b-s2-flag-live"
    did = "d-rh"
    paths = iso_env
    preview = _preview(sym, sid, action="re_hedge_50", did=did)
    save_preview(preview, root=paths["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda s, i, root=None: _real_doc(s, i),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda s, i: True,
    )
    _drag_mocks(monkeypatch)
    out = preview_drag_update_price(
        _ws(sym, sid, did, "re_hedge_50"),
        preview,
        {
            "symbol": sym,
            "sim_drawing_id": did,
            "hedge_action": "re_hedge_50",
            "trigger_price": "0.046",
            "revision": 1,
        },
        preview_root=paths["preview"],
    )
    assert out.get("authoritative_presubmit_preview_only") is True
    assert out.get("actual_exchange_writes") == 0