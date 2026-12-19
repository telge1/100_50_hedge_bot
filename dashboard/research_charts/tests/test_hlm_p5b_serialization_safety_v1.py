"""P5B-S — preview pre-submit persistence vs worker under serialized_setup."""

from __future__ import annotations

import threading
import time
from decimal import Decimal

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import TP_SUBMITTING
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
from research_charts.hlm_live_store_v1 import load_preview, save_preview
from research_charts.hlm_live_worker_queue_v1 import serialized_setup
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def ser_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    return paths


def _ws_with_drawing(sym: str, sid: str, did: str, hedge_action: str):
    class D:
        def __init__(self):
            self.metadata = {"hedge_action": hedge_action, "hedge_setup_id": sid}
            self.price = Decimal("0.05")
            self.symbol = sym

    class Drawings:
        def get_drawing(self, drawing_id: str):
            if drawing_id != did:
                return None
            return D()

    class Ws:
        def snapshot(self):
            return {}

        drawings = Drawings()

    return Ws()


def _real_doc(sym: str, sid: str, *, lifecycle: dict | None = None, gen: int = 5):
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "real_session_active": True,
        "trade_generation": gen,
        "hedge_lifecycle_p1hfg": dict(lifecycle or {}),
        "order_map": {},
    }


def _preview(
    sym: str,
    sid: str,
    *,
    gen: int = 5,
    price: str = "0.05000",
    action: str = "re_hedge_50",
    did: str = "d-rh",
):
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


def test_case_a_preview_persist_visible_to_worker_after_lock(ser_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-ser-a-live"
    did = "d-rh-a"
    paths = ser_env
    preview = _preview(sym, sid, price="0.05000", did=did)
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
        _ws_with_drawing(sym, sid, did, "re_hedge_50"),
        preview,
        {
            "symbol": sym,
            "sim_drawing_id": did,
            "hedge_action": "re_hedge_50",
            "trigger_price": "0.049",
            "revision": 1,
        },
        preview_root=paths["preview"],
    )
    assert out.get("ok")
    worker_saw: list[str] = []

    def _worker_after_preview():
        with serialized_setup(sym, sid, blocking=True):
            p = load_preview(sym, sid, root=paths["preview"])
            row = next(l for l in p["action_lines"] if l["hedge_action"] == "re_hedge_50")
            worker_saw.append(str(row["trigger_price_exchange"]))

    t = threading.Thread(target=_worker_after_preview, daemon=True)
    t.start()
    t.join(timeout=3)
    assert worker_saw == ["0.049"]


def test_case_b_submitting_lifecycle_rejects_preview(ser_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-ser-b-live"
    did = "d-tp-b"
    paths = ser_env
    preview = _preview(sym, sid, action="hedge_close_25", did=did, price="0.051")
    save_preview(preview, root=paths["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda s, i, root=None: _real_doc(s, i, lifecycle={"tp_state": TP_SUBMITTING}),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda s, i: True,
    )
    _drag_mocks(monkeypatch)
    with pytest.raises(HlmHedgeValidationError, match="partial_tp_preview_locked"):
        preview_drag_update_price(
            _ws_with_drawing(sym, sid, did, "hedge_close_25"),
            preview,
            {
                "symbol": sym,
                "sim_drawing_id": did,
                "hedge_action": "hedge_close_25",
                "trigger_price": "0.050",
                "revision": 1,
            },
            preview_root=paths["preview"],
        )
    stored = load_preview(sym, sid, root=paths["preview"])
    row = next(l for l in stored["action_lines"] if l["hedge_action"] == "hedge_close_25")
    assert row["trigger_price_exchange"] == "0.051"


def test_worker_tick_path_defers_when_setup_lock_held(ser_env):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-ser-c-live"
    held = threading.Event()

    def _holder():
        with serialized_setup(sym, sid, blocking=True):
            held.set()
            time.sleep(0.3)

    threading.Thread(target=_holder, daemon=True).start()
    assert held.wait(timeout=2)
    with serialized_setup(sym, sid, blocking=False) as acquired:
        assert acquired is False


def test_draft_preview_drag_without_real_session(ser_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-draft-live"
    did = "d-draft"
    paths = ser_env
    preview = _preview(sym, sid, did=did)
    save_preview(preview, root=paths["preview"])
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda s, i: False,
    )
    _drag_mocks(monkeypatch)
    out = preview_drag_update_price(
        _ws_with_drawing(sym, sid, did, "re_hedge_50"),
        preview,
        {
            "symbol": sym,
            "sim_drawing_id": did,
            "hedge_action": "re_hedge_50",
            "trigger_price": "0.048",
            "revision": 1,
        },
        preview_root=paths["preview"],
    )
    assert out.get("ok")
    stored = load_preview(sym, sid, root=paths["preview"])
    assert any(l["trigger_price_exchange"] == "0.048" for l in stored["action_lines"])