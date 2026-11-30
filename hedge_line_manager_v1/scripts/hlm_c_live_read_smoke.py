#!/usr/bin/env python3
"""Server-side HLM-C-LIVE-READ smoke (read-only). No secrets in stdout."""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SYMBOL = "DOGEUSDT"

DASH = Path(__file__).resolve().parents[2] / "dashboard"
sys.path.insert(0, str(DASH))

os.environ.setdefault("HLM_DEV_MODE", "1")
os.environ.setdefault("HLM_PRIVATE_READ_ENABLED", "1")
os.environ.setdefault(
    "HLM_DEV_POOLS_ROOT",
    "/home/telgenbuescher/projects/pools+ob+delta_bot",
)


def _iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _public_instruments(symbol: str) -> dict[str, Any]:
    import requests

    url = f"https://api.bybit.com/v5/market/instruments-info?category=linear&symbol={symbol}"
    r = requests.get(url, timeout=15)
    data = r.json()
    out: dict[str, Any] = {
        "http_status": r.status_code,
        "retCode": data.get("retCode"),
        "retMsg": data.get("retMsg"),
    }
    if data.get("retCode") != 0:
        return out
    row = ((data.get("result") or {}).get("list") or [{}])[0]
    pf = row.get("priceFilter") or {}
    lot = row.get("lotSizeFilter") or {}
    leverage = row.get("leverageFilter") or {}
    out["instrument"] = {
        "symbol": row.get("symbol"),
        "status": row.get("status"),
        "priceScale": row.get("priceScale"),
        "tickSize": pf.get("tickSize"),
        "minPrice": pf.get("minPrice"),
        "qtyStep": lot.get("qtyStep"),
        "minOrderQty": lot.get("minOrderQty"),
        "maxMktOrderQty": lot.get("maxMktOrderQty") or leverage.get("maxMktOrderQty"),
        "minNotionalValue": lot.get("minNotionalValue"),
    }
    return out


def main() -> int:
    report: dict[str, Any] = {
        "ts_utc": _iso(),
        "symbol": SYMBOL,
        "gates": {},
        "endpoints": {},
        "hlm_module_checks": {},
        "order_sandbox": {},
    }

    from research_charts import hlm_dev_runtime_v1 as hlm_dev
    from research_charts.hlm_bybit_readonly_v1 import (
        HlmPrivateReadBlocked,
        assert_private_read_allowed,
        fetch_account_info,
        fetch_fee_rate,
        fetch_open_orders,
        fetch_positions,
        fetch_wallet_balance,
        private_read_status,
    )
    from research_charts.hlm_instrument_precision_v1 import get_instrument_meta

    report["gates"]["private_read_status"] = private_read_status()
    try:
        assert_private_read_allowed()
        report["gates"]["assert_private_read_allowed"] = "PASS"
    except HlmPrivateReadBlocked as exc:
        report["gates"]["assert_private_read_allowed"] = "BLOCKED"
        report["gates"]["blocked_reason"] = str(exc)
        print(json.dumps(report, indent=2))
        return 2

    report["order_sandbox"]["hlm_dev_mode"] = hlm_dev.dev_mode_enabled()
    report["order_sandbox"]["pools_root"] = str(hlm_dev.resolve_pools_root())

    for name, fn in (
        ("positions", lambda: fetch_positions(SYMBOL)),
        ("open_orders", lambda: fetch_open_orders(SYMBOL)),
        ("fee_rate", lambda: fetch_fee_rate(SYMBOL)),
        ("wallet_balance", lambda: fetch_wallet_balance()),
        ("account_info", lambda: fetch_account_info()),
    ):
        try:
            report["endpoints"][name] = fn()
        except Exception as exc:
            report["endpoints"][name] = {"ok": False, "error_type": type(exc).__name__, "error": str(exc)}

    pub = _public_instruments(SYMBOL)
    report["endpoints"]["instruments_info_public"] = pub
    meta = get_instrument_meta(SYMBOL, allow_fetch=True)
    report["hlm_module_checks"]["instrument_cache"] = meta
    if pub.get("instrument") and meta:
        report["hlm_module_checks"]["tick_match"] = (
            str(pub["instrument"].get("tickSize")) == str(meta.get("tick_size"))
        )

    long_n = len((report["endpoints"].get("positions") or {}).get("long") or [])
    short_n = len((report["endpoints"].get("positions") or {}).get("short") or [])
    report["hlm_module_checks"]["position_idx_split"] = {"long_rows": long_n, "short_rows": short_n}

    orders = (report["endpoints"].get("open_orders") or {}).get("orders") or []
    report["hlm_module_checks"]["open_order_count"] = len(orders)

    print(json.dumps(report, indent=2))
    ok = all(
        (report["endpoints"].get(k) or {}).get("ok")
        for k in ("positions", "open_orders", "fee_rate", "wallet_balance", "account_info")
        if isinstance(report["endpoints"].get(k), dict)
    )
    pub_ok = (report["endpoints"].get("instruments_info_public") or {}).get("retCode") == 0
    return 0 if ok and pub_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())