import hashlib
import hmac
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest

from research_charts import hlm_bybit_readonly_v1 as transport


FIRST_TIME = 1798570226654
SECOND_TIME = 1798570227118


def position(idx, size=0):
    return {
        "symbol": "DOGEUSDT",
        "positionIdx": idx,
        "size": str(size),
        "side": (
            "" if not size else
            "Buy" if idx == 1 else "Sell"
        ),
    }


def page(rows, cursor=None, time=FIRST_TIME):
    return {
        "ok": True,
        "rows": rows,
        "next_page_cursor": cursor,
        "exchange_time_ms": time,
    }


def read_pages(monkeypatch, pages):
    calls = []
    responses = iter(pages)

    def fetch(**kwargs):
        calls.append(kwargs)
        return next(responses)

    monkeypatch.setattr(
        transport,
        "_load_order_manager",
        lambda: SimpleNamespace(
            fetch_positions_direct=fetch
        ),
    )
    return transport.fetch_positions("DOGEUSDT"), calls


def test_flat_duplicate_pages(monkeypatch):
    rows = [position(1), position(2)]

    result, calls = read_pages(monkeypatch, [
        page(rows, "C1"),
        page(rows, time=SECOND_TIME),
    ])

    assert result["ok"] is True
    assert result["exchange_time_ms"] == FIRST_TIME
    assert len(result["long"]) == 1
    assert len(result["short"]) == 1
    assert result["long"][0]["size"] == "0"
    assert result["short"][0]["size"] == "0"
    assert calls[1]["cursor"] == "C1"


@pytest.mark.parametrize("idx,side", [
    (1, "long"),
    (2, "short"),
])
def test_nonzero_position_preserved(monkeypatch, idx, side):
    rows = [position(idx, 500)]

    result, _ = read_pages(monkeypatch, [
        page(rows, "C1"),
        page(rows, time=SECOND_TIME),
    ])

    assert result["ok"] is True
    assert result[side][0]["size"] == "500"


def test_single_page_compatible(monkeypatch):
    result, calls = read_pages(
        monkeypatch, [page([position(1), position(2)])]
    )
    assert result["ok"] is True
    assert len(calls) == 1
    assert "cursor" not in calls[0]


@pytest.mark.parametrize("pages", [
    [
        page([], "C1"),
        {"ok": False, "rows": []},
    ],
    [
        page([], "C1"),
        page([], "C1"),
    ],
    [
        page([position(1)], "C1"),
        page([position(1, 500)]),
    ],
])
def test_incomplete_or_conflicting_pages_fail_closed(
    monkeypatch, pages
):
    result, _ = read_pages(monkeypatch, pages)
    assert result["ok"] is False


def test_position_on_later_page(monkeypatch):
    result, _ = read_pages(monkeypatch, [
        page([], "C1"),
        page([position(2, 500)]),
    ])
    assert result["ok"] is True
    assert result["short"][0]["size"] == "500"


def test_vendor_cursor_signature():
    from dashboard.vendor.core.bybit_order_manager import (
        BybitOrderManager
    )

    cursor = "A%2CB+C="
    secret = "offline-test-secret"

    def get(url, headers, params, timeout):
        assert isinstance(params, str)

        parsed = parse_qs(params)
        assert parsed["symbol"] == ["DOGEUSDT"]
        assert parsed["cursor"] == [cursor]

        payload = (
            headers["X-BAPI-TIMESTAMP"]
            + headers["X-BAPI-API-KEY"]
            + headers["X-BAPI-RECV-WINDOW"]
            + params
        )

        expected = hmac.new(
            secret.encode(),
            payload.encode(),
            hashlib.sha256,
        ).hexdigest()

        assert headers["X-BAPI-SIGN"] == expected

        return SimpleNamespace(
            status_code=200,
            json=lambda: {
                "retCode": 0,
                "time": FIRST_TIME,
                "result": {
                    "list": [position(1)],
                    "nextPageCursor": "",
                },
            },
        )

    fake = SimpleNamespace(
        base_url="https://example.invalid",
        api_key="offline-test-key",
        secret_key=secret,
        _session=SimpleNamespace(get=get),
    )

    result = BybitOrderManager.fetch_positions_direct(
        fake,
        symbol="DOGEUSDT",
        include_metadata=True,
        cursor=cursor,
    )

    assert result["ok"] is True
    assert len(result["rows"]) == 1
