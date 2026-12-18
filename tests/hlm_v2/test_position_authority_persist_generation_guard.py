"""PA persist must not write bundle generation onto newer disk session (round 3)."""

from __future__ import annotations

import pytest

from hlm.persistence.real_session_store import persist_real_session_patch, save_real_session
from hlm.persistence.session_revision import RealSessionPersistError
from hlm.positions.confirmed_runtime import clear_position_authority_store, ingest_position_hints
from hlm.positions.confirmed_store import confirmed_store_get_bundle
from hlm.positions.models import EvidenceScope
from hlm.reconciliation.position_authority_integration import persist_authoritative_position_authority


@pytest.fixture(autouse=True)
def _clear_store() -> None:
    clear_position_authority_store()
    yield
    clear_position_authority_store()


def test_session_doc_none_rejects_newer_disk_generation(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from research_charts.hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_persistence_runtime_ports()
    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-gen-guard-live"
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "trade_generation": 2,
            "state_revision": 5,
            "position_authority": {"freshness": "fresh", "current_long_qty": "200"},
        },
        root=tmp_path,
    )
    scope = EvidenceScope(symbol=sym, live_setup_id=sid, trade_generation=1)
    bundle = ingest_position_hints(
        symbol=sym,
        live_setup_id=sid,
        trade_generation=1,
        ws_position_hint={"long_qty": "10", "source": "ws_position"},
    )
    assert bundle.get("trade_generation") == 1
    calls: list[dict] = []

    from hlm.reconciliation import position_authority_integration as pai

    real_persist = persist_real_session_patch

    def _recording_persist(symbol, live_setup_id, patch, **kwargs):
        calls.append({"patch": dict(patch), "kwargs": dict(kwargs)})
        return real_persist(symbol, live_setup_id, patch, root=tmp_path, **kwargs)

    monkeypatch.setattr(pai.reconciliation_runtime_ports(), "persist_real_session_patch", _recording_persist)

    with pytest.raises(RealSessionPersistError, match="trade_generation"):
        persist_authoritative_position_authority(
            symbol=sym,
            live_setup_id=sid,
            session_doc=None,
            bundle=bundle,
        )

    assert calls, "persist port should have been invoked with generation guard"
    assert calls[0]["kwargs"].get("expected_trade_generation") == 1
    assert "observation_seq" not in (calls[0]["patch"].get("position_authority") or {})
    disk = confirmed_store_get_bundle(scope.store_key())
    assert disk is None
    from research_charts.hlm_live_real_store_v1 import load_real_session

    session = load_real_session(sym, sid, root=tmp_path)
    assert session is not None
    assert session.get("trade_generation") == 2
    assert session["position_authority"]["current_long_qty"] == "200"


def test_concrete_expected_generation_rejects_unbound_disk(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports

    _wire_persistence_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-unbound-disk-live"
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "position_authority": {"freshness": "fresh"},
        },
        root=tmp_path,
    )
    from hlm.persistence.atomic_io import atomic_write_json, read_json
    from hlm.persistence.real_session_store import session_path

    path = session_path(sym, sid, root=tmp_path)
    raw = read_json(path) or {}
    raw.pop("trade_generation", None)
    atomic_write_json(path, raw)
    with pytest.raises(RealSessionPersistError, match="trade_generation"):
        persist_real_session_patch(
            sym,
            sid,
            {"position_authority": {"freshness": "fresh", "current_long_qty": "1"}},
            root=tmp_path,
            expected_trade_generation=1,
        )


def test_patch_strips_observation_seq_from_position_authority() -> None:
    from hlm.reconciliation.position_authority_integration import session_patch_from_position_authority

    patch = session_patch_from_position_authority(
        {
            "freshness": "hint_only",
            "current_long_qty": "1",
            "observation_seq": 99,
            "trade_generation": 1,
        }
    )
    pa = patch.get("position_authority") or {}
    assert "observation_seq" not in pa
    assert pa.get("current_long_qty") == "1"