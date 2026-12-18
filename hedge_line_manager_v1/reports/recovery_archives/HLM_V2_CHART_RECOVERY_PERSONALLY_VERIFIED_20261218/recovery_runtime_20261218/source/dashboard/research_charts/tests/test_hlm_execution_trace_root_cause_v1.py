"""Root-cause trace coverage — REST flat chain + fast/accounting WS split (isolated)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_execution_trace_v1 import (
    central_trace_path,
    flush_execution_trace_for_tests,
    maybe_wrap_order_manager_for_trace,
    trace_metrics_snapshot,
)
from research_charts.hlm_fast_execution_v1 import classify_raw_execution
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_ws_entry_fill_v1 import match_execution_to_owned_session
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_reconcile_positions_normalize_v1 import normalize_reconcile_positions_bundle
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    yield tmp_path


def _trace_rows(env, sym: str, sid: str) -> list[dict]:
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol=sym, live_setup_id=sid)
    if not path.is_file():
        fallback = list((env / "trace").glob("*.jsonl"))
        assert fallback, "no trace jsonl"
        path = fallback[0]
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class _RestFailOM:
    """Minimal OM: HTTP failure → _get None → fetch_positions []."""

    def __init__(self) -> None:
        self.recv_window = "5000"
        self.api_key = "k"
        self.secret_key = "s"
        self.base_url = "https://api-testnet.bybit.com"
        self.last_post_error = None
        self._session = MagicMock()
        resp = MagicMock()
        resp.status_code = 503
        resp.text = '{"retCode":10016,"retMsg":"server error"}'
        resp.json.return_value = {"retCode": 10016, "retMsg": "server error"}
        self._session.get.return_value = resp

    def _sign(self, _payload: str) -> tuple[str, str]:
        return "sign", "1"

    def _get(self, path: str, params=None, timeout: int = 10, **kwargs):
        from urllib.parse import urlencode

        query = urlencode({k: v for k, v in (params or {}).items() if v is not None})
        _sig, _ts = self._sign(query)
        resp = self._session.get(f"{self.base_url}{path}", params=params, timeout=timeout)
        if resp.status_code != 200:
            self.last_get_outcome = {
                "path": path,
                "http_status": resp.status_code,
                "ok": False,
                "error_kind": "http_error",
            }
            return None
        data = resp.json()
        if data.get("retCode") != 0:
            self.last_get_outcome = {
                "path": path,
                "http_status": resp.status_code,
                "ok": False,
                "error_kind": "retcode_error",
                "ret_code": data.get("retCode"),
            }
            return None
        self.last_get_outcome = {"path": path, "http_status": 200, "ok": True, "error_kind": None}
        return data

    last_get_outcome = None

    def fetch_positions(self, symbol: str | None = None, category: str = "linear"):
        params = {"category": category}
        if symbol:
            params["symbol"] = symbol.upper()
        data = self._get("/v5/position/list", params)
        if not data:
            return []
        result = data.get("result") or {}
        return result.get("list", []) or []


def test_rest_none_empty_ok_true_flat_normalize_chain(env):
    from research_charts.hlm_execution_trace_v1 import bind_trace_context

    bind = {"symbol": "DOGEUSDT", "live_setup_id": "hlm-dogeusdt-t-live"}
    bind_trace_context(**bind)
    om = maybe_wrap_order_manager_for_trace(_RestFailOM())
    om.fetch_positions("DOGEUSDT")
    ex = HlmLiveRealExecutor(order_manager=om)
    rec = ex.reconcile_positions(symbol="DOGEUSDT")
    norm = normalize_reconcile_positions_bundle(rec, symbol="DOGEUSDT")
    assert rec.get("ok") is False
    assert norm.get("ok") is False
    assert norm.get("reason")
    flush_execution_trace_for_tests()
    assert trace_metrics_snapshot()["enqueued"] >= 4
    rows = _trace_rows(env, bind["symbol"], bind["live_setup_id"])
    types = {r.get("event_type") for r in rows}
    for required in (
        "bybit_transport",
        "bybit_method_return",
        "fetch_positions_return",
        "reconcile_positions_outcome",
        "positions_normalize",
        "positions_rest_chain",
    ):
        assert required in types, required


def test_fast_entry_accepts_order_id_fallback_worker_rejects_missing_link(env, tmp_path, monkeypatch):
    """Finding 2: fast entry can reconstruct link; worker ownership rejects empty orderLinkId."""
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path / "ud"))
    (tmp_path / "ud").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ud" / "hlm_symbol_setups.json").write_text(
        json.dumps({"DOGEUSDT": "hlm-doge-test"}), encoding="utf-8"
    )
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path = lambda: tmp_path / "ud" / "hlm_symbol_setups.json"

    setup = "hlm-doge-test"
    link = setup_order_link_id(setup, "live-entry", generation=26)
    sid = f"{setup}-live"
    session_doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "entry_order_link_generation": 26,
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "mapped-oid-g26", "order_link_id": link},
        },
    }
    fast_msg = {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": "g26-fast-1",
                "orderId": "mapped-oid-g26",
                "side": "Buy",
                "execQty": "500",
                "execPrice": "0.08",
                "execType": "Trade",
                "execTime": "1700000000001",
            }
        ],
    }
    from research_charts.hlm_execution_trace_v1 import bind_trace_context

    bind_trace_context(symbol="DOGEUSDT", live_setup_id=sid)
    seen: set[str] = set()
    raw = classify_raw_execution(fast_msg["data"][0], source="fast", seen_exec_ids=seen)
    assert raw is not None
    verdict = match_execution_to_owned_session(
        raw, symbol="DOGEUSDT", live_setup_id=sid, doc=session_doc
    )
    assert verdict.get("matched") is True
    engine = HlmWorkerEngine()
    rows = engine.ingest_ws_message(fast_msg)
    assert any(
        (r.get("ownership") or {}).get("reason") == "unknown_order_link"
        for r in rows
        if isinstance(r, dict)
    )
    flush_execution_trace_for_tests()
    types = {r.get("event_type") for r in _trace_rows(env, "DOGEUSDT", sid)}
    assert "ws_entry_match" in types
    assert types & {"ws_ownership_verdict", "ws_merge_status", "accounting_apply"}