"""OB200 bid/ask ratio for the isolated 3-month backtest.

The baseline backtester is not edited. This module only supplies the ratio
that ``sample_ob_bands`` and ``sample_ob1000_ratio`` return in the baseline:
bid notional in the 5 bps band divided by the ask notional. The numbers come
from ``orderbook_features_1s_v2`` (parser ``ob200_v3``, depth 200), using the
last valid second strictly before the requested time.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

_CLIENT: Any = None


def _client() -> Any:
    global _CLIENT
    if _CLIENT is None:
        from dotenv import load_dotenv
        from orderbook_analyse.orderbook_v2.ch_client import get_clickhouse_client

        load_dotenv("/home/telgenbuescher/projects/orderbook_analyse/.env", override=False)
        _CLIENT = get_clickhouse_client()
    return _CLIENT


def ob200_ratio(symbol: str, when: datetime | None = None, **_ignored: Any) -> float | None:
    """Same signature as the baseline OB readers. Extra kwargs are ignored."""
    if when is None:
        when = datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    when = when.astimezone(timezone.utc).replace(tzinfo=None)
    start = when - timedelta(seconds=30)
    rows = _client().query(
        """
        SELECT bid_notional_bps5, ask_notional_bps5
        FROM orderbook_analysis.orderbook_features_1s_v2
        WHERE symbol = {symbol:String}
          AND parser_version = 'ob200_v3'
          AND depth = 200
          AND is_valid = 1
          AND bucket_start < {when:DateTime64(3, 'UTC')}
          AND bucket_start >= {start:DateTime64(3, 'UTC')}
        ORDER BY bucket_start DESC
        LIMIT 1
        """,
        parameters={"symbol": symbol, "when": when, "start": start},
    ).result_rows
    if not rows:
        return None
    bid, ask = rows[0]
    if ask is None or float(ask) <= 0 or bid is None:
        return None
    return float(bid) / float(ask)
