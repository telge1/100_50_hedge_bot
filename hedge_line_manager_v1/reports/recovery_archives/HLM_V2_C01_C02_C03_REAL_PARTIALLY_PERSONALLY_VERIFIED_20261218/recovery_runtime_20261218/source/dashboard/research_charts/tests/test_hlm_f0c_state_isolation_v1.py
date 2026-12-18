"""HLM-F0C — manual simulation SSOT: panel, store, and chart overlays."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays
from research_charts.hlm_hedge_service_v1 import assign_hedge_action, hlm_status, list_hedge_lines
from research_charts.hlm_manual_sim_lab_v1 import ensure_bundle, ingest_manual_sim_fill, reset_bundle
from research_charts.hlm_exit_state_v1 import HlmExitLevelState, load_exit_state, save_exit_state
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry, sim_reset
from research_charts.hlm_position_simulation_v1 import resolve_simulation_snapshot
from research_charts.workspace_session import reset_workspace_for_tests


@pytest.fixture
def doge_iso(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    (tmp_path / "pools").mkdir()
    (tmp_path / "sim_lab").mkdir()
    monkeypatch.setattr(lab, "_LAB_DIR_FN", lambda: tmp_path / "sim_lab")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    from research_charts import hlm_setup_registry_v1 as reg_mod

    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    setup = f"hlm-f0c-{tmp_path.name.replace('/', '_')}"
    (ud / "hlm_symbol_setups.json").write_text(f'{{"DOGEUSDT": "{setup}"}}', encoding="utf-8")
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)
    ws = reset_workspace_for_tests()
    yield ws, setup
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)


def _hedge_open(ws, price: str = "0.05800"):
    trp = ws._trp
    d = trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")
    return d


def _overlay_kinds(ovs: list) -> set[str]:
    return {(o.get("metadata") or {}).get("hlm_exit_kind") for o in ovs}


def test_scenario_fixture_then_prepare_replaces_hlm_overlays(doge_iso):
    ws, setup = doge_iso
    snap = resolve_simulation_snapshot(symbol="DOGEUSDT", hedge_setup_id=setup)
    assert snap is not None
    assert snap.long_position is not None

    before = append_hlm_exit_overlays([], "DOGEUSDT", ws)
    assert "actual_long_avg" in _overlay_kinds(before)
    assert "combined_be" in _overlay_kinds(before)

    _hedge_open(ws)
    body = sim_prepare_entry(
        ws,
        {
            "symbol": "DOGEUSDT",
            "order_type": "Limit",
            "qty": "1000",
            "limit_price": "0.05773",
            "assumed_fill_price": "0.05773",
        },
    )
    assert body.get("ok") is True

    st = hlm_status(ws, symbol="DOGEUSDT")
    assert st["mode"] == "MANUAL_LAB_PREPARED"
    assert st["position"]["long_size"] == "0"
    assert st["position"]["short_size"] == "0"
    assert Decimal(st["pnl"]["total_net_pnl"]) == 0
    assert st["combined_be"]["calculation_status"] in ("projected", "pending_first_fill")

    after = append_hlm_exit_overlays(before, "DOGEUSDT", ws)
    kinds = _overlay_kinds(after)
    assert "long_limit_prepared" in kinds
    assert "projected_combined_be" in kinds
    assert "actual_long_avg" not in kinds
    assert "actual_short_avg" not in kinds
    assert "combined_be" not in kinds
    assert "long_tp" not in kinds
    assert "short_sl" not in kinds


def test_fill_states_overlay_lifecycle(doge_iso):
    ws, setup = doge_iso
    _hedge_open(ws)
    sim_prepare_entry(
        ws,
        {
            "symbol": "DOGEUSDT",
            "order_type": "Limit",
            "qty": "10000",
            "limit_price": "0.06000",
            "assumed_fill_price": "0.06000",
        },
    )
    b = ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)
    ingest_manual_sim_fill(
        bundle=b,
        hedge_action="main_long_open",
        fill_price=Decimal("0.06000"),
        qty=Decimal("10000"),
        partial=False,
        drawing_id=None,
        line_price=Decimal("0.06000"),
    )
    b = ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)
    st_b = hlm_status(ws, symbol="DOGEUSDT")
    ovs_b = append_hlm_exit_overlays([], "DOGEUSDT", ws)
    kinds_b = _overlay_kinds(ovs_b)
    assert st_b["mode"] == "MANUAL_LAB"
    assert Decimal(st_b["position"]["long_size"]) > 0
    assert Decimal(st_b["position"]["short_size"] or 0) == 0
    assert "actual_long_avg" in kinds_b
    assert "actual_short_avg" not in kinds_b
    assert "short_sl" not in kinds_b

    ingest_manual_sim_fill(
        bundle=b,
        hedge_action="hedge_open_50",
        fill_price=Decimal("0.05800"),
        qty=None,
        partial=False,
        drawing_id=None,
        line_price=Decimal("0.05800"),
    )
    st_c = hlm_status(ws, symbol="DOGEUSDT")
    ovs_c = append_hlm_exit_overlays([], "DOGEUSDT", ws)
    kinds_c = _overlay_kinds(ovs_c)
    assert Decimal(st_c["position"]["short_size"]) > 0
    assert "combined_be" in kinds_c
    assert "actual_short_avg" in kinds_c
    assert "long_tp" in kinds_c
    assert "short_sl" in kinds_c


def test_sim_reset_clears_status_exit_state_and_overlays(doge_iso):
    ws, setup = doge_iso
    b = ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)
    ingest_manual_sim_fill(
        bundle=b,
        hedge_action="main_long_open",
        fill_price=Decimal("0.06000"),
        qty=Decimal("10000"),
        partial=False,
        drawing_id=None,
        line_price=Decimal("0.06000"),
    )
    ingest_manual_sim_fill(
        bundle=b,
        hedge_action="hedge_open_50",
        fill_price=Decimal("0.05800"),
        qty=None,
        partial=False,
        drawing_id=None,
        line_price=Decimal("0.05800"),
    )
    save_exit_state(
        HlmExitLevelState(
            hedge_setup_id=setup,
            symbol="DOGEUSDT",
            long_tp_price=Decimal("0.061"),
            short_sl_price=Decimal("0.057"),
            applied_revision="t",
        )
    )
    assert load_exit_state(setup, symbol="DOGEUSDT") is not None
    st_live = hlm_status(ws, symbol="DOGEUSDT")
    assert st_live["mode"] == "MANUAL_LAB"
    assert "combined_be" in _overlay_kinds(append_hlm_exit_overlays([], "DOGEUSDT", ws))

    out = sim_reset(ws, "DOGEUSDT", confirmed=True)
    assert out.get("ok") is True
    assert out.get("simulation_lab_active") is False
    assert out.get("snapshot") is not None

    st = hlm_status(ws, symbol="DOGEUSDT")
    assert st["mode"] == "DRAFT"
    assert st["simulation"] is False
    assert Decimal(st["position"]["long_size"] or 0) == 0
    assert Decimal(st["position"]["short_size"] or 0) == 0
    assert st["combined_be"]["price"] is None
    assert st["exit_levels"]["long_tp_price"] is None
    assert load_exit_state(setup, symbol="DOGEUSDT") is None

    kinds = _overlay_kinds(append_hlm_exit_overlays([], "DOGEUSDT", ws))
    assert kinds.isdisjoint(
        {
            "actual_long_avg",
            "actual_short_avg",
            "combined_be",
            "long_tp",
            "short_sl",
        }
    )


def test_sim_reset_removes_sim_hedge_hlines_keeps_plain_hline(doge_iso):
    ws, setup = doge_iso
    trp = ws._trp
    plain = trp["make_hline"](symbol="DOGEUSDT", price=0.05055, created_on_timeframe="5m")
    ws.drawings.add_drawing(plain)
    ws.persist_drawings()
    plain_id = plain.drawing_id

    dup_ids = []
    for _ in range(3):
        d = trp["make_hline"](symbol="DOGEUSDT", price=0.11000, created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_close_rest", trigger_direction="up")
        dup_ids.append(d.drawing_id)

    assert len(list_hedge_lines(ws, symbol="DOGEUSDT")) == 3
    ids_before = {d.drawing_id for d in ws.drawings.get_drawings("DOGEUSDT", include_hidden=True)}

    out = sim_reset(ws, "DOGEUSDT", confirmed=True)
    assert out["removed_sim_hedge_lines"] == 3
    assert set(out["removed_drawing_ids"]) == set(dup_ids)
    assert list_hedge_lines(ws, symbol="DOGEUSDT") == []
    ids_after = {d.drawing_id for d in ws.drawings.get_drawings("DOGEUSDT", include_hidden=True)}
    assert plain_id in ids_after
    assert not (set(dup_ids) & ids_after)
    assert ids_after == ids_before - set(dup_ids)

    for _ in range(9):
        again = sim_reset(ws, "DOGEUSDT", confirmed=True)
        assert again["removed_sim_hedge_lines"] == 0
        assert again["removed_drawing_ids"] == []
    assert plain_id in {d.drawing_id for d in ws.drawings.get_drawings("DOGEUSDT", include_hidden=True)}


def test_sim_reset_purges_orphan_setup_hline(doge_iso):
    ws, _setup = doge_iso
    trp = ws._trp
    d = trp["make_hline"](symbol="DOGEUSDT", price=0.08, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_close_25", trigger_direction="down")
    stored = ws.drawings.get_drawing(d.drawing_id)
    meta = dict(stored.metadata or {})
    meta["hedge_setup_id"] = "hlm-dogeusdt-orphan-setup"
    ws.drawings.update_drawing(trp["dc_replace"](stored, metadata=meta))
    ws.persist_drawings()
    out = sim_reset(ws, "DOGEUSDT", confirmed=True)
    assert out["removed_sim_hedge_lines"] >= 1
    assert not any(
        (dd.metadata or {}).get("hedge_action")
        for dd in ws.drawings.get_drawings("DOGEUSDT", include_hidden=True)
        if dd.drawing_type == "hline"
    )