"""Productive ingest must bind published observation identity (Phase 5b.8c follow-up)."""

from __future__ import annotations

import threading

import pytest

from hlm.persistence.session_revision import RealSessionPersistError
from hlm.positions.confirmed_runtime import clear_position_authority_store, ingest_position_hints
from hlm.positions.confirmed_store import confirmed_store_get_bundle
from hlm.positions.models import EvidenceScope
from hlm.reconciliation.position_authority_integration import (
    persist_authoritative_position_authority,
    update_position_authority_from_reconcile,
)
from hlm.reconciliation.reconciliation_runtime_ports import reconciliation_runtime_ports


@pytest.fixture(autouse=True)
def _clear_pa_store() -> None:
    clear_position_authority_store()
    yield
    clear_position_authority_store()


def test_ingest_position_hints_binds_caller_publication_without_store_reread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hlm.positions.confirmed_runtime as runtime_mod

    post_publish_gets: list[str] = []
    original_get = runtime_mod.confirmed_store_get_bundle

    def _counting_get(key: str):
        post_publish_gets.append(key)
        return original_get(key)

    monkeypatch.setattr(runtime_mod, "confirmed_store_get_bundle", _counting_get)
    sym, sid = "DOGEUSDT", "hlm-doge-hint-live"
    tg = 7
    scope = EvidenceScope(symbol=sym, live_setup_id=sid, trade_generation=tg)
    public = ingest_position_hints(
        symbol=sym,
        live_setup_id=sid,
        trade_generation=tg,
        ws_position_hint={"long_qty": "42", "source": "ws_position"},
    )
    stored = confirmed_store_get_bundle(scope.store_key())
    assert stored is not None
    assert public.get("current_long_qty") in ("42", "42.0") or str(public.get("current_long_qty")) == "42"
    assert public.get("observation_seq") == stored.get("observation_seq")
    assert len(post_publish_gets) == 1


def test_hint_ingest_interposition_does_not_steal_newer_publication_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hlm.positions.confirmed_runtime as runtime_mod
    import hlm.positions.confirmed_store as store_mod

    interposed = threading.Event()
    real_set = store_mod.confirmed_store_set_bundle

    def _interposing_set(key: str, bundle: dict, *, ts: float | None = None) -> int:
        seq = real_set(key, bundle, ts=ts)
        if not interposed.is_set():
            interposed.set()
            newer: dict = {"freshness": "hint_only", "current_long_qty": "99"}
            real_set(key, newer)
        return seq

    monkeypatch.setattr(runtime_mod, "confirmed_store_set_bundle", _interposing_set)
    sym, sid = "DOGEUSDT", "hlm-doge-interpose-live"
    tg = 8
    scope = EvidenceScope(symbol=sym, live_setup_id=sid, trade_generation=tg)
    public = ingest_position_hints(
        symbol=sym,
        live_setup_id=sid,
        trade_generation=tg,
        ws_position_hint={"long_qty": "10", "source": "ws_position"},
    )
    assert str(public.get("current_long_qty")) in ("10", "10.0")
    assert public.get("observation_seq") is not None
    stored = confirmed_store_get_bundle(scope.store_key())
    assert stored is not None
    assert str(stored.get("current_long_qty")) == "99"
    assert int(stored.get("observation_seq") or 0) > int(public.get("observation_seq") or 0)


def test_hint_ingest_persist_failure_invalidates_only_failed_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-hint-persist-live"
    tg = 8
    scope = EvidenceScope(symbol=sym, live_setup_id=sid, trade_generation=tg)
    failed_bundle = ingest_position_hints(
        symbol=sym,
        live_setup_id=sid,
        trade_generation=tg,
        ws_position_hint={"long_qty": "10", "source": "ws_position"},
    )
    assert failed_bundle.get("observation_seq") is not None

    newer = ingest_position_hints(
        symbol=sym,
        live_setup_id=sid,
        trade_generation=tg,
        ws_position_hint={"long_qty": "99", "source": "ws_position"},
    )
    assert str(newer.get("current_long_qty")) in ("99", "99.0")

    ports = reconciliation_runtime_ports()
    monkeypatch.setattr(ports, "load_real_session", lambda _s, _sid: {"state_revision": 1})
    monkeypatch.setattr(ports, "persist_real_session_patch", lambda *_a, **_k: (_ for _ in ()).throw(OSError("fail")))

    session = {"symbol": sym, "live_setup_id": sid, "trade_generation": tg, "state_revision": 1}
    with pytest.raises(RealSessionPersistError):
        persist_authoritative_position_authority(
            symbol=sym,
            live_setup_id=sid,
            session_doc=session,
            bundle=failed_bundle,
        )

    kept = confirmed_store_get_bundle(scope.store_key())
    assert kept is not None
    assert str(kept.get("current_long_qty")) == "99"
    assert kept.get("observation_seq") == newer.get("observation_seq")


def test_rest_fresh_ingest_binds_observation_on_publish(monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-rest-live"
    tg = 2
    scope = EvidenceScope(symbol=sym, live_setup_id=sid, trade_generation=tg)
    reconcile = {
        "ok": True,
        "positions": [{"symbol": sym, "side": "Buy", "size": "3", "positionIdx": 1}],
    }
    _norm, bundle = update_position_authority_from_reconcile(
        symbol=sym,
        live_setup_id=sid,
        trade_generation=tg,
        reconcile=reconcile,
    )
    assert bundle.get("freshness") == "fresh"
    stored = confirmed_store_get_bundle(scope.store_key())
    assert stored is not None
    assert bundle.get("observation_seq") == stored.get("observation_seq")
    assert bundle.get("trade_generation") == tg


def test_persist_rejects_stale_bundle_trade_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    sym, sid = "DOGEUSDT", "hlm-doge-gen-live"
    bundle = ingest_position_hints(
        symbol=sym,
        live_setup_id=sid,
        trade_generation=3,
        ws_position_hint={"long_qty": "1", "source": "ws_position"},
    )
    session = {"symbol": sym, "live_setup_id": sid, "trade_generation": 4}
    with pytest.raises(RealSessionPersistError, match="trade_generation"):
        persist_authoritative_position_authority(
            symbol=sym,
            live_setup_id=sid,
            session_doc=session,
            bundle=bundle,
        )