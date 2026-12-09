"""P6E — complete trade lifecycle (Close Rest / Re-Hedge scenarios) via isolated harness."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import urllib.request
from decimal import Decimal
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
HARNESS = REPO / "dashboard/research_charts/scripts/hlm_p6e_lifecycle_harness_v1.py"
PY = REPO / "dashboard/.venv_test/bin/python3"
SETUP = "hlm-dogeusdt-p5-incident-e2e"
SYM = "DOGEUSDT"
P6E_EVIDENCE = (
    REPO
    / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_LIFECYCLE_RUNS"
)


def _api(base: str, method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        base + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if body is not None else {},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def _wait_health(base: str) -> None:
    for _ in range(160):
        try:
            if _api(base, "GET", "/api/health").get("e2e") == "hlm_p6e_lifecycle":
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
    port = 3340 + (int(time.time()) % 30)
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
        _wait_health(base)
        yield base, tmp, proc
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


def _place_hline(base: str, price: float) -> str:
    out = _api(base, "POST", "/api/research/e2e/place-hline", {"symbol": SYM, "price": price, "timeframe": "5m"})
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


def _run_through_hedge_and_tp_rh(base: str) -> dict:
    from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_ACTIVE
    from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF

    _api(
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
    start = _api(base, "POST", "/api/research/hlm/live/start", {"symbol": SYM, "user_confirmed_real_start": True})
    assert not start.get("blocked"), start
    _api(base, "POST", "/api/research/e2e/ws-long-fill", {"qty": "500", "price": "0.04927"})
    hedge_ok = False
    for i in range(28):
        _api(base, "POST", "/api/research/e2e/worker-tick", {"hedge_dispatch_only": i < 4})
        snap = _api(base, "GET", "/api/research/e2e/session-snapshot")
        omap = snap.get("order_map") or {}
        if any(isinstance(v, dict) and v.get("hedge_action") == "hedge_open_50" and v.get("order_id") for v in omap.values()):
            hedge_ok = True
            break
        time.sleep(0.2)
    assert hedge_ok, "hedge_order_missing"
    _api(base, "POST", "/api/research/e2e/ws-hedge-fill", {"exec_qty": "250"})
    tp_rh = False
    for _ in range(40):
        _api(base, "POST", "/api/research/e2e/worker-tick", {})
        snap = _api(base, "GET", "/api/research/e2e/session-snapshot")
        omap = snap.get("order_map") or {}
        tp = next((v for v in omap.values() if v.get("hedge_action") == "hedge_close_25" and v.get("order_id")), None)
        rh = next((v for v in omap.values() if v.get("hedge_action") == "re_hedge_50" and v.get("order_id")), None)
        if tp and rh:
            tp_rh = True
            break
        time.sleep(0.2)
    assert tp_rh, "tp_rh_bind_timeout"
    partial = _api(base, "POST", "/api/research/e2e/ws-partial-tp-fill", {"exec_qty": "125"})
    cr_ok = False
    snap_cr = {}
    for _ in range(20):
        snap_cr = _api(base, "GET", "/api/research/e2e/session-snapshot")
        lc = snap_cr.get("lifecycle") or {}
        cr_map = (snap_cr.get("order_map") or {}).get(CLOSE_REST_AUTO_LINE_REF) or {}
        if lc.get("close_rest_state") == CLOSE_REST_ACTIVE and cr_map.get("order_id"):
            cr_ok = True
            break
        _api(base, "POST", "/api/research/e2e/worker-tick", {})
        time.sleep(0.15)
    ex = _api(base, "GET", "/api/research/e2e/exchange-inspect")
    return {
        "start_ok": True,
        "partial_tp": partial,
        "close_rest_ok": cr_ok,
        "snap": snap_cr,
        "exchange": ex,
        "close_rest_ref": CLOSE_REST_AUTO_LINE_REF,
    }


@pytest.mark.timeout(180)
def test_p6e_close_rest_fills_first_then_rehedge_amend_and_fill(harness_proc):
    base, tmp, _proc = harness_proc
    _assign_live_hedge_setup(base)
    pre = _run_through_hedge_and_tp_rh(base)
    assert pre["close_rest_ok"], pre
    ex_before = pre["exchange"]
    rh_before = next(
        v for v in (pre["snap"].get("order_map") or {}).values() if v.get("hedge_action") == "re_hedge_50"
    )
    rh_oid_before = str(rh_before.get("order_id") or "")

    cr_fill = _api(base, "POST", "/api/research/e2e/ws-close-rest-fill", {"exec_qty": "125"})
    assert cr_fill.get("short_qty") == "0", cr_fill
    coord_b = cr_fill.get("rehedge_coordination") or {}
    rh_amend = coord_b.get("rehedge_qty_amend") or {}
    amend_qty = [
        a
        for a in (cr_fill.get("amend_log_tail") or ex_before.get("amend_log") or [])
        if str(a.get("orderId")) == rh_oid_before and a.get("qty") in ("250", 250)
    ]
    snap = _api(base, "GET", "/api/research/e2e/session-snapshot")
    rh_after = next(
        v for v in (snap.get("order_map") or {}).values() if v.get("hedge_action") == "re_hedge_50"
    )
    assert str(rh_after.get("order_id") or "") == rh_oid_before, rh_after
    rh_qty = str(rh_after.get("limit_qty") or rh_after.get("qty") or cr_fill.get("rehedge_qty") or "")
    qty_ok = rh_qty in ("250", "250.0") or rh_qty.startswith("250")
    if not qty_ok:
        try:
            qty_ok = Decimal(rh_qty.replace("—", "").strip() or "0") == Decimal("250")
        except Exception:
            qty_ok = False
    amend_writes = int(rh_amend.get("actual_exchange_writes") or 0)
    assert qty_ok or bool(amend_qty) or amend_writes > 0, {
        "rh_qty": rh_qty,
        "amend_qty": amend_qty,
        "rh_amend": rh_amend,
        "rh_after": rh_after,
    }
    rh_fill = _api(base, "POST", "/api/research/e2e/ws-rehedge-fill", {"exec_qty": "250"})
    assert Decimal(str(rh_fill.get("short_qty") or "0")) == Decimal("250"), rh_fill
    out = {
        "tmp": tmp,
        "scenario": "close_rest_fills_first",
        "cr_fill": cr_fill,
        "rh_amend_seen": bool(amend_qty) or rh_qty.startswith("250"),
        "rh_fill": rh_fill,
        "rh_oid_preserved": rh_oid_before,
    }
    P6E_EVIDENCE.mkdir(parents=True, exist_ok=True)
    (P6E_EVIDENCE / f"close_rest_fills_first_{int(time.time())}.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")


@pytest.mark.timeout(180)
def test_p6e_rehedge_fills_first_cancels_close_rest(harness_proc):
    base, tmp, _proc = harness_proc
    _assign_live_hedge_setup(base)
    pre = _run_through_hedge_and_tp_rh(base)
    assert pre["close_rest_ok"], pre
    cr_ref = pre["close_rest_ref"]
    cr_map_before = (pre["snap"].get("order_map") or {}).get(cr_ref) or {}
    cr_oid = str(cr_map_before.get("order_id") or "")

    rh_fill = _api(base, "POST", "/api/research/e2e/ws-rehedge-fill", {"exec_qty": "125"})
    assert Decimal(str(rh_fill.get("short_qty") or "0")) == Decimal("250"), rh_fill
    cancel_hits = [
        p
        for p in (rh_fill.get("amend_log_tail") or [])
        if str(p.get("orderId")) == cr_oid and str(p.get("action") or "").lower() == "cancel"
    ]
    ex = _api(base, "GET", "/api/research/e2e/exchange-inspect")
    open_oids = {str(r.get("orderId")) for r in (ex.get("conditional") or [])}
    snap = _api(base, "GET", "/api/research/e2e/session-snapshot")
    lc = snap.get("lifecycle") or {}
    out = {
        "tmp": tmp,
        "scenario": "rehedge_fills_first",
        "rh_fill": rh_fill,
        "cr_cancel_in_log": bool(cancel_hits),
        "cr_still_open": cr_oid in open_oids if cr_oid else False,
        "close_rest_state": lc.get("close_rest_state"),
        "long_qty": ex.get("long_qty"),
        "short_qty": ex.get("short_qty"),
    }
    P6E_EVIDENCE.mkdir(parents=True, exist_ok=True)
    (P6E_EVIDENCE / f"rehedge_fills_first_{int(time.time())}.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    assert out["short_qty"] == "250"
    coord_a = rh_fill.get("rehedge_coordination") or {}
    cr_cancel = coord_a.get("close_rest_cancel") or {}
    cancel_writes = int(cr_cancel.get("actual_exchange_writes") or 0)
    superseded = bool(lc.get("close_rest_superseded_by_rehedge"))
    terminal_cr = lc.get("close_rest_state") in (
        "CLOSE_REST_CANCELLED",
        "CLOSE_REST_FILLED",
        "CANCELLED",
        "FILLED",
    )
    assert cancel_writes > 0 or not out["cr_still_open"] or terminal_cr or superseded, out