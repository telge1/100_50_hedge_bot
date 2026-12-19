"""UI-1A — iframe obsolete SIM pointer policy (exchange-owned REAL precedence)."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from shutil import which

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
CHART_JS = DASHBOARD_ROOT / "static" / "research_trp" / "chart.js"
PANE_HTML = DASHBOARD_ROOT / "static" / "research_trp" / "pane.html"
CACHE_TOKEN = "hlm-ui-1a-real-overlay-precedence-20261219"
_NODE = which("node")


def _extract_obsolete_sim_block() -> str:
    src = CHART_JS.read_text(encoding="utf-8")
    start = src.index('if (uAction === "hedge_open_50")')
    end = src.index('if (uAction === "hedge_close_rest")', start)
    return src[start:end]


def _run_node_harness(cases: list[dict]) -> subprocess.CompletedProcess[str]:
    block = _extract_obsolete_sim_block().replace("window.__", "win.__")
    cases_js = json.dumps(cases)
    script = f"""
function hlmExitKind(p) {{ return (p.metadata && p.metadata.hlm_exit_kind) || ""; }}
function isUserDrawing(p) {{ return p && p.metadata && !p.metadata.hlm_exit_kind; }}
function isHlmExitOverlay(p) {{ return !!(p.metadata && p.metadata.hlm_exit_kind); }}
function wouldBlock(uAction, win) {{
  var p = {{ metadata: {{ hedge_action: uAction }} }};
  var hit = null;
  var xy = null;
  if (!isUserDrawing(p) || isHlmExitOverlay(p)) return false;
  var overlayRegistry = win.__registry || [];
  function hlmPointerMeta() {{ return {{}}; }}
  function hlmIframePointerTrace() {{ blocked = true; }}
  var blocked = false;
  (function () {{
  {block}
  }})();
  return blocked;
}}
const cases = {cases_js};
for (const c of cases) {{
  const got = wouldBlock(c.action, c.win);
  const want = !!c.want;
  if (got !== want) {{
    console.error(JSON.stringify({{ case: c.name, got, want }}));
    process.exit(1);
  }}
}}
console.log("UI1A_pointer_cases_pass:", cases.length);
"""
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False) as f:
        f.write(script)
        path = f.name
    try:
        return subprocess.run([_NODE, path], capture_output=True, text=True, check=False)
    finally:
        Path(path).unlink(missing_ok=True)


def test_pane_cache_token_for_ui_1a_chart():
    pane = PANE_HTML.read_text(encoding="utf-8")
    assert f"chart.js?v={CACHE_TOKEN}" in pane


def test_chart_source_documents_stale_editable_trace_on_real_overlay_block():
    src = CHART_JS.read_text(encoding="utf-8")
    assert "stale_strategy_editable_flag" in src
    assert 'uAction === "re_hedge_50"' in src
    assert "obsolete_sim_drawing_real_tp_present" in src


@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_planned_rehedge_draggable_without_exchange_rehedge_real():
    registry_hedge = {"__registry": [{"payload": {"metadata": {"hlm_exit_kind": "hedge_open_real"}}}]}
    proc = _run_node_harness(
        [
            {
                "name": "re_hedge_planned_with_hedge_stop_only",
                "action": "re_hedge_50",
                "win": {**registry_hedge, "__HLM_REHEDGE_PREVIEW_STRATEGY_EDITABLE": True},
                "want": 0,
            },
        ]
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_exchange_owned_real_rehedge_blocks_sim_even_with_stale_editable_flag():
    proc = _run_node_harness(
        [
            {
                "name": "re_hedge_real_bound_stale_editable",
                "action": "re_hedge_50",
                "win": {
                    "__HLM_REAL_REHEDGE_ORDER_ID": "oid-rh",
                    "__HLM_REAL_REHEDGE_LIVE_LINE_REF": "ref-rh",
                    "__HLM_REHEDGE_PREVIEW_STRATEGY_EDITABLE": True,
                },
                "want": 1,
            },
        ]
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_exchange_owned_partial_tp_blocks_sim_even_with_stale_editable_flag():
    proc = _run_node_harness(
        [
            {
                "name": "partial_tp_real_bound_stale_editable",
                "action": "hedge_close_25",
                "win": {
                    "__HLM_REAL_PARTIAL_TP_ORDER_ID": "oid-tp",
                    "__HLM_REAL_PARTIAL_TP_LIVE_LINE_REF": "ref-tp",
                    "__HLM_PARTIAL_TP_PREVIEW_STRATEGY_EDITABLE": True,
                    "__registry": [{"payload": {"metadata": {"hlm_exit_kind": "hedge_close_25_real"}}}],
                },
                "want": 1,
            },
        ]
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_hedge_open_sim_blocked_when_real_hedge_stop_present():
    proc = _run_node_harness(
        [
            {
                "name": "hedge_open_sim_obsolete",
                "action": "hedge_open_50",
                "win": {
                    "__HLM_REAL_HEDGE_ORDER_ID": "oid-h",
                    "__HLM_REAL_HEDGE_LIVE_LINE_REF": "ref-h",
                },
                "want": 1,
            },
        ]
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr