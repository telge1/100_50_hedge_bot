"""Unified LONG release-candidate safety — enforcement-on configuration audit (isolated)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
DASHBOARD = REPO / "dashboard"


def assert_coordinator_enforcement_on() -> None:
    from research_charts.hlm_trade_coordinator_v1 import trade_coordinator_enforcement_enabled

    assert trade_coordinator_enforcement_enabled() is True


SAFETY_MODULES_EXPLICIT_ENFORCEMENT = (
    "research_charts/tests/test_hlm_p6_ws6b_trace_driven_verification_v1.py",
    "research_charts/tests/test_hlm_trade_coordinator_p5_enforcement_v1.py",
    "research_charts/tests/test_hlm_separation_p6e_complete_trade_lifecycle_v1.py",
    "research_charts/tests/test_hlm_rehedge_after_tp_ack_staging_v1.py",
    "research_charts/tests/test_hlm_partial_tp_fill_close_rest_gate_v1.py",
)


def test_legacy_isolation_pins_coordinator_enforcement_off(tmp_path, monkeypatch):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.hlm_trade_coordinator_v1 import trade_coordinator_enforcement_enabled

    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso-check")
    assert trade_coordinator_enforcement_enabled() is False


@pytest.mark.parametrize("rel_path", SAFETY_MODULES_EXPLICIT_ENFORCEMENT)
def test_production_style_module_sets_enforcement_on(rel_path, tmp_path, monkeypatch):
    path = DASHBOARD / rel_path
    text = path.read_text(encoding="utf-8")
    assert "HLM_TRADE_COORDINATOR_ENFORCEMENT" in text and '"1"' in text, (
        f"{rel_path} must explicitly set HLM_TRADE_COORDINATOR_ENFORCEMENT=1 in fixture/env"
    )
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path / "pre")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    assert_coordinator_enforcement_on()


@pytest.mark.timeout(600)
def test_coordinator_enforced_ws6b_trace_suite():
    pools = Path(os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(REPO.parent / "pools+ob+delta_bot")))
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{DASHBOARD}:{pools}"
    env["HLM_TRADE_COORDINATOR_ENFORCEMENT"] = "1"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(DASHBOARD / "research_charts/tests/test_hlm_p6_ws6b_trace_driven_verification_v1.py"),
            str(DASHBOARD / "research_charts/tests/test_hlm_unified_long_release_candidate_s9_v1.py"),
            "-q",
            "--tb=short",
        ],
        cwd=str(DASHBOARD),
        env=env,
        capture_output=True,
        text=True,
        timeout=540,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0


@pytest.mark.timeout(600)
def test_p6e_lifecycle_harness_with_enforcement_on():
    pools = Path(os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(REPO.parent / "pools+ob+delta_bot")))
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": f"{REPO}:{DASHBOARD}:{pools}",
            "HLM_TRADE_COORDINATOR_ENFORCEMENT": "1",
            "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1",
            "HLM_TEST_ALLOW_EXCHANGE_MOCK": "1",
        }
    )
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(DASHBOARD / "research_charts/tests/test_hlm_separation_p6e_complete_trade_lifecycle_v1.py"),
            "-q",
            "-k",
            "close_rest",
            "--tb=short",
        ],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=540,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout[-4000:])
        sys.stderr.write(proc.stderr[-2000:])
    assert proc.returncode == 0


@pytest.mark.timeout(1200)
def test_p6d_browser_amend_reject_and_refresh():
    mjs = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6d_productive_pointer_browser_e2e.mjs"
    node = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"
    if not mjs.is_file():
        pytest.skip("P6D browser harness missing")
    if not node.is_file():
        pytest.skip("node v22 not installed")
    env = os.environ.copy()
    env.update(
        {
            "HLM_P6D_RUN_COUNT": "1",
            "HLM_P6D_E2E_PORT": "3351",
            "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1",
            "HLM_TEST_ALLOW_EXCHANGE_MOCK": "1",
            "HLM_LIVE_MOCK_EXECUTION": "1",
            "POOLS_OB_DELTA_BOT_ROOT": str(REPO.parent / "pools+ob+delta_bot"),
            "HLM_P5_CODE_ROOT": str(REPO),
        }
    )
    proc = subprocess.run(
        [str(node), str(mjs)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=1100,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout[-8000:])
        sys.stderr.write(proc.stderr[-4000:])
    assert "HLM_SEPARATION_P6D_PRODUCTIVE_REAL_POINTER_NATIVE_AMEND_BROWSER_E2E_DONE" in proc.stdout
    assert proc.returncode == 0
    evidence = REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P4_NATIVE_AMEND_LATENCY_BROWSER"
    reports = sorted(evidence.glob("yield_*/p6d_browser_report.json"))
    assert reports
    rep = json.loads(reports[-1].read_text(encoding="utf-8"))
    steps = {s["id"]: s for s in rep.get("steps") or []}
    assert steps.get("reject_amend_reverts_visible", {}).get("ok") is True, steps.get("reject_amend_reverts_visible")