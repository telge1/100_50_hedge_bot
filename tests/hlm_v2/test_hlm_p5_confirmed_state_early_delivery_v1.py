"""P5 Paket 1: confirmed re-hedge / close-rest durable before worker tail persist."""

from __future__ import annotations

import time
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from hlm.persistence.real_session_runtime_ports import install_real_session_runtime_ports
from hlm.persistence.real_session_store import load_real_session, resolve_real_exec_dir, save_real_session

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-p5-early-live"


@pytest.fixture
def session_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = resolve_real_exec_dir(default_parent=tmp_path)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITE", "1")
    install_real_session_runtime_ports(assert_hlm_state_write_allowed=lambda _p: None)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.resolve_real_exec_dir",
        lambda default_parent=None: root,
    )
    monkeypatch.setattr(
        "hlm.persistence.real_session_store.resolve_real_exec_dir",
        lambda default_parent=None: root,
    )
    save_real_session(
        {
            "symbol": _SYM,
            "live_setup_id": _SID,
            "trade_generation": 44,
            "entry_order_link_generation": 1,
            "state_revision": 1,
            "order_map": {},
            "hedge_lifecycle_p1hfg": {},
        },
        root=root,
    )
    return root


def _executor_with_rows(after_rows: list[dict]) -> MagicMock:
    ex = MagicMock()
    ex.reconcile_positions = MagicMock(return_value={})

    class _OM:
        def fetch_open_orders(self, symbol, category="linear"):
            return list(after_rows)

    ex._om_or_load = lambda: _OM()
    return ex


def test_rehedge_bind_persists_order_map_before_worker_tail(
    session_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from research_charts.hlm_hedge_lifecycle_v1 import REHEDGE_ACTIVE
    from research_charts.hlm_live_rehedge_bind_v1 import bind_rehedge_after_create

    ref = "rehedge-line-1"
    after = [
        {
            "orderId": "rh-oid-9001",
            "orderLinkId": "h:bb:link:rh1",
            "qty": "125",
            "triggerPrice": "0.04850",
        }
    ]
    session = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "entry_order_link_generation": 1,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {},
    }
    line = {
        "hedge_action": "re_hedge_50",
        "sim_drawing_id": "d-rh",
        "order_link_id": "h:bb:link:rh1",
    }

    def _blocked_worker_tail(*_a, **_k):
        raise AssertionError("worker tail persist must not be required for dashboard read")

    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        _blocked_worker_tail,
    )

    t0 = time.perf_counter()
    out = bind_rehedge_after_create(
        session_doc=session,
        preview=None,
        live_line_ref=ref,
        line=line,
        expected_qty=Decimal("125"),
        expected_trigger=Decimal("0.04850"),
        executor=_executor_with_rows(after),
        symbol=_SYM,
        open_orders_before=[{"orderId": "stale-hedge-row"}],
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert out.get("bound") is True
    assert out.get("authoritative_binding_persist", {}).get("persisted") is True
    disk = load_real_session(_SYM, _SID, root=session_env)
    assert disk is not None
    assert disk["order_map"][ref]["order_id"] == "rh-oid-9001"
    assert disk["hedge_lifecycle_p1hfg"]["rehedge_state"] == REHEDGE_ACTIVE
    assert disk["state_revision"] >= 2
    assert elapsed_ms < 5000


def test_close_rest_bind_persists_before_worker_tail(
    session_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_ACTIVE
    from research_charts.hlm_live_close_rest_bind_v1 import bind_close_rest_after_create
    from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF

    after = [
        {
            "orderId": "cr-oid-8001",
            "orderLinkId": "h:bb:link:cr1",
            "qty": "125",
            "triggerPrice": "0.04834",
            "side": "Buy",
            "positionIdx": 2,
            "reduceOnly": True,
        }
    ]
    session = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "entry_order_link_generation": 1,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {},
    }

    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("worker blocked")),
    )

    out = bind_close_rest_after_create(
        session_doc=session,
        live_line_ref=CLOSE_REST_AUTO_LINE_REF,
        expected_qty=Decimal("125"),
        expected_trigger=Decimal("0.04834"),
        executor=_executor_with_rows(after),
        symbol=_SYM,
        open_orders_before=[{"orderId": "stale-cr-row", "side": "Buy", "positionIdx": 2, "reduceOnly": True}],
    )
    assert out.get("bound") is True
    assert out.get("authoritative_binding_persist", {}).get("persisted") is True
    disk = load_real_session(_SYM, _SID, root=session_env)
    assert disk is not None
    assert disk["order_map"][CLOSE_REST_AUTO_LINE_REF]["order_id"] == "cr-oid-8001"
    assert disk["hedge_lifecycle_p1hfg"]["close_rest_state"] == CLOSE_REST_ACTIVE


def test_unresolved_rehedge_bind_does_not_persist(session_env: Path) -> None:
    from research_charts.hlm_live_rehedge_bind_v1 import bind_rehedge_after_create

    ref = "rehedge-line-miss"
    session = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "entry_order_link_generation": 1,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {},
    }
    line = {"hedge_action": "re_hedge_50", "order_link_id": "missing-link"}
    before_disk_rev = int(load_real_session(_SYM, _SID, root=session_env)["state_revision"])

    out = bind_rehedge_after_create(
        session_doc=session,
        preview=None,
        live_line_ref=ref,
        line=line,
        expected_qty=Decimal("125"),
        expected_trigger=Decimal("0.04850"),
        executor=_executor_with_rows([]),
        symbol=_SYM,
        open_orders_before=[],
    )
    assert out.get("bound") is False
    assert "authoritative_binding_persist" not in out
    disk = load_real_session(_SYM, _SID, root=session_env)
    assert disk is not None
    assert ref not in (disk.get("order_map") or {})
    assert int(disk["state_revision"]) == before_disk_rev


def test_generation_and_revision_preserved_on_early_persist(session_env: Path) -> None:
    from research_charts.hlm_live_rehedge_bind_v1 import bind_rehedge_after_create

    ref = "rehedge-line-gen"
    session = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 44,
        "entry_order_link_generation": 7,
        "order_map": {},
        "hedge_lifecycle_p1hfg": {},
    }
    after = [
        {
            "orderId": "rh-gen-1",
            "orderLinkId": "h:bb:link:gen",
            "qty": "50",
            "triggerPrice": "0.04000",
        }
    ]
    bind_rehedge_after_create(
        session_doc=session,
        preview=None,
        live_line_ref=ref,
        line={"hedge_action": "re_hedge_50", "order_link_id": "h:bb:link:gen"},
        expected_qty=Decimal("50"),
        expected_trigger=Decimal("0.04000"),
        executor=_executor_with_rows(after),
        symbol=_SYM,
        open_orders_before=[{"orderId": "stale-gen-row"}],
    )
    disk = load_real_session(_SYM, _SID, root=session_env)
    assert disk is not None
    assert disk["trade_generation"] == 44
    assert disk["order_map"][ref]["generation"] == 7
    assert int(disk["state_revision"]) == 2