"""P6A — canonical REAL worker lifecycle in isolated P5/P6 fake-exchange harness (no browser)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
HARNESS = REPO / "dashboard/research_charts/scripts/hlm_p5_production_chart_failure_harness_v1.py"
PY = REPO / "dashboard/.venv_test/bin/python3"
SETUP = "hlm-dogeusdt-p5-incident-e2e"
SYM = "DOGEUSDT"
P6A_EVIDENCE = (
    REPO
    / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6A_LIFECYCLE_RUNS"
)


def _api(base: str, method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        base + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read().decode())


def _wait_health(base: str, p6: bool) -> None:
    want = "hlm_p6_separation" if p6 else "hlm_p5_production_chart_failure"
    for _ in range(120):
        try:
            if _api(base, "GET", "/api/health").get("e2e") == want:
                return
        except OSError:
            pass
        time.sleep(0.25)
    pytest.fail("harness_health_timeout")


@pytest.fixture()
def harness_proc():
    if not HARNESS.is_file():
        pytest.skip("P5/P6 harness missing")
    py = str(PY) if PY.is_file() else "python3"
    tmp = tempfile.mkdtemp(prefix="hlm-p6a-pytest-")
    port = 3240 + (int(time.time()) % 40)
    pools = Path(REPO).parent / "pools+ob+delta_bot"
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": f"{REPO}:{REPO}/dashboard:{pools}",
            "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1",
            "HLM_TEST_ALLOW_EXCHANGE_MOCK": "1",
            "HLM_E2E_P6_SEPARATION": "1",
        }
    )
    proc = subprocess.Popen(
        [py, str(HARNESS), "--port", str(port), "--root", tmp],
        cwd=str(REPO),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        _wait_health(base, p6=True)
        yield base, tmp, proc
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


def _place_hline(base: str, price: float) -> str:
    out = _api(
        base,
        "POST",
        "/api/research/e2e/place-hline",
        {"symbol": SYM, "price": price, "timeframe": "5m"},
    )
    did = out.get("drawing_id")
    assert did, out
    return str(did)


def _assign_live_hedge_setup(base: str) -> None:
    _api(base, "POST", "/api/research/hlm/sim/entry/prepare", {"symbol": SYM, "qty": "500", "order_type": "Market"})
    for action, px, direction in [
        ("hedge_open_50", 0.04922, "down"),
        ("hedge_close_25", 0.04908, "up"),
        ("re_hedge_50", 0.04865, "down"),
    ]:
        did = _place_hline(base, px)
        _api(
            base,
            "POST",
            "/api/research/hlm/hedge/assign",
            {
                "drawing_id": did,
                "hedge_action": action,
                "trigger_direction": direction,
                "drawing_lane": "live",
            },
        )
        _api(
            base,
            "POST",
            "/api/research/e2e/tag-hedge-setup",
            {"drawing_id": did, "hedge_setup_id": SETUP, "drawing_lane": "live"},
        )


def _run_canonical_lifecycle(base: str) -> dict:
    prep = _api(
        base,
        "POST",
        "/api/research/hlm/live/preview/prepare",
        {
            "symbol": SYM,
            "planned_long_qty": "500",
            "entry_type": "Market",
            "readiness_variant": "B",
            "force_refresh": True,
        },
    )
    prep_body = prep.get("preview") or prep
    start = _api(base, "POST", "/api/research/hlm/live/start", {"symbol": SYM, "user_confirmed_real_start": True})
    assert not start.get("blocked"), start
    _api(base, "POST", "/api/research/e2e/ws-long-fill", {"qty": "500", "price": "0.04927"})
    hedge_ok = False
    last_tick = None
    for i in range(25):
        last_tick = _api(base, "POST", "/api/research/e2e/worker-tick", {"hedge_dispatch_only": i < 4})
        snap = _api(base, "GET", "/api/research/e2e/session-snapshot")
        lc = snap.get("lifecycle") or {}
        omap = snap.get("order_map") or {}
        if lc.get("hedge_order_id") or any(
            isinstance(v, dict) and v.get("hedge_action") == "hedge_open_50" for v in omap.values()
        ):
            hedge_ok = True
            break
        time.sleep(0.25)
    snap_f = _api(base, "GET", "/api/research/e2e/session-snapshot")
    ex = _api(base, "GET", "/api/research/e2e/exchange-inspect")
    iso = _api(base, "GET", "/api/research/e2e/isolation-proof")
    canon_ov = snap_f.get("canonical_hedge_open_real_overlay")
    overlays = snap_f.get("overlay_summary") or []
    hedge_real_ov = [o for o in overlays if o.get("hlm_exit_kind") == "hedge_open_real"]
    if canon_ov and (canon_ov.get("metadata") or {}).get("hlm_exit_kind") == "hedge_open_real":
        hedge_real_ov = hedge_real_ov + [canon_ov]
    return {
        "prep_action_lines": len(prep_body.get("action_lines") or []),
        "preparation_mode": (prep_body.get("strategy") or {}).get("preparation_mode"),
        "start_ok": bool(start.get("ok")),
        "real_session_active": bool(start.get("real_session_active")),
        "hedge_ok": hedge_ok,
        "order_map": snap_f.get("order_map"),
        "lifecycle": snap_f.get("lifecycle"),
        "exchange_posts": ex.get("posts"),
        "hedge_open_real_overlays": len(hedge_real_ov),
        "isolation": iso,
        "last_tick_reason": (last_tick or {}).get("tick", {}).get("reason"),
    }


@pytest.mark.timeout(120)
@pytest.mark.parametrize("run_idx", [0, 1, 2])
def test_p6a_canonical_worker_lifecycle_three_independent_runs(harness_proc, run_idx):
    base, tmp, _proc = harness_proc
    _assign_live_hedge_setup(base)
    out = _run_canonical_lifecycle(base)
    P6A_EVIDENCE.mkdir(parents=True, exist_ok=True)
    (P6A_EVIDENCE / f"run_{run_idx}_{int(time.time())}.json").write_text(
        json.dumps({"tmp": tmp, **out}, indent=2, default=str),
        encoding="utf-8",
    )
    assert out["prep_action_lines"] == 3, out
    assert out["preparation_mode"] == "full_hedge", out
    assert out["hedge_ok"], out
    assert out["isolation"].get("hlm_forbid_live_exchange_writes") == "1"
    omap = out["order_map"] or {}
    assert any(isinstance(v, dict) and v.get("hedge_action") == "hedge_open_50" for v in omap.values()), omap
    snap_after = _api(base, "GET", "/api/research/e2e/session-snapshot")
    cov = snap_after.get("canonical_hedge_open_real_overlay") or {}
    assert (cov.get("metadata") or {}).get("hlm_exit_kind") == "hedge_open_real", cov


def test_p6a_harness_hedge_assign_forwards_drawing_lane_blocks_without_live_lane(harness_proc):
    """Regression: omitting drawing_lane defaults to sim lane → entry_only preview → blocked start."""
    base, _tmp, _proc = harness_proc
    did = _place_hline(base, 0.04922)
    _api(
        base,
        "POST",
        "/api/research/hlm/hedge/assign",
        {
            "drawing_id": did,
            "hedge_action": "hedge_open_50",
            "trigger_direction": "down",
        },
    )
    _api(base, "POST", "/api/research/e2e/tag-hedge-setup", {"drawing_id": did, "hedge_setup_id": SETUP})
    prep = _api(
        base,
        "POST",
        "/api/research/hlm/live/preview/prepare",
        {
            "symbol": SYM,
            "planned_long_qty": "500",
            "entry_type": "Market",
            "readiness_variant": "B",
            "force_refresh": True,
        },
    )
    prev = prep.get("preview") or prep
    assert (prev.get("strategy") or {}).get("preparation_mode") == "entry_only"
    assert len(prev.get("action_lines") or []) == 0
    start = _api(base, "POST", "/api/research/hlm/live/start", {"symbol": SYM, "user_confirmed_real_start": True})
    assert start.get("blocked") is True
    assert start.get("reason") == "entry_only_hedge_confirm_required"