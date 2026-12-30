"""30m fixed 72h tile API windows: parity cold vs warm."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

DASH = Path(__file__).resolve().parent


@pytest.mark.timeout(180)
def test_30m_fixed_tiles_planner_utc72h():
    js = DASH / "logs" / "_30m_tile_parity.js"
    js.write_text(
        """
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync('static/js/research/pd1_exact_density_trp_adapter.js','utf8');
const sb = { console, Math, Date, Number, Map, Set, parseInt, parseFloat, JSON };
vm.createContext(sb); vm.runInContext(code, sb);
const AD = sb.PD1ExactDensityTrpAdapter;
const lo = Date.parse('2026-07-01T00:00:00Z');
const hi = Date.parse('2026-11-01T00:00:00Z');
const sk = AD.exactOriginScopeKey('30m', 1);
const from = Date.parse('2026-08-26T00:00:00Z') - 36*3600*1000;
const to = Date.parse('2026-08-28T00:00:00Z') + 42*3600*1000;
const fixed = AD.planExactOriginLoadWindows(from, to, lo, hi, { mode: 'fixed48h', tileHours: 72, scopeKey: sk });
console.log(JSON.stringify({ count: fixed.length, first: fixed[0], last: fixed[fixed.length-1] }));
""",
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(js)], cwd=str(DASH), capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    body = json.loads(proc.stdout.strip())
    assert body["count"] >= 1

    from pd1_landscape_viewer_v1.window_response_cache_v1 import clear_cache_for_tests
    from pd1_landscape_viewer_v1.window_service_v1 import get_landscape_window_response

    args = dict(
        from_utc="2026-08-26T00:00:00Z",
        to_utc="2026-08-28T00:00:00Z",
        timeframe="30m",
        pool_detail=1,
        response_mode="exact_origin_v1",
    )
    clear_cache_for_tests()
    cold = get_landscape_window_response(**args)
    warm = get_landscape_window_response(**args)
    assert cold.get("response_cache", {}).get("hit") is False
    assert warm.get("response_cache", {}).get("hit") is True
    assert len(cold.get("pools") or []) == len(warm.get("pools") or [])
