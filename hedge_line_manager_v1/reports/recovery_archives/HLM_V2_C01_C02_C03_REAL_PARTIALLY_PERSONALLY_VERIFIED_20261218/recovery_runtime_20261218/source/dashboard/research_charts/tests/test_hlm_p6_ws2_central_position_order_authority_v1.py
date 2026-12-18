"""P6-WS-2 — central position and order authority (mock/fake only)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_direction_ws_contract_v1 import LONG_PRIMARY_WS, SHORT_PRIMARY_WS
from research_charts.hlm_exchange_lifecycle_evidence_v1 import assess_primary_entry_lifecycle_evidence
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_order_authority_integration_v1 import (
    apply_owned_order_to_session,
    ingest_ws_order_message_for_sessions,
    resolve_order_ownership,
)
from research_charts.hlm_order_authority_v1 import clear_order_authority_store, ingest_ws_order_row
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_position_authority_integration_v1 import (
    update_position_authority_from_hints,
    ws_position_hint_from_normalized_row,
)
from research_charts.hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    clear_position_authority_store,
    ingest_position_hints,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_ws_position_normalize_v1 import canonical_avg_entry_from_row, normalize_ws_position_row
from research_charts.hlm_ws_order_normalize_v1 import normalize_ws_order_row


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    clear_position_authority_store()
    clear_order_authority_store()
    yield
    clear_position_authority_store()
    clear_order_authority_store()


def _sess(*, tg: int = 18, link_gen: int = 52) -> dict:
    sid = "hlm-dogeusdt-tg18-live"
    base = "hlm-dogeusdt-tg18"
    link = setup_order_link_id(base, "live-entry", generation=link_gen)
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "trade_generation": tg,
        "entry_order_link_generation": link_gen,
        "real_session_active": True,
        "pending_entry_session_active": False,
        "order_map": {LIVE_ENTRY_REF: {"order_link_id": link, "hedge_action": "MAIN_LONG_OPEN"}},
    }


def test_ws_entry_price_rest_avg_price_same_canonical(env):
    assert canonical_avg_entry_from_row({"entryPrice": "0.04711"}) == Decimal("0.04711")
    assert canonical_avg_entry_from_row({"avgPrice": "0.04711"}) == Decimal("0.04711")


def test_long_active_short_missing_not_flat(env):
    clear_position_authority_store()
    ingest_position_hints(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        ws_position_hint=ws_position_hint_from_normalized_row(
            normalize_ws_position_row(
                {"symbol": "DOGEUSDT", "positionIdx": 1, "size": "500", "entryPrice": "0.05", "updatedTime": "1700000001000"}
            )
        ),
    )
    b = ingest_position_hints(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        ws_position_hint=ws_position_hint_from_normalized_row(
            normalize_ws_position_row(
                {"symbol": "DOGEUSDT", "positionIdx": 1, "size": "0", "entryPrice": "0", "updatedTime": "1700000002000"}
            )
        ),
    )
    assert b["long_state"] == CONFIRMED_FLAT
    b2 = ingest_position_hints(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        trade_generation=1,
        ws_position_hint=ws_position_hint_from_normalized_row(
            normalize_ws_position_row(
                {"symbol": "DOGEUSDT", "positionIdx": 2, "size": "250", "entryPrice": "0.051", "updatedTime": "1700000003000"}
            )
        ),
    )
    assert b2["short_state"] == CONFIRMED_ACTIVE


def test_missing_size_not_zero(env):
    p = normalize_ws_position_row({"symbol": "DOGEUSDT", "positionIdx": 1})
    assert p["ok"] is False


def test_position_duplicate_idempotent(env):
    hint = ws_position_hint_from_normalized_row(
        normalize_ws_position_row(
            {"symbol": "DOGEUSDT", "positionIdx": 1, "size": "100", "entryPrice": "0.05", "seq": 5, "updatedTime": "1700000005000"}
        )
    )
    b1 = update_position_authority_from_hints(
        symbol="DOGEUSDT", live_setup_id="x-live", trade_generation=1, ws_position_hint=hint
    )
    b2 = update_position_authority_from_hints(
        symbol="DOGEUSDT", live_setup_id="x-live", trade_generation=1, ws_position_hint=hint
    )
    assert b1["current_long_qty"] == b2["current_long_qty"]


def test_position_stale_seq_rejected(env):
    import time

    recv = time.time()
    h1 = ws_position_hint_from_normalized_row(
        normalize_ws_position_row(
            {"symbol": "DOGEUSDT", "positionIdx": 1, "size": "200", "entryPrice": "0.05", "seq": 10, "updatedTime": "1700000009000"}
        ),
        received_timestamp=recv,
    )
    update_position_authority_from_hints(symbol="DOGEUSDT", live_setup_id="x-live", trade_generation=1, ws_position_hint=h1)
    h_stale = ws_position_hint_from_normalized_row(
        normalize_ws_position_row(
            {"symbol": "DOGEUSDT", "positionIdx": 1, "size": "50", "entryPrice": "0.04", "seq": 5, "updatedTime": "1700000008000"}
        ),
        received_timestamp=recv,
    )
    b = update_position_authority_from_hints(
        symbol="DOGEUSDT", live_setup_id="x-live", trade_generation=1, ws_position_hint=h_stale
    )
    assert "ws_long_observation_regression" in (b.get("conflicts") or [])


def test_untriggered_hedge_qty_250(env):
    row = normalize_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "h1",
            "orderStatus": "Untriggered",
            "qty": "250",
            "cumExecQty": "0",
            "leavesQty": "250",
            "positionIdx": 2,
            "side": "Sell",
        }
    )
    assert row["ok"]
    assert row["row"]["qty"] == "250"
    assert row["row"]["cum_exec_qty"] == "0"


def test_duplicate_filled_messages(env):
    raw = {
        "symbol": "DOGEUSDT",
        "orderId": "e1",
        "orderStatus": "Filled",
        "cumExecQty": "500",
        "updatedTime": "100",
    }
    a = ingest_ws_order_row(raw)
    b = ingest_ws_order_row(raw)
    assert a["ok"] and b["ok"]
    assert b.get("duplicate_filled_message") is True


def test_amend_confirmed_trigger_price(env):
    sess = _sess()
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    obs = {
        "symbol": "DOGEUSDT",
        "order_id": "oid-1",
        "order_link_id": link,
        "order_status": "Untriggered",
        "trigger_price": "0.04850",
        "updated_time_ms": 2000,
        "cum_exec_qty": "0",
        "qty": "250",
        "position_idx": 2,
        "side": "Sell",
    }
    own = resolve_order_ownership(obs, session_doc=sess)
    sess["order_map"]["ll-hedge"] = {"order_link_id": link, "hedge_action": "HEDGE_OPEN_50"}
    own["live_line_ref"] = "ll-hedge"
    out = apply_owned_order_to_session(sess, observation=obs, ownership=own)
    assert out["ok"]
    assert sess["order_map"]["ll-hedge"]["confirmed_trigger_price"] == "0.04850"
    obs_old = {**obs, "trigger_price": "0.04700", "updated_time_ms": 1000}
    apply_owned_order_to_session(sess, observation=obs_old, ownership=own)
    assert sess["order_map"]["ll-hedge"]["confirmed_trigger_price"] == "0.04850"


def test_foreign_link_generation_not_trade_generation(env):
    sess = _sess(tg=18, link_gen=52)
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    obs = ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "ab2332",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "100",
            "positionIdx": 1,
            "side": "Buy",
        }
    )["observation"]
    own = resolve_order_ownership(obs, session_doc=sess)
    assert own["ownership"] == "owned"


def test_tg18_lifecycle_without_execution(env):
    sess = _sess()
    link = sess["order_map"][LIVE_ENTRY_REF]["order_link_id"]
    ingest_ws_order_row(
        {
            "symbol": "DOGEUSDT",
            "orderId": "ab2332",
            "orderLinkId": link,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1000",
        }
    )
    pa = update_position_authority_from_hints(
        symbol="DOGEUSDT",
        live_setup_id=sess["live_setup_id"],
        trade_generation=18,
        ws_position_hint=ws_position_hint_from_normalized_row(
            normalize_ws_position_row(
                {
                    "symbol": "DOGEUSDT",
                    "positionIdx": 1,
                    "size": "500",
                    "entryPrice": "0.04711",
                    "updatedTime": "1700000001100",
                }
            )
        ),
    )
    sess["order_map"][LIVE_ENTRY_REF]["order_id"] = "ab2332"
    apply_owned_order_to_session(
        sess,
        observation=ingest_ws_order_row(
            {
                "symbol": "DOGEUSDT",
                "orderId": "ab2332",
                "orderLinkId": link,
                "orderStatus": "Filled",
                "cumExecQty": "500",
                "updatedTime": "1000",
            }
        )["observation"],
        ownership=resolve_order_ownership(
            ingest_ws_order_row(
                {
                    "symbol": "DOGEUSDT",
                    "orderId": "ab2332",
                    "orderLinkId": link,
                    "orderStatus": "Filled",
                    "cumExecQty": "500",
                    "updatedTime": "1000",
                }
            )["observation"],
            session_doc=sess,
        ),
    )
    ev = assess_primary_entry_lifecycle_evidence(sess, position_authority=pa, primary_position_idx=1)
    assert ev["order_filled"] is True
    assert ev["primary_position_active"] is True
    assert ev["ok"] is True
    assert ev["coordinator_bypass"] is False


def test_long_and_short_primary_use_same_modules(env):
    for contract in (LONG_PRIMARY_WS, SHORT_PRIMARY_WS):
        pa = update_position_authority_from_hints(
            symbol="DOGEUSDT",
            live_setup_id="sym-live",
            trade_generation=1,
            ws_position_hint=ws_position_hint_from_normalized_row(
                normalize_ws_position_row(
                    {
                        "symbol": "DOGEUSDT",
                        "positionIdx": contract.primary_position_idx,
                        "size": "10",
                        "entryPrice": "1",
                        "updatedTime": "1700000000001",
                    }
                )
            ),
        )
        if contract.primary_position_idx == 1:
            assert pa["long_state"] == CONFIRMED_ACTIVE
        else:
            assert pa["short_state"] == CONFIRMED_ACTIVE