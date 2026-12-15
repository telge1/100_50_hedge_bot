"""Regression: clean-start persist must fail closed on post-preflight disk execution drift."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_real_clean_start_v1 import (
    assess_automatic_clean_start_before_real_trade,
    capture_clean_start_disk_observation_anchor,
    persist_automatic_clean_start_session,
)
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT

_PRIMARY = (
    pytest.param("long", id="LONG_PRIMARY"),
    pytest.param("short", id="SHORT_PRIMARY"),
)


@pytest.fixture
def clean_start_disk_env(tmp_path, monkeypatch):
    from hlm.persistence.real_session_runtime_ports import install_real_session_runtime_ports
    from hlm.persistence.real_session_store import (
        load_real_session,
        mutate_real_session,
        resolve_real_exec_dir,
        save_real_session,
    )

    root = resolve_real_exec_dir(default_parent=tmp_path)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITE", "1")
    install_real_session_runtime_ports(assert_hlm_state_write_allowed=lambda _p: None)
    return {
        "root": root,
        "save": save_real_session,
        "load": load_real_session,
        "mutate": mutate_real_session,
    }


def _flat_base(sym: str, sid: str, tg: int, *, primary_side: str) -> dict[str, Any]:
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": tg,
        "state_revision": 3,
        "primary_side": primary_side,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "order_map": {},
    }


def _persist_clean(
    sym: str,
    sid: str,
    tg: int,
    *,
    root: Path,
    primary_side: str,
    load,
    preflight_anchor: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cleaned = _flat_base(sym, sid, tg, primary_side=primary_side)
    if preflight_anchor is None:
        disk = load(sym, sid, root=root) or cleaned
        preflight_anchor = capture_clean_start_disk_observation_anchor(
            disk,
            preflight_long_qty=Decimal("0"),
            preflight_short_qty=Decimal("0"),
        )
    return persist_automatic_clean_start_session(
        cleaned,
        symbol=sym,
        live_setup_id=sid,
        cleared_fields=["order_map", "confirmed_position_snapshot", "position_authority"],
        root=root,
        preflight_anchor=preflight_anchor,
    )


@pytest.mark.parametrize("primary_side", _PRIMARY)
def test_persist_rejects_concurrent_order_binding_after_preflight(
    clean_start_disk_env, primary_side: str
) -> None:
    from hlm.persistence.session_revision import RealSessionPersistError

    sym, sid = "DOGEUSDT", f"hlm-cleanstart-race-omap-{primary_side}-live"
    root: Path = clean_start_disk_env["root"]
    clean_start_disk_env["save"](_flat_base(sym, sid, 21, primary_side=primary_side), root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        clean_start_disk_env["load"](sym, sid, root=root) or {},
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )

    def _race(doc: dict) -> None:
        doc["order_map"] = {LIVE_ENTRY_REF: {"order_id": "post-preflight", "exchange_status": "New"}}

    clean_start_disk_env["mutate"](sym, sid, _race, root=root)
    before = clean_start_disk_env["load"](sym, sid, root=root)
    assert before and before.get("order_map")

    with pytest.raises(RealSessionPersistError, match="concurrent_active_execution_on_disk"):
        _persist_clean(
            sym,
            sid,
            22,
            root=root,
            primary_side=primary_side,
            load=clean_start_disk_env["load"],
            preflight_anchor=anchor,
        )

    after = clean_start_disk_env["load"](sym, sid, root=root)
    assert after is not None
    assert after.get("order_map") == before.get("order_map")
    assert int(after.get("trade_generation") or 0) == 21


@pytest.mark.parametrize("primary_side", _PRIMARY)
def test_persist_rejects_concurrent_pending_snapshot(clean_start_disk_env, primary_side: str) -> None:
    from hlm.persistence.session_revision import RealSessionPersistError

    sym, sid = "DOGEUSDT", f"hlm-cleanstart-race-snap-{primary_side}-live"
    root = clean_start_disk_env["root"]
    clean_start_disk_env["save"](_flat_base(sym, sid, 21, primary_side=primary_side), root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        clean_start_disk_env["load"](sym, sid, root=root) or {},
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )

    def _race(doc: dict) -> None:
        doc["confirmed_position_snapshot"] = {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "pending_rest",
            "trade_generation": 21,
            "pending_execution_ids": ["exec-race-1"],
        }

    clean_start_disk_env["mutate"](sym, sid, _race, root=root)

    with pytest.raises(RealSessionPersistError, match="concurrent_pending_reconciliation_snapshot"):
        _persist_clean(
            sym,
            sid,
            22,
            root=root,
            primary_side=primary_side,
            load=clean_start_disk_env["load"],
            preflight_anchor=anchor,
        )

    after = clean_start_disk_env["load"](sym, sid, root=root)
    assert after is not None
    assert after["confirmed_position_snapshot"]["status"] == "pending_rest"
    assert int(after.get("trade_generation") or 0) == 21


@pytest.mark.parametrize("primary_side", _PRIMARY)
def test_persist_rejects_conflicting_position_authority(clean_start_disk_env, primary_side: str) -> None:
    from hlm.persistence.session_revision import RealSessionPersistError

    sym, sid = "DOGEUSDT", f"hlm-cleanstart-race-pa-{primary_side}-live"
    root = clean_start_disk_env["root"]
    clean_start_disk_env["save"](_flat_base(sym, sid, 21, primary_side=primary_side), root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        clean_start_disk_env["load"](sym, sid, root=root) or {},
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )

    def _race(doc: dict) -> None:
        doc["position_authority"] = {
            "symbol": sym,
            "live_setup_id": sid,
            "trade_generation": 21,
            "current_long_qty": "500",
            "current_short_qty": "0",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_FLAT,
            "conflicts": ["accounting_long_mismatch"],
        }

    clean_start_disk_env["mutate"](sym, sid, _race, root=root)

    with pytest.raises(RealSessionPersistError, match="concurrent_position_authority_conflict"):
        _persist_clean(
            sym,
            sid,
            22,
            root=root,
            primary_side=primary_side,
            load=clean_start_disk_env["load"],
            preflight_anchor=anchor,
        )

    after = clean_start_disk_env["load"](sym, sid, root=root)
    assert after is not None
    assert after.get("position_authority", {}).get("trade_generation") == 21


def test_persist_allows_unrelated_concurrent_metadata_update(clean_start_disk_env) -> None:
    sym, sid = "DOGEUSDT", "hlm-cleanstart-meta-only-live"
    root = clean_start_disk_env["root"]
    clean_start_disk_env["save"](_flat_base(sym, sid, 21, primary_side="long"), root=root)

    def _meta(doc: dict) -> None:
        doc["operator_annotation"] = "unrelated-preflight-note"
        doc["state_revision"] = 4

    anchor = capture_clean_start_disk_observation_anchor(
        clean_start_disk_env["load"](sym, sid, root=root) or {},
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )

    clean_start_disk_env["mutate"](sym, sid, _meta, root=root)
    out = _persist_clean(
        sym, sid, 22, root=root, primary_side="long", load=clean_start_disk_env["load"], preflight_anchor=anchor
    )
    after = clean_start_disk_env["load"](sym, sid, root=root)
    assert after is not None
    assert after.get("operator_annotation") == "unrelated-preflight-note"
    assert after.get("order_map") == {}
    assert int(after.get("trade_generation") or 0) >= 22
    assert out.get("trade_generation") == after.get("trade_generation")


def test_persist_allows_genuine_flat_historical_retirement(clean_start_disk_env) -> None:
    sym, sid = "DOGEUSDT", "hlm-cleanstart-historical-flat-live"
    root = clean_start_disk_env["root"]
    doc = _flat_base(sym, sid, 21, primary_side="long")
    doc["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": "confirmed",
        "trade_generation": 21,
        "long_qty": "0",
        "short_qty": "0",
    }
    doc["position_authority"] = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 21,
        "current_long_qty": "0",
        "current_short_qty": "0",
        "long_state": CONFIRMED_FLAT,
        "short_state": CONFIRMED_FLAT,
    }
    clean_start_disk_env["save"](doc, root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        doc,
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )
    _persist_clean(
        sym, sid, 22, root=root, primary_side="long", load=clean_start_disk_env["load"], preflight_anchor=anchor
    )
    after = clean_start_disk_env["load"](sym, sid, root=root)
    assert after is not None
    assert after.get("order_map") == {}
    assert int(after.get("trade_generation") or 0) >= 22


def test_repeated_clean_start_cycles_when_disk_stays_safe(clean_start_disk_env) -> None:
    sym, sid = "DOGEUSDT", "hlm-cleanstart-repeat-live"
    root = clean_start_disk_env["root"]
    clean_start_disk_env["save"](_flat_base(sym, sid, 10, primary_side="short"), root=root)
    for tg in (11, 12, 13):
        _persist_clean(sym, sid, tg, root=root, primary_side="short", load=clean_start_disk_env["load"])
        snap = clean_start_disk_env["load"](sym, sid, root=root)
        assert snap is not None
        assert int(snap.get("trade_generation") or 0) >= tg
        assert snap.get("order_map") == {}


@pytest.mark.parametrize("primary_side", _PRIMARY)
def test_persist_rejects_nonzero_confirmed_snapshot_at_session_tg(clean_start_disk_env, primary_side: str) -> None:
    from hlm.persistence.session_revision import RealSessionPersistError

    sym, sid = "DOGEUSDT", f"hlm-cleanstart-race-snapqty-{primary_side}-live"
    root = clean_start_disk_env["root"]
    doc = _flat_base(sym, sid, 21, primary_side=primary_side)
    doc["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": "confirmed",
        "trade_generation": 21,
        "long_qty": "500",
        "short_qty": "0",
        "rest_confirmation_seq": 2,
    }
    clean_start_disk_env["save"](doc, root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        doc,
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )

    with pytest.raises(RealSessionPersistError, match="concurrent_pending_reconciliation_snapshot"):
        _persist_clean(
            sym,
            sid,
            22,
            root=root,
            primary_side=primary_side,
            load=clean_start_disk_env["load"],
            preflight_anchor=anchor,
        )


@pytest.mark.parametrize("primary_side", _PRIMARY)
def test_persist_rejects_malformed_order_map_missing_status(clean_start_disk_env, primary_side: str) -> None:
    from hlm.persistence.session_revision import RealSessionPersistError

    sym, sid = "DOGEUSDT", f"hlm-cleanstart-race-omap-malformed-{primary_side}-live"
    root = clean_start_disk_env["root"]
    base = _flat_base(sym, sid, 21, primary_side=primary_side)
    base["order_map"] = {LIVE_ENTRY_REF: {"order_id": "orphan-no-status"}}
    clean_start_disk_env["save"](base, root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        base,
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )

    with pytest.raises(RealSessionPersistError, match="concurrent_active_execution_on_disk"):
        _persist_clean(
            sym,
            sid,
            22,
            root=root,
            primary_side=primary_side,
            load=clean_start_disk_env["load"],
            preflight_anchor=anchor,
        )


def test_assess_blocks_in_memory_owned_orders_despite_flat_rest(primary_side: str = "long") -> None:
    sym, sid = "DOGEUSDT", "hlm-doge-concurrent-live"
    sess = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 21,
        "primary_side": primary_side,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "live-concurrent-1", "exchange_status": "New"}},
    }
    gate = assess_automatic_clean_start_before_real_trade(
        sess,
        symbol=sym,
        live_setup_id=sid,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert gate.get("blocked") is True
    assert gate.get("reason") == "owned_non_terminal_orders"


@pytest.mark.parametrize("primary_side", _PRIMARY)
def test_assess_gate_blocks_for_primary_direction(primary_side: str) -> None:
    test_assess_blocks_in_memory_owned_orders_despite_flat_rest(primary_side)