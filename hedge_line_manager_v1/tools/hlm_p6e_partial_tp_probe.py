#!/usr/bin/env python3
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PY = REPO / "dashboard/.venv_test/bin/python3"
HARNESS = REPO / "dashboard/research_charts/scripts/hlm_p6e_lifecycle_harness_v1.py"
SYM = "DOGEUSDT"
SETUP = "hlm-dogeusdt-p5-incident-e2e"


def api(base, method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        base + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def main():
    tmp = tempfile.mkdtemp(prefix="p6e-probe-")
    port = 3397
    env = os.environ.copy()
    pools = REPO.parent / "pools+ob+delta_bot"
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
    err_path = Path(tmp) / "harness.err"
    proc = subprocess.Popen(
        [str(PY), str(HARNESS), "--port", str(port), "--root", tmp],
        cwd=str(REPO),
        env=env,
        stderr=err_path.open("w"),
    )
    base = f"http://127.0.0.1:{port}"
    time.sleep(4)
    try:
        print("health", api(base, "GET", "/api/health"))
        api(base, "POST", "/api/research/hlm/sim/entry/prepare", {"symbol": SYM, "qty": "500", "order_type": "Market"})
        for action, px, direction in [
            ("hedge_open_50", 0.04922, "down"),
            ("hedge_close_25", 0.04908, "up"),
            ("re_hedge_50", 0.04865, "down"),
        ]:
            _, ph = api(base, "POST", "/api/research/e2e/place-hline", {"symbol": SYM, "price": px, "timeframe": "5m"})
            did = ph.get("drawing_id")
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
        api(base, "POST", "/api/research/hlm/live/start", {"symbol": SYM, "user_confirmed_real_start": True})
        api(base, "POST", "/api/research/e2e/ws-long-fill", {"qty": "500", "price": "0.04927"})
        for i in range(25):
            api(base, "POST", "/api/research/e2e/worker-tick", {"hedge_dispatch_only": i < 4})
            _, snap = api(base, "GET", "/api/research/e2e/session-snapshot")
            omap = snap.get("order_map") or {}
            if any(
                isinstance(v, dict) and v.get("hedge_action") == "hedge_open_50" and v.get("order_id")
                for v in omap.values()
            ):
                break
            time.sleep(0.2)
        api(base, "POST", "/api/research/e2e/ws-hedge-fill", {"exec_qty": "250"})
        for _ in range(35):
            api(base, "POST", "/api/research/e2e/worker-tick", {})
            _, snap = api(base, "GET", "/api/research/e2e/session-snapshot")
            omap = snap.get("order_map") or {}
            tp = next(
                (v for v in omap.values() if isinstance(v, dict) and v.get("hedge_action") == "hedge_close_25" and v.get("order_id")),
                None,
            )
            rh = next(
                (v for v in omap.values() if isinstance(v, dict) and v.get("hedge_action") == "re_hedge_50" and v.get("order_id")),
                None,
            )
            if tp and rh:
                print("tp_rh", tp.get("order_id"), rh.get("order_id"))
                break
            time.sleep(0.2)
        st, body = api(base, "POST", "/api/research/e2e/ws-partial-tp-fill", {"exec_qty": "125"})
        if isinstance(body, dict):
            _, snap = api(base, "GET", "/api/research/e2e/session-snapshot")
            cr = (snap.get("order_map") or {}).get("close_rest_auto_v1") or {}
            print(
                "partial_summary",
                body.get("close_rest_state"),
                cr.get("order_id"),
                (snap.get("lifecycle") or {}).get("close_rest_state"),
            )
        print("partial_tp", st, body[:1200] if isinstance(body, str) else body)
        cr_st, cr_body = api(base, "POST", "/api/research/e2e/ws-close-rest-fill", {"exec_qty": "125"})
        print("close_rest_fill", cr_st, cr_body[:800] if isinstance(cr_body, str) else cr_body)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        print("--- harness stderr ---")
        print(err_path.read_text()[-4000:] if err_path.is_file() else "(none)")


if __name__ == "__main__":
    main()