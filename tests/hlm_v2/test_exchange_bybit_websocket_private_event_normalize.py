"""Private WS position/order event normalization — fixtures and legacy equivalence."""

from __future__ import annotations

import asyncio
import json
import time
from decimal import Decimal

from hlm.exchange.bybit.websocket.private import (
    DEFAULT_CORE_TOPICS,
    NormalizationOutcome,
    V2_HLM_SUBSCRIPTION_TOPICS,
    normalize_order_row,
    normalize_position_row,
    normalize_private_ws_message,
)
from hlm.observability import ComponentId, configure_observability, shutdown_observability


def _norm_msg(payload: dict, *, gen: int = 1, active: int = 1) -> object:
    return normalize_private_ws_message(
        payload,
        connection_instance_id="inst-1",
        connection_generation=gen,
        active_connection_generation=active,
        received_at_mono=1.0,
        received_at_utc_iso="2026-01-01T00:00:00Z",
    )


def test_v2_subscription_profile_two_topics_only() -> None:
    assert V2_HLM_SUBSCRIPTION_TOPICS == ("position.linear", "order.linear")
    assert "execution.linear" not in DEFAULT_CORE_TOPICS
    assert len(DEFAULT_CORE_TOPICS) == 2


def test_official_empty_position_fixture() -> None:
    raw = {
        "positionIdx": 2,
        "symbol": "BTCUSDT",
        "side": "",
        "size": "0",
        "entryPrice": "0",
        "category": "linear",
        "seq": 8327597863,
    }
    res = normalize_position_row(raw)
    assert res.ok
    assert res.row is not None
    assert res.row.side == ""
    assert res.row.size == Decimal("0")
    assert res.row.leg == "short"


def test_position_missing_size_rejected() -> None:
    res = normalize_position_row({"positionIdx": 1, "symbol": "DOGEUSDT"})
    assert not res.ok
    assert res.reason == "size_missing"


def test_position_optional_mark_missing_not_zero() -> None:
    raw = {"positionIdx": 1, "symbol": "DOGEUSDT", "size": "10", "category": "linear"}
    res = normalize_position_row(raw)
    assert res.ok
    assert res.row is not None
    assert not res.row.mark_price.present


def test_position_seq_minus_one_preserved() -> None:
    raw = {"positionIdx": 1, "symbol": "DOGEUSDT", "size": "0", "seq": -1}
    res = normalize_position_row(raw)
    assert res.ok
    assert res.row is not None
    assert res.row.seq == -1


def test_multi_row_position_message() -> None:
    payload = {
        "id": "m1",
        "topic": "position.linear",
        "creationTime": 1000,
        "data": [
            {"symbol": "DOGEUSDT", "positionIdx": 1, "size": "100"},
            {"symbol": "DOGEUSDT", "positionIdx": 2, "size": "0"},
        ],
    }
    out = _norm_msg(payload)
    assert out.outcome == NormalizationOutcome.SUCCESS
    assert len(out.position_rows) == 2


def test_unsupported_execution_topic_blocked() -> None:
    payload = {
        "id": "x",
        "topic": "execution.linear",
        "creationTime": 1,
        "data": [{"execId": "e1", "symbol": "DOGEUSDT"}],
    }
    out = _norm_msg(payload)
    assert out.outcome == NormalizationOutcome.UNSUPPORTED_TOPIC
    assert out.order_rows == ()
    assert out.position_rows == ()


def test_stale_generation_rejected() -> None:
    payload = {"id": "a", "topic": "order.linear", "creationTime": 1, "data": []}
    out = _norm_msg(payload, gen=1, active=2)
    assert out.outcome == NormalizationOutcome.STALE_GENERATION


def test_duplicate_filled_semantics() -> None:
    base = {
        "symbol": "DOGEUSDT",
        "orderId": "oid-1",
        "orderStatus": "Filled",
        "side": "Buy",
        "category": "linear",
    }
    exec_fill = {**base, "rejectReason": "EC_NoError", "cancelType": ""}
    cancel_reject = {
        **base,
        "rejectReason": "EC_OrigClOrdIDDoesNotExist",
        "cancelType": "CancelByUser",
    }
    r1 = normalize_order_row(exec_fill)
    r2 = normalize_order_row(cancel_reject)
    assert r1.row and r1.row.filled_duplicate_class == "filled_execution"
    assert r2.row and r2.row.filled_duplicate_class == "filled_cancel_rejected"


def test_partial_fill_cum_qty_preserved_not_exec_id() -> None:
    raw = {
        "symbol": "DOGEUSDT",
        "orderId": "o-pf",
        "orderStatus": "PartiallyFilled",
        "cumExecQty": "50",
        "qty": "100",
        "avgPrice": "0.1",
    }
    res = normalize_order_row(raw)
    assert res.ok
    assert res.row is not None
    assert res.row.cum_exec_qty.present
    assert res.row.cum_exec_qty.value == Decimal("50")
    assert res.row.is_terminal is False


def test_order_missing_link_id_not_fabricated() -> None:
    raw = {
        "symbol": "DOGEUSDT",
        "orderId": "o1",
        "orderStatus": "New",
        "orderLinkId": "",
    }
    res = normalize_order_row(raw)
    assert res.ok
    assert res.row is not None
    assert res.row.order_link_id == ""


def test_legacy_position_equivalence_overlapping_fields() -> None:
    from research_charts.hlm_ws_position_normalize_v1 import normalize_ws_position_row

    raw = {
        "category": "linear",
        "symbol": "DOGEUSDT",
        "positionIdx": 1,
        "side": "Buy",
        "size": "500",
        "entryPrice": "0.05",
        "markPrice": "0.051",
        "unrealisedPnl": "5",
        "updatedTime": "1700000000000",
        "seq": 42,
    }
    leg = normalize_ws_position_row(raw)
    v2 = normalize_position_row(raw)
    assert leg["ok"] and v2.ok
    assert leg["row"]["symbol"] == v2.row.symbol
    assert Decimal(leg["row"]["size"]) == v2.row.size
    assert leg["row"]["positionIdx"] == v2.row.position_idx
    assert Decimal(leg["row"]["avg_entry_price"]) == v2.row.entry_price.value


def test_legacy_order_equivalence_overlapping_fields() -> None:
    from research_charts.hlm_ws_order_normalize_v1 import normalize_ws_order_row

    raw = {
        "category": "linear",
        "symbol": "DOGEUSDT",
        "orderId": "abc",
        "orderLinkId": "link-1",
        "orderStatus": "New",
        "qty": "100",
        "cumExecQty": "0",
        "triggerDirection": 1,
        "reduceOnly": True,
    }
    leg = normalize_ws_order_row(raw)
    v2 = normalize_order_row(raw)
    assert leg["ok"] and v2.ok
    assert leg["row"]["order_id"] == v2.row.order_id
    assert leg["row"]["order_link_id"] == v2.row.order_link_id
    assert Decimal(leg["row"]["qty"]) == v2.row.qty.value
    assert leg["row"]["trigger_direction"] == v2.row.trigger_direction


def test_malformed_row_partial_outcome() -> None:
    payload = {
        "topic": "order.linear",
        "creationTime": 1,
        "id": "mix",
        "data": [
            {"symbol": "DOGEUSDT", "orderId": "good", "orderStatus": "New"},
            {"symbol": "", "orderId": "bad"},
        ],
    }
    out = _norm_msg(payload)
    assert out.outcome == NormalizationOutcome.PARTIAL
    assert len(out.order_rows) == 1
    assert len(out.invalid_rows) == 1


def test_observability_normalized_summary(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    cfg = configure_observability(force=True)
    _norm_msg(
        {
            "topic": "order.linear",
            "id": "obs-1",
            "creationTime": 9,
            "data": [{"symbol": "DOGEUSDT", "orderId": "o1", "orderStatus": "New"}],
        }
    )
    time.sleep(0.05)
    text = cfg.log_path_for(ComponentId.WEBSOCKET_PRIVATE).read_text(encoding="utf-8")
    assert "ws_private_message_normalized" in text
    assert "DOGEUSDT" not in text or "symbol" not in text.lower()
    shutdown_observability()


def test_lifecycle_subscription_uses_v2_topics() -> None:
    async def _run() -> None:
        from collections import deque

        from hlm.exchange.bybit.websocket.private import (
            FakePrivateWebSocketConnection,
            FakePrivateWebSocketTransport,
            PrivateWebSocketLifecycle,
            PrivateWsTimingConfig,
        )

        transport = FakePrivateWebSocketTransport(
            connection=FakePrivateWebSocketConnection(
                inbound=deque(
                    [
                        json.dumps({"op": "auth", "success": True}),
                        json.dumps(
                            {
                                "op": "subscribe",
                                "success": True,
                                "args": list(V2_HLM_SUBSCRIPTION_TOPICS),
                            }
                        ),
                    ]
                )
            )
        )

        class _Signer:
            def build_auth_message(self):
                return {"op": "auth", "args": ["k", 1, "s"]}

        life = PrivateWebSocketLifecycle(timing=PrivateWsTimingConfig(control_timeout_sec=2.0))
        result = await life.connect_and_handshake(
            transport, auth_signer=_Signer(), topics=V2_HLM_SUBSCRIPTION_TOPICS
        )
        assert result.ok
        assert set(result.requested_topics) == set(V2_HLM_SUBSCRIPTION_TOPICS)
        sub = [m for m in transport.connection.sent if m.get("op") == "subscribe"][0]
        assert sub["args"] == list(V2_HLM_SUBSCRIPTION_TOPICS)
        await life.shutdown()

    asyncio.run(_run())