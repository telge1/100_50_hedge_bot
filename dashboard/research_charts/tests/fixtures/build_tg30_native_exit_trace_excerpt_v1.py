"""One-off builder: TG30 native-exit bind trace excerpt from preserved RCA chronology.

Source: hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG30_PRODUCTION_RCA_20261220/
  tg30_timeline_key_events.txt (2026-12-20T17:01:13 realtime) + bind order ce8fe64c.
"""
from __future__ import annotations

import json
from pathlib import Path

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_TG = 30
_CE8 = "ce8fe64c-9cda-4543-80b7-c254bf760cf2"
_FF2F = "ff2fd9f4-d534-4b01-a1d2-5856325aeddc"

_HEDGE_STOP_BEFORE = {
    "symbol": _SYM,
    "orderType": "Market",
    "orderLinkId": "h:bb600d70:5498bb75:g30",
    "slLimitPrice": "0",
    "orderId": _FF2F,
    "cancelType": "UNKNOWN",
    "avgPrice": "",
    "stopOrderType": "Stop",
    "lastPriceOnCreated": "0.04937",
    "orderStatus": "Untriggered",
    "createType": "CreateByStopOrder",
    "side": "Sell",
    "positionIdx": 2,
    "reduceOnly": True,
    "qty": "250",
    "triggerPrice": "0.04937",
}

_LONG_TP_AFTER = {
    "symbol": _SYM,
    "orderType": "Market",
    "orderLinkId": "",
    "orderId": _CE8,
    "stopOrderType": "TakeProfit",
    "side": "Sell",
    "positionIdx": 1,
    "reduceOnly": True,
    "closeOnTrigger": True,
    "triggerPrice": "0.04961",
    "orderStatus": "Untriggered",
    "createType": "CreateByTakeProfit",
    "qty": "500",
}

_POS_PREVIEW = {
    "ok": True,
    "symbol": _SYM,
    "long": [
        {
            "symbol": _SYM,
            "avgPrice": "0.04936",
            "size": "500",
            "takeProfit": "0.04961",
            "positionIdx": 1,
        }
    ],
    "short": [{"symbol": _SYM, "avgPrice": "0.04937", "size": "250", "positionIdx": 2}],
}


def _line(*, ts_utc: str, event_type: str, payload: dict) -> dict:
    return {
        "ts_utc": ts_utc,
        "mono_ms": 0.0,
        "event_id": f"hlm-ev-tg30-fixture-{event_type}-{ts_utc[:19]}",
        "stage": "bybit_rest",
        "event_type": event_type,
        "trace_mode": "FULL",
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "payload": payload,
    }


def main() -> None:
    out = Path(__file__).with_name("tg30_native_exit_bind_trace_excerpt_v1.json")
    before = [_HEDGE_STOP_BEFORE]
    after = [_HEDGE_STOP_BEFORE, _LONG_TP_AFTER]
    rows = [
        _line(
            ts_utc="2026-12-20T17:01:13.892Z",
            event_type="bybit_response",
            payload={
                "method": "GET",
                "path": "/v5/order/realtime",
                "response": {"retCode": 0, "retMsg": "OK", "result": {"list": before}},
            },
        ),
        _line(
            ts_utc="2026-12-20T17:01:24.992Z",
            event_type="bybit_response",
            payload={
                "method": "GET",
                "path": "/v5/order/realtime",
                "response": {"retCode": 0, "retMsg": "OK", "result": {"list": after}},
            },
        ),
        _line(
            ts_utc="2026-12-20T17:01:24.155Z",
            event_type="reconcile_positions_outcome",
            payload={"ok": True, "positions_preview": _POS_PREVIEW},
        ),
    ]
    out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    print(out, "lines", len(rows))


if __name__ == "__main__":
    main()