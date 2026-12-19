"""Historical order identity must not activate on a newer trade_generation (execution paths)."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trading_box_v2_authority_v1 import build_trading_box_v2_authoritative
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

_SYM = "DOGEUSDT"
_BASE = "hlm-hist-id"
_SID = f"{_BASE}-live"


def _preview() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "action_lines": [
            {
                "live_line_ref": "ll-hedge",
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.05000",
            }
        ],
    }


@pytest.fixture
def hist_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "hist-id")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)

    def _registry_snapshot() -> dict:
        return {"symbol_setups": {_SYM: _BASE}}

    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.registry_snapshot", _registry_snapshot)
    monkeypatch.setattr("research_charts.hlm_setup_registry_v1.registry_snapshot", _registry_snapshot)
    worker_dir.joinpath(f"ledger_{_BASE}.json").write_text(
        json.dumps({"setup_id": _BASE, "symbol": _SYM, "trade_generation": 4, "fills": []}),
        encoding="utf-8",
    )
    yield paths


def test_ws_fill_rejected_when_order_link_generation_behind_session(hist_env, monkeypatch) -> None:
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 4,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {},
    }
    save_real_session(sess, root=hist_env["real_exec"])
    stale_link = setup_order_link_id(_BASE, "live-entry", generation=2)
    engine = HlmWorkerEngine()
    engine._require_full = True
    rows = engine.ingest_ws_message(
        {
            "topic": "execution.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "execId": "exec-hist-2",
                    "orderId": "old-entry-2",
                    "orderLinkId": stale_link,
                    "side": "Buy",
                    "execQty": "500",
                    "execPrice": "0.12",
                    "execType": "Trade",
                    "execTime": "1700000000002",
                    "positionIdx": 1,
                }
            ],
        }
    )
    assert rows[0].get("applied") == "stale_entry_link_generation"


def test_trading_box_prior_only_row_does_not_activate(hist_env) -> None:
    session = {
        "real_session_active": True,
        "trade_generation": 4,
        "order_map": {
            "legacy": {
                "hedge_action": "hedge_open_50",
                "order_id": "old-oid",
                "generation": 2,
                "confirmed_trigger_price": "0.04000",
                "execution_status": "ACTIVE",
                "qty": "50",
            },
        },
        "hedge_lifecycle_p1hfg": {},
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=session)
    card = box["cards"]["hedge_open_50"]
    assert card.get("exchange_order_id") is None
    assert card["trigger_price"] == "0.05000"
    assert card["status"] != "aktiv"


def test_trading_box_prefers_current_generation_when_prior_row_also_present(hist_env) -> None:
    session = {
        "real_session_active": True,
        "trade_generation": 4,
        "order_map": {
            "legacy": {
                "hedge_action": "hedge_open_50",
                "order_id": "old-oid",
                "generation": 2,
                "confirmed_trigger_price": "0.04000",
                "execution_status": "ACTIVE",
            },
            "current": {
                "hedge_action": "hedge_open_50",
                "order_id": "new-oid",
                "generation": 4,
                "confirmed_trigger_price": "0.04999",
                "execution_status": "ACTIVE",
            },
        },
        "hedge_lifecycle_p1hfg": {},
    }
    box = build_trading_box_v2_authoritative(_preview(), session_doc=session)
    assert box["cards"]["hedge_open_50"]["exchange_order_id"] == "new-oid"