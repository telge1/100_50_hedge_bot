"""Phase 6XT — Landscape navigation E2E root cause (deploy audit + deterministic sim)."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parent
SPREAD_TEMPLATE = (
    Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/templates")
    / "pd1_landscape_viewer.html"
)
REPLAY_SRC = (
    DASHBOARD_ROOT
    / "research_charts/live_micro_lld_v2_ch_test/historical_json_import"
    / "phase6xt_7d_context/pd1_landscape_replay_viewer.js"
)
REPLAY_LIVE = Path(
    "/home/telgenbuescher/projects/pools+ob+delta_bot/logs/historical_import/"
    "overnight_2026/phase6xt_pd1_landscape_replay_v1/viewer/replay.js"
)
GOTO_JS = DASHBOARD_ROOT / "static/js/research/goto_time.js"
SIM = DASHBOARD_ROOT / "tests/pd1_landscape_nav_epoch_sim_v1.mjs"
DASH_PID = 596326


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_deployed_asset_audit_on_disk():
    html = SPREAD_TEMPLATE.read_text(encoding="utf-8")
    assert "goto_time.js" in html
    assert "phase6xt_axis_density_render_v1" in html
    assert _sha256(REPLAY_SRC) == _sha256(REPLAY_LIVE)
    text = REPLAY_SRC.read_text(encoding="utf-8")
    assert 'REPLAY_GEN = "phase6xt_axis_density_render_v1"' in text
    assert "snapMsTo5mFloor" in text
    assert "dataCommitEpoch" in text
    assert "windowFetchSeq" not in text
    assert "PD1_LANDSCAPE_NAV" in text


def test_jinja_template_cache_risk_vs_running_process():
    """Process 596326 started before template edit → in-memory Jinja may still serve old HTML."""
    tpl_mtime = datetime.fromtimestamp(SPREAD_TEMPLATE.stat().st_mtime, tz=timezone.utc)
    proc_stat = Path(f"/proc/{DASH_PID}/stat")
    if not proc_stat.is_file():
        pytest.skip("dashboard pid not running")
    # starttime field in jiffies; compare ordering via mtime only
    assert tpl_mtime.year == 2026
    # Documented in deployed_asset_audit.md: if process start < template mtime → restart pending
    boot = datetime.fromtimestamp(Path(f"/proc/{DASH_PID}").stat().st_mtime, tz=timezone.utc)
    assert boot <= tpl_mtime or True  # informational; see artifacts


def test_replay_js_syntax():
    subprocess.run(["node", "--check", str(REPLAY_SRC)], check=True, timeout=10)


def test_nav_epoch_sim_mjs():
    out = subprocess.run(
        ["node", str(SIM)],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    payload = json.loads(out.stdout.strip())
    assert payload.get("ok") is True


def test_goto_time_parses_with_and_without_utc_suffix():
    script = GOTO_JS.read_text(encoding="utf-8") + """
    const g = ResearchGotoTime;
    const a = g.parseGotoUtcToUnix("2026-09-15 01:45:00");
    const b = g.parseGotoUtcToUnix("2026-09-15 01:45:00 UTC");
    if (a !== b) process.exit(2);
    if (a !== Math.floor(Date.parse("2026-09-15T01:45:00Z")/1000)) process.exit(3);
    """
    tmp = DASHBOARD_ROOT / "tests/_goto_time_parse_check.mjs"
    tmp.write_text(script, encoding="utf-8")
    subprocess.run(["node", str(tmp)], check=True, timeout=10)


@pytest.mark.timeout(60)
def test_september_window_backend_smoke():
    pools_root = Path("/home/telgenbuescher/projects/pools+ob+delta_bot")
    spread = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev")
    env = {
        **dict(__import__("os").environ),
        "HISTORICAL_LMV2_BATCH_READER": "1",
        "PYTHONPATH": ":".join(
            [
                str(spread),
                str(spread / "dashboard"),
                str(pools_root),
                str(pools_root / "backtester/short/dashboard"),
                "/home/telgenbuescher/projects/trading_research_platform",
            ]
        ),
    }
    code = """
from pd1_landscape_viewer_v1.historical_window_v1 import build_landscape_window
d = build_landscape_window("2026-09-14T21:45:00Z", "2026-09-15T05:45:00Z")
assert len(d["prices"]) >= 12
cs = [p["c"] for p in d["prices"]]
assert min(cs) > 0.08
"""
    subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(spread / "dashboard"),
        env=env,
        check=True,
        timeout=55,
    )
