"""PA required persist failures must not leave session/store authoritative (5b.8a)."""

from __future__ import annotations

import pytest

from hlm.persistence.session_revision import RealSessionPersistError
from hlm.positions.confirmed_runtime import clear_position_authority_store
from hlm.positions.confirmed_store import confirmed_store_get_bundle, confirmed_store_set_bundle
from hlm.positions.models import EvidenceScope
from hlm.reconciliation.position_authority_integration import persist_authoritative_position_authority
from hlm.reconciliation.reconciliation_runtime_ports import reconciliation_runtime_ports


@pytest.fixture(autouse=True)
def _clear_pa_store() -> None:
    clear_position_authority_store()
    yield
    clear_position_authority_store()


def test_persist_failure_restores_session_and_confirmed_store(monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-test-live"
    tg = 3
    scope = EvidenceScope(symbol=sym, live_setup_id=sid, trade_generation=tg)
    prev_bundle = {"freshness": "fresh", "current_long_qty": "0", "long_state": "CONFIRMED_FLAT"}
    confirmed_store_set_bundle(scope.store_key(), prev_bundle)

    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": tg,
        "position_authority": dict(prev_bundle),
    }
    session_before = dict(session)
    new_bundle = {
        "freshness": "fresh",
        "current_long_qty": "500",
        "long_state": "CONFIRMED_ACTIVE",
        "short_state": "CONFIRMED_FLAT",
    }
    confirmed_store_set_bundle(scope.store_key(), new_bundle)

    ports = reconciliation_runtime_ports()

    def _fail_persist(*_a, **_k):
        raise OSError("simulated_disk_failure")

    monkeypatch.setattr(ports, "persist_real_session_patch", _fail_persist)

    with pytest.raises(RealSessionPersistError):
        persist_authoritative_position_authority(
            symbol=sym,
            live_setup_id=sid,
            session_doc=session,
            bundle=new_bundle,
            accounting={"long_qty": "500", "short_qty": "0"},
        )

    assert session.get("position_authority") == session_before.get("position_authority")
    assert confirmed_store_get_bundle(scope.store_key()) is None


def test_persist_failure_does_not_clobber_newer_disk_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-rev-live"
    tg = 4
    scope = EvidenceScope(symbol=sym, live_setup_id=sid, trade_generation=tg)
    new_bundle = {
        "freshness": "fresh",
        "current_long_qty": "500",
        "long_state": "CONFIRMED_ACTIVE",
        "short_state": "CONFIRMED_FLAT",
    }
    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": tg,
        "state_revision": 2,
        "position_authority": {"freshness": "fresh", "current_long_qty": "0"},
    }
    disk_session = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": tg,
        "state_revision": 5,
        "position_authority": {"freshness": "fresh", "current_long_qty": "100"},
        "writer": "concurrent",
    }
    ports = reconciliation_runtime_ports()
    monkeypatch.setattr(ports, "load_real_session", lambda _s, _sid: dict(disk_session))
    monkeypatch.setattr(ports, "persist_real_session_patch", lambda *_a, **_k: (_ for _ in ()).throw(OSError("fail")))

    with pytest.raises(RealSessionPersistError):
        persist_authoritative_position_authority(
            symbol=sym,
            live_setup_id=sid,
            session_doc=session,
            bundle=new_bundle,
        )

    assert session["state_revision"] == 5
    assert session.get("writer") == "concurrent"
    assert session["position_authority"]["current_long_qty"] == "100"
    assert confirmed_store_get_bundle(scope.store_key()) is None