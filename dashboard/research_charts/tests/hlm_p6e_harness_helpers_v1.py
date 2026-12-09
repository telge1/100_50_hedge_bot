"""Shared P6E harness HTTP helpers."""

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
HARNESS = REPO / "dashboard/research_charts/scripts/hlm_p6e_lifecycle_harness_v1.py"
PY = REPO / "dashboard/.venv_test/bin/python3"
SETUP = "hlm-dogeusdt-p5-incident-e2e"
SYM = "DOGEUSDT"


def api(base: str, method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        base + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def wait_health(base: str) -> None:
    for _ in range(160):
        try:
            if api(base, "GET", "/api/health").get("e2e") == "hlm_p6e_lifecycle":
                return
        except OSError:
            pass
        time.sleep(0.25)
    pytest.fail("p6e_harness_health_timeout")


@pytest.fixture()
def harness_proc():
    if not HARNESS.is_file():
        pytest.skip("P6E harness missing")
    py = str(PY) if PY.is_file() else "python3"
    tmp = tempfile.mkdtemp(prefix="hlm-p6e-pytest-")
    port = 3350 + (int(time.time()) % 25)
    pools = Path(REPO).parent / "pools+ob+delta_bot"
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": f"{REPO}:{REPO}/dashboard:{pools}",
            "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1",
            "HLM_TEST_ALLOW_EXCHANGE_MOCK": "1",
            "HLM_E2E_P6B_ORIGINAL_DASHBOARD": "1",
            "HLM_E2E_P6E_LIFECYCLE": "1",
            "HLM_TRADE_COORDINATOR_ENFORCEMENT": "1",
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
        wait_health(base)
        yield base, tmp, proc
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


def assign_live_hedge_setup(base: str) -> None:
    api(base, "POST", "/api/research/hlm/sim/entry/prepare", {"symbol": SYM, "qty": "500", "order_type": "Market"})
    for action, px, direction in [
        ("hedge_open_50", 0.04922, "down"),
        ("hedge_close_25", 0.04908, "up"),
        ("re_hedge_50", 0.04865, "down"),
    ]:
        did = api(base, "POST", "/api/research/e2e/place-hline", {"symbol": SYM, "price": px, "timeframe": "5m"}).get(
            "drawing_id"
        )
        api(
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
        api(
            base,
            "POST",
            "/api/research/e2e/tag-hedge-setup",
            {"drawing_id": did, "hedge_setup_id": SETUP, "drawing_lane": "live"},
        )


def bootstrap_real_entry_hedge_tp_rh(base: str) -> dict:
    from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_ACTIVE
    from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF

    assign_live_hedge_setup(base)
    api(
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
    start = api(base, "POST", "/api/research/hlm/live/start", {"symbol": SYM, "user_confirmed_real_start": True})
    assert not start.get("blocked"), start
    api(base, "POST", "/api/research/e2e/ws-long-fill", {"qty": "500", "price": "0.04927"})
    for i in range(28):
        api(base, "POST", "/api/research/e2e/worker-tick", {"hedge_dispatch_only": i < 4})
        snap = api(base, "GET", "/api/research/e2e/session-snapshot")
        omap = snap.get("order_map") or {}
        if any(isinstance(v, dict) and v.get("hedge_action") == "hedge_open_50" and v.get("order_id") for v in omap.values()):
            break
        time.sleep(0.15)
    api(base, "POST", "/api/research/e2e/ws-hedge-fill", {"exec_qty": "250"})
    for _ in range(40):
        api(base, "POST", "/api/research/e2e/worker-tick", {})
        snap = api(base, "GET", "/api/research/e2e/session-snapshot")
        omap = snap.get("order_map") or {}
        tp = next((v for v in omap.values() if isinstance(v, dict) and v.get("hedge_action") == "hedge_close_25" and v.get("order_id")), None)
        rh = next((v for v in omap.values() if isinstance(v, dict) and v.get("hedge_action") == "re_hedge_50" and v.get("order_id")), None)
        if tp and rh:
            break
        time.sleep(0.2)
    assert tp and rh, "tp_rh_bind_timeout"
    partial = api(base, "POST", "/api/research/e2e/ws-partial-tp-fill", {"exec_qty": "125"})
    cr_ok = False
    snap_cr = {}
    for _ in range(24):
        snap_cr = api(base, "GET", "/api/research/e2e/session-snapshot")
        lc = snap_cr.get("lifecycle") or {}
        cr_map = (snap_cr.get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF) or {}
        if lc.get("close_rest_state") == CLOSE_REST_ACTIVE and cr_map.get("order_id"):
            cr_ok = True
            break
        api(base, "POST", "/api/research/e2e/worker-tick", {})
        time.sleep(0.12)
    return {"partial_tp": partial, "close_rest_ok": cr_ok, "snap": snap_cr}