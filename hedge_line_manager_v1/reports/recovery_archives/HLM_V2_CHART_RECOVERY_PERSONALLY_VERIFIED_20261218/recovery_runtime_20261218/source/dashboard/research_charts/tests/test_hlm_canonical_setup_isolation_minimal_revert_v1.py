"""Canonical setup isolation + minimal prepared-drag revert (g27-class regression)."""

from __future__ import annotations

import json
import sys
import time
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_live_drawing_ref_v1 import resolve_preview_drag_target, resolve_preview_line  # noqa: E402
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price  # noqa: E402
from research_charts.hlm_live_preview_sync_v1 import (  # noqa: E402
    assess_preview_sync,
    rebind_preview_action_lines_from_chart,
    sim_action_line_fingerprint,
)
from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot  # noqa: E402
from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview  # noqa: E402
from research_charts.hlm_live_transfer_v1 import collect_sim_hlines  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "hlm_canonical_setup_isolation_v1"
_CANON = "hlm-dogeusdt-baee881d"
_TEST = "hlm-doge-test"
_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}

_CHART_SEED = (
    (_CANON, "hedge_close_25", 0.04639, "down"),
    (_CANON, "hedge_open_50", 0.04613, "down"),
    (_CANON, "re_hedge_50", 0.04613, "down"),
    (_CANON, "initial_long_tp", 0.04452, "up"),
    (_TEST, "hedge_close_25", 0.04641, "down"),
    (_TEST, "hedge_open_50", 0.04658, "down"),
    (_TEST, "re_hedge_50", 0.04617, "down"),
)


def _price_snap(sym: str) -> LivePriceSnapshot:
    return LivePriceSnapshot(
        symbol=sym.upper(),
        last_price=Decimal("0.04678"),
        mark_price=Decimal("0.04678"),
        source="test",
        fetched_at=time.time(),
    )


def _tag_setup(ws, drawing_id: str, setup_id: str) -> None:
    d = ws.drawings.get_drawing(drawing_id)
    meta = dict(d.metadata or {})
    meta["hedge_setup_id"] = setup_id
    updated = ws._trp["dc_replace"](d, metadata=meta)
    ws.drawings.update_drawing(updated)
    ws.persist_drawings()


def _seed_dual_setup_chart(ws) -> dict[tuple[str, str], str]:
    ids: dict[tuple[str, str], str] = {}
    for setup, action, price, direction in _CHART_SEED:
        d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        lane = "live" if setup == _CANON else "sim"
        assign_hedge_action(
            ws,
            drawing_id=d.drawing_id,
            hedge_action=action,
            trigger_direction=direction,
            drawing_lane=lane,
        )
        if lane == "sim":
            _tag_setup(ws, d.drawing_id, setup)
        else:
            _tag_setup(ws, d.drawing_id, f"{setup}-live")
        ids[(setup, action)] = d.drawing_id
    return ids


def _preview_from_fixture(name: str, *, sim_map: dict[str, str]) -> dict:
    raw = json.loads((_FIXTURE / name).read_text(encoding="utf-8"))
    prev = deepcopy(raw)
    for row in prev.get("action_lines") or []:
        old = str(row.get("sim_drawing_id") or "")
        action = str(row.get("hedge_action") or "")
        if old and action:
            key = (_CANON, action)
            if key in sim_map:
                row["sim_drawing_id"] = sim_map[key]
    return prev


@pytest.fixture
def iso_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    (iso["sim"] / "hlm_symbol_setups.json").write_text(
        json.dumps({"DOGEUSDT": _CANON}),
        encoding="utf-8",
    )
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_linear_last_price_public",
        lambda _sym: Decimal("0.04678"),
    )
    for mod in (
        "research_charts.hlm_live_price_snapshot_v1",
        "research_charts.hlm_live_preview_drag_v1",
    ):
        monkeypatch.setattr(f"{mod}.fetch_live_price_snapshot", _price_snap)
    ws = reset_workspace_for_tests()
    ids = _seed_dual_setup_chart(ws)
    return {"ws": ws, "ids": ids, "preview_root": iso["preview"]}


def test_collect_sim_hlines_respects_registry_setup(iso_env):
    ws = iso_env["ws"]
    registry_default = collect_sim_hlines(ws, "DOGEUSDT")
    assert len(registry_default) == 0
    canon_live = collect_sim_hlines(ws, "DOGEUSDT", active_setup_id=f"{_CANON}-live")
    assert len(canon_live) == 4
    test_rows = collect_sim_hlines(ws, "DOGEUSDT", active_setup_id=_TEST)
    assert len(test_rows) == 3
    assert len(iso_env["ids"]) == 7
    actions_canon = {r["hedge_action"] for r in canon_live}
    assert actions_canon == {"hedge_close_25", "hedge_open_50", "re_hedge_50", "initial_long_tp"}


def test_rebind_ignores_alternate_setup_hlines(iso_env):
    ws = iso_env["ws"]
    ids = iso_env["ids"]
    preview = _preview_from_fixture("preview_deploy_rev216.json", sim_map=ids)
    save_preview(preview, root=iso_env["preview_root"])
    assert len(preview["action_lines"]) == 3
    rebind_preview_action_lines_from_chart(ws, preview, symbol="DOGEUSDT")
    assert len(preview["action_lines"]) == 3
    sim_ids = {str(r["sim_drawing_id"]) for r in preview["action_lines"]}
    assert ids[(_CANON, "hedge_open_50")] in sim_ids
    assert ids[(_TEST, "hedge_open_50")] not in sim_ids
    st = assess_preview_sync(ws, preview, symbol="DOGEUSDT")
    assert st["status"] == "SYNCED"


def test_unfiltered_collect_reproduces_polluted_rebind(iso_env, monkeypatch):
    ws = iso_env["ws"]
    ids = iso_env["ids"]
    preview = _preview_from_fixture("preview_deploy_rev216.json", sim_map=ids)

    def _visible_all(meta, *, active_setup_id=None):
        return True

    monkeypatch.setattr(
        "research_charts.hlm_hedge_service_v1._hedge_line_visible_for_active_setup",
        _visible_all,
    )
    rebind_preview_action_lines_from_chart(ws, preview, symbol="DOGEUSDT")
    assert len(preview["action_lines"]) >= 5


def test_resolve_preview_line_prefers_sim_drawing_id(iso_env):
    polluted = json.loads((_FIXTURE / "preview_polluted_rev226.json").read_text(encoding="utf-8"))
    dup_ref = "ll-654743eb16ca"
    rows = [r for r in polluted["action_lines"] if r.get("live_line_ref") == dup_ref]
    assert len(rows) == 2
    first_sim = str(rows[0]["sim_drawing_id"])
    row = resolve_preview_line(polluted, live_line_ref=dup_ref, sim_drawing_id=first_sim)
    assert row["sim_drawing_id"] == first_sim


def test_drag_rejects_alternate_setup_drawing(iso_env):
    ws = iso_env["ws"]
    ids = iso_env["ids"]
    preview = _preview_from_fixture("preview_deploy_rev216.json", sim_map=ids)
    test_open = ids[(_TEST, "hedge_open_50")]
    with pytest.raises(HlmHedgeValidationError, match="hedge setup mismatch"):
        resolve_preview_drag_target(ws, preview, {"sim_drawing_id": test_open})


def test_prepared_drag_rebinds_and_skips_async_full_validate(iso_env, monkeypatch):
    ws = iso_env["ws"]
    ids = iso_env["ids"]
    preview = _preview_from_fixture("preview_deploy_rev216.json", sim_map=ids)
    calls: list[str] = []

    def _no_schedule(*a, **k):
        calls.append("schedule_full_validate")
        return None

    monkeypatch.setattr(
        "research_charts.hlm_live_sync_coordinator_v1.schedule_full_validate",
        _no_schedule,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.save_preview",
        lambda *a, **k: None,
    )
    open_id = ids[(_CANON, "hedge_open_50")]
    out = preview_drag_update_price(
        ws,
        preview,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": open_id,
            "trigger_price": "0.04662",
            "revision": int(preview.get("revision") or 0),
        },
        preview_root=resolve_live_preview_dir(),
    )
    assert out["ok"] is True
    assert calls == []
    assert len(preview["action_lines"]) == 3
    open_rows = [r for r in preview["action_lines"] if r["hedge_action"] == "hedge_open_50"]
    assert len(open_rows) == 1
    assert open_rows[0]["trigger_price_exchange"] == "0.04662"


def test_fingerprint_matches_canonical_chart_only(iso_env):
    ws = iso_env["ws"]
    ids = iso_env["ids"]
    preview = _preview_from_fixture("preview_deploy_rev216.json", sim_map=ids)
    chart_fp = sim_action_line_fingerprint(ws, "DOGEUSDT", preview=preview)
    assert len(chart_fp) == 3
    rebind_preview_action_lines_from_chart(ws, preview, symbol="DOGEUSDT")
    from research_charts.hlm_live_preview_sync_v1 import preview_action_line_fingerprint

    assert preview_action_line_fingerprint(preview) == chart_fp


REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_canonical_setup_isolation_browser_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"


def test_canonical_setup_isolation_browser_e2e():
    import os
    import subprocess

    if not MJS.is_file():
        pytest.skip("canonical setup browser e2e missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env.setdefault(
        "POOLS_OB_DELTA_BOT_ROOT",
        str(REPO.parent / "pools+ob+delta_bot"),
    )
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=240,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-4000:]
    assert "HLM_CANONICAL_SETUP_ISOLATION_BROWSER_VERIFIED" in proc.stdout