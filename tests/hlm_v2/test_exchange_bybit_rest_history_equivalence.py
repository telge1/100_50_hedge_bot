"""History normalization equivalence vs legacy authorities."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from hlm.exchange.bybit.rest.normalize import dedupe_execution_rows

_REPO = Path(__file__).resolve().parents[2]
_FIX = Path(__file__).resolve().parent / "fixtures" / "exchange"
_DASH = _REPO / "dashboard"
if str(_DASH) not in sys.path:
    sys.path.insert(0, str(_DASH))

from research_charts.hlm_live_close_rest_hedge_fill_ref_v1 import (  # noqa: E402
    dedupe_execution_rows as legacy_dedupe,
)


def _order_history_oracle(payload: dict, *, symbol: str) -> dict:
    """Inlined ``fetch_order_history_readonly`` success shape."""
    sym = symbol.upper()
    rows = list((payload.get("result") or {}).get("list") or [])
    return {"ok": True, "symbol": sym, "orders": rows, "order_writes_disabled": True}


def test_dedupe_executions_matches_legacy() -> None:
    rows = json.loads((_FIX / "execution_fills_multi.json").read_text())["list"]
    dup_rows = rows + [dict(rows[0])]
    v2_out, v2_sup = dedupe_execution_rows(dup_rows, symbol="DOGEUSDT", order_id="ord-partial-1")
    leg_out, leg_sup = legacy_dedupe(dup_rows, symbol="DOGEUSDT", order_id="ord-partial-1")
    assert len(v2_out) == len(leg_out) == 2
    assert v2_sup == leg_sup == 1


def test_order_history_legacy_shape() -> None:
    from hlm.exchange.bybit.rest import (
        BybitRestSnapshotPort,
        FakeBybitRestTransport,
        HistoryQueryScope,
        PrivateAuthOutcome,
        PrivateReadAuthStatus,
        TransportEnvelope,
        history_scope_key,
    )

    payload = json.loads((_FIX / "order_history_partial.json").read_text(encoding="utf-8"))
    scope = HistoryQueryScope(symbol="DOGEUSDT", order_id="ord-partial-1", limit=10)
    transport = FakeBybitRestTransport(
        order_history={history_scope_key(scope): TransportEnvelope(ok=True, payload=payload)}
    )

    class _Auth:
        def probe(self) -> PrivateReadAuthStatus:
            return PrivateReadAuthStatus(
                outcome=PrivateAuthOutcome.AUTHENTICATED,
                private_read_enabled=True,
            )

    out = BybitRestSnapshotPort(transport).read_order_history(_Auth(), scope)
    oracle = _order_history_oracle(payload, symbol="DOGEUSDT")
    v2 = out.to_legacy_dict()
    assert v2["ok"] is True
    assert v2["orders"] == oracle["orders"]