"""PA required persist failures must not leave session/store authoritative (5b.8a/5b.8c)."""

from __future__ import annotations

import pytest

from hlm.persistence.session_revision import RealSessionPersistError
from hlm.positions.confirmed_runtime import clear_position_authority_store
from hlm.positions.confirmed_store import (
    confirmed_store_get_bundle,
    confirmed_store_set_bundle,
)
from hlm.positions.models import EvidenceScope
from hlm.reconciliation.position_authority_integration import persist_authoritative_position_authority
from hlm.reconciliation.post_fill_reconcile import STATUS_STALE
from hlm.reconciliation.reconciliation_runtime_ports import reconciliation_runtime_ports


@pytest.fixture(autouse=True)
def _clear_pa_store() -> None:
    clear_position_authority_store()
    yield
    clear_position_authority_store()


def test_persist_failure_restores_session_and_invalidates_observation(monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-test-live"
    tg = 3
    scope = EvidenceScope(symbol=sym, live_setup_id=sid, trade_generation=tg)
    new_bundle = {
        "freshness": "fresh",
        "current_long_qty": "500",
        "long_state": "CONFIRMED_ACTIVE",
        "short_state": "CONFIRMED_FLAT",
    }
    seq = confirmed_store_set_bundle(scope.store_key(), new_bundle)
    new_bundle["observation_seq"] = seq

    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": tg,
        "position_authority": {"freshness": "fresh", "current_long_qty": "0"},
    }
    session_before = {k: session[k] for k in session}

    ports = reconciliation_runtime_ports()
    monkeypatch.setattr(ports, "load_real_session", lambda _s, _sid: dict(session_before))
    monkeypatch.setattr(ports, "persist_real_session_patch", lambda *_a, **_k: (_ for _ in ()).throw(OSError("fail")))

    with pytest.raises(RealSessionPersistError):
        persist_authoritative_position_authority(
            symbol=sym,
            live_setup_id=sid,
            session_doc=session,
            bundle=new_bundle,
        )

    assert session.get("position_authority") == session_before.get("position_authority")
    assert confirmed_store_get_bundle(scope.store_key()) is None


def test_persist_failure_preserves_newer_store_observation(monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-seq-live"
    tg = 4
    scope = EvidenceScope(symbol=sym, live_setup_id=sid, trade_generation=tg)
    stale = {"freshness": "hint_only", "current_long_qty": "10"}
    stale_seq = confirmed_store_set_bundle(scope.store_key(), stale)
    stale["observation_seq"] = stale_seq
    confirmed_store_set_bundle(
        scope.store_key(),
        {"freshness": "fresh", "current_long_qty": "200", "long_state": "CONFIRMED_ACTIVE"},
    )

    session = {"symbol": sym, "live_setup_id": sid, "trade_generation": tg, "state_revision": 2}
    ports = reconciliation_runtime_ports()
    monkeypatch.setattr(ports, "load_real_session", lambda _s, _sid: {"state_revision": 2})
    monkeypatch.setattr(ports, "persist_real_session_patch", lambda *_a, **_k: (_ for _ in ()).throw(OSError("fail")))

    with pytest.raises(RealSessionPersistError):
        persist_authoritative_position_authority(
            symbol=sym,
            live_setup_id=sid,
            session_doc=session,
            bundle=stale,
        )

    kept = confirmed_store_get_bundle(scope.store_key())
    assert kept is not None
    assert kept.get("current_long_qty") == "200"


def test_persist_failure_disk_unreadable_invalidates_session(monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-disk-live"
    bundle = {"freshness": "fresh", "current_long_qty": "1", "observation_seq": 1}
    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 1,
        "state_revision": 1,
        "position_authority": {"freshness": "fresh"},
        "confirmed_position_snapshot": {"status": "confirmed"},
    }
    ports = reconciliation_runtime_ports()

    def _load_fail(_s, _sid):
        raise OSError("disk_unavailable")

    monkeypatch.setattr(ports, "load_real_session", _load_fail)
    monkeypatch.setattr(ports, "persist_real_session_patch", lambda *_a, **_k: (_ for _ in ()).throw(OSError("fail")))

    with pytest.raises(RealSessionPersistError):
        persist_authoritative_position_authority(
            symbol=sym,
            live_setup_id=sid,
            session_doc=session,
            bundle=bundle,
        )

    assert "position_authority" not in session
    assert session["confirmed_position_snapshot"]["status"] == STATUS_STALE


def test_persist_failure_does_not_clobber_newer_disk_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-rev-live"
    tg = 4
    new_bundle = {
        "freshness": "fresh",
        "current_long_qty": "500",
        "long_state": "CONFIRMED_ACTIVE",
        "short_state": "CONFIRMED_FLAT",
        "observation_seq": 1,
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


def test_persist_failure_malformed_disk_revision_still_marks_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-bad-rev-live"
    bundle = {
        "freshness": "fresh",
        "current_long_qty": "1",
        "observation_seq": 3,
        "trade_generation": 1,
    }
    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 1,
        "state_revision": 2,
        "position_authority": {"freshness": "fresh"},
        "confirmed_position_snapshot": {"status": "confirmed"},
    }
    ports = reconciliation_runtime_ports()
    monkeypatch.setattr(
        ports,
        "load_real_session",
        lambda _s, _sid: {"state_revision": "not-a-number", "trade_generation": 1},
    )
    monkeypatch.setattr(ports, "persist_real_session_patch", lambda *_a, **_k: (_ for _ in ()).throw(OSError("fail")))

    with pytest.raises(RealSessionPersistError):
        persist_authoritative_position_authority(
            symbol=sym,
            live_setup_id=sid,
            session_doc=session,
            bundle=bundle,
        )

    assert session["confirmed_position_snapshot"]["status"] == STATUS_STALE