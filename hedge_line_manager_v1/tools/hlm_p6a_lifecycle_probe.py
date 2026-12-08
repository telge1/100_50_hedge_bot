#!/usr/bin/env python3
"""Probe P5 vs P6 harness lifecycle (no browser)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HARNESS = REPO / "dashboard/research_charts/scripts/hlm_p5_production_chart_failure_harness_v1.py"
PY = REPO / "dashboard/.venv_test/bin/python3"
SETUP = "hlm-dogeusdt-p5-incident-e2e"
SYM = "DOGEUSDT"
PORT = int(os.environ.get("HLM_P6A_PROBE_PORT", "3231"))


def api(base: str, method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        base + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def wait_health(base: str, p6: bool) -> None:
    want = "hlm_p6_separation" if p6 else "hlm_p5_production_chart_failure"
    for _ in range(120):
        try:
            h = api(base, "GET", "/api/health")
            if h.get("e2e") == want:
                return
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError("health_timeout")


def make_hline(base: str, price: float) -> str:
    out = api(
        base,
        "POST",
        "/api/research/e2e/place-hline",
        {"symbol": SYM, "price": price, "timeframe": "5m"},
    )
    did = out.get("drawing_id")
    if not did:
        raise RuntimeError(f"hline_missing_{price}:{out}")
    return str(did)


def assign_flow(base: str, mode: str) -> None:
    api(base, "POST", "/api/research/hlm/sim/entry/prepare", {"symbol": SYM, "qty": "500", "order_type": "Market"})
    if mode == "p5":
        for action, px, direction in [
            ("hedge_open_50", 0.04922, "down"),
            ("hedge_close_25", 0.04908, "up"),
            ("re_hedge_50", 0.04865, "down"),
        ]:
            did = make_hline(base, px)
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
    else:
        did1 = make_hline(base, 0.04922)
        api(
            base,
            "POST",
            "/api/research/hlm/hedge/assign",
            {
                "drawing_id": did1,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "drawing_lane": "live",
            },
        )
        api(base, "POST", "/api/research/e2e/tag-hedge-setup", {"drawing_id": did1, "hedge_setup_id": SETUP})
        did2 = make_hline(base, 0.04722)
        api(
            base,
            "POST",
            "/api/research/hlm/hedge/assign",
            {
                "drawing_id": did2,
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "drawing_lane": "sim",
            },
        )
        for action, px, direction in [
            ("hedge_close_25", 0.04908, "up"),
            ("re_hedge_50", 0.04865, "down"),
        ]:
            did = make_hline(base, px)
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
            api(base, "POST", "/api/research/e2e/tag-hedge-setup", {"drawing_id": did, "hedge_setup_id": SETUP})


def run_lifecycle(base: str) -> dict:
    prep_out = api(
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
    snap0 = api(base, "GET", "/api/research/e2e/session-snapshot")
    fill = api(base, "POST", "/api/research/e2e/ws-long-fill", {"qty": "500", "price": "0.04927"})
    ticks = []
    hedge_ok = False
    for i in range(40):
        t = api(base, "POST", "/api/research/e2e/worker-tick", {"hedge_dispatch_only": i < 5})
        ticks.append(t)
        snap = api(base, "GET", "/api/research/e2e/session-snapshot")
        lc = snap.get("lifecycle") or {}
        omap = snap.get("order_map") or {}
        if lc.get("hedge_order_id") or any(
            isinstance(v, dict) and v.get("hedge_action") == "hedge_open_50" for v in omap.values()
        ):
            hedge_ok = True
            break
        time.sleep(0.4)
    snap_f = api(base, "GET", "/api/research/e2e/session-snapshot")
    ex = api(base, "GET", "/api/research/e2e/exchange-inspect")
    prep_prev = prep_out.get("preview") or {}
    return {
        "prep_action_lines": len(prep_prev.get("action_lines") or []),
        "prep_preparation_mode": (prep_prev.get("strategy") or {}).get("preparation_mode"),
        "start": start,
        "snap0_order_map": snap0.get("order_map"),
        "snap0_action_lines": len(snap0.get("action_lines") or []),
        "fill": fill,
        "hedge_ok": hedge_ok,
        "last_tick": ticks[-1] if ticks else None,
        "snap_final": snap_f,
        "exchange_posts": ex.get("posts") if isinstance(ex.get("posts"), int) else len(ex.get("posts") or ex.get("amend_log") or []),
        "conditional_count": len(ex.get("conditional") or []),
    }


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "p5"
    p6 = mode == "p6"
    tmp = tempfile.mkdtemp(prefix="hlm-p6a-probe-")
    pools = Path(REPO).parent / "pools+ob+delta_bot"
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": f"{REPO}:{REPO}/dashboard:{pools}",
            "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1",
            "HLM_TEST_ALLOW_EXCHANGE_MOCK": "1",
        }
    )
    if p6:
        env["HLM_E2E_P6_SEPARATION"] = "1"
    proc = subprocess.Popen(
        [str(PY), str(HARNESS), "--port", str(PORT), "--root", tmp],
        cwd=str(REPO),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base = f"http://127.0.0.1:{PORT}"
    try:
        wait_health(base, p6)
        assign_flow(base, mode)
        out = run_lifecycle(base)
        print(json.dumps({"mode": mode, "tmp": tmp, **out}, indent=2, default=str))
        return 0 if out["hedge_ok"] else 2
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())