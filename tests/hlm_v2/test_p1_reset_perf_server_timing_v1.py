"""P1 RESET server timing spans (passive perf_log)."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DASHBOARD_ROOT = REPO / "dashboard"
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_safe_reset_setup_v1 import safe_reset_setup  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_FIXTURE = DASHBOARD_ROOT / "research_charts/tests/fixtures/hlm_canonical_setup_isolation_v1"


@pytest.fixture
def reset_timing_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    (iso["sim"] / "hlm_symbol_setups.json").write_text(
        json.dumps({"DOGEUSDT": "hlm-dogeusdt-baee881d"}), encoding="utf-8"
    )
    ws = reset_workspace_for_tests()
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **k: {
            "ok": True,
            "blockers": [],
            "long_size": "0",
            "short_size": "0",
            "open_orders_count": 0,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )
    return ws


def test_safe_reset_emits_reset_perf_spans(reset_timing_env, caplog):
    caplog.set_level(logging.INFO, logger="research_charts.hlm_perf_v1")
    ws = reset_timing_env
    out = safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True, "planned_long_qty": "100"})
    assert out["ok"] is True
    text = caplog.text
    for span in (
        "hlm.reset.flat_gate",
        "hlm.reset.drawing_purge",
        "hlm.reset.response",
        "hlm.reset.total",
    ):
        assert span in text, f"missing perf span {span}"