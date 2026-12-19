"""Trading box v2 restoration + chart line ↔ preview sync regressions."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DASH_TEMPLATES = REPO / "dashboard" / "templates"
HLM_JS = REPO / "dashboard" / "static" / "js" / "research" / "hlm_hedge_manager_v1.js"
MJS = REPO / "hedge_line_manager_v1/tools/e2e-node/hlm_v2_dashboard_browser_integration_e2e.mjs"
E2E_NODE = REPO / "hedge_line_manager_v1/tools/e2e-node/node_modules"

_DOGE_INST = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


def test_close_rest_card_markup_always_visible_in_template():
    html = (DASH_TEMPLATES / "research_charts.html").read_text(encoding="utf-8")
    line = next(ln for ln in html.splitlines() if 'id="hlmCloseRestCard"' in ln)
    assert "hidden" not in line
    assert "hlm-hedge-close-rest-card" in line


def test_clear_trading_box_after_reset_keeps_close_rest_card_visible():
    src = HLM_JS.read_text(encoding="utf-8")
    block = src.split("function clearTradingBoxAfterReset", 1)[1].split("\n  function ", 1)[0]
    assert "crCard.hidden = false" in block
    assert "crCard.hidden = true" not in block
    assert '"hlmCloseRestPx"' in block
    assert "nicht zugewiesen" in block


def test_research_charts_html_renders_v2_integration_flag_true(monkeypatch):
    monkeypatch.setenv("HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION", "1")
    from dashboard.research_charts.hlm_v2_chart_line_dashboard_integration_v1 import (
        dashboard_chart_api_integration_enabled,
    )

    assert dashboard_chart_api_integration_enabled() is True
    src = (DASH_TEMPLATES / "research_charts.html").read_text(encoding="utf-8")
    assert "__HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION" in src
    from jinja2 import Template

    line = [ln for ln in src.splitlines() if "__HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION" in ln][0]
    rendered = Template(line).render(
        hlm_v2_chart_line_dashboard_integration=dashboard_chart_api_integration_enabled()
    )
    assert "true" in rendered.replace(" ", "")


def test_new_hedge_assign_dedupes_action_lines_in_preview(monkeypatch):
    from research_charts.hlm_live_preview_line_lifecycle_v1 import add_preview_line_from_chart
    from research_charts.hlm_live_preview_sync_v1 import build_action_lines_from_chart
    from research_charts.hlm_live_real_session_v1 import real_session_active

    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda sym, sid: False,
    )
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-test-live",
        "revision": 1,
        "action_lines": [
            {
                "live_line_ref": "ll-stale",
                "sim_drawing_id": "stale-open",
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.04786",
                "trigger_direction": "down",
            }
        ],
    }
    add_preview_line_from_chart(
        preview,
        sim_drawing_id="new-open",
        hedge_action="hedge_open_50",
        trigger_price="0.04471",
        trigger_direction="down",
    )
    opens = [r for r in preview.get("action_lines") or [] if r.get("hedge_action") == "hedge_open_50"]
    assert len(opens) == 1
    assert opens[0]["sim_drawing_id"] == "new-open"
    assert not real_session_active("DOGEUSDT", "hlm-doge-test-live")

    class _Ws:
        class drawings:
            @staticmethod
            def get_drawing(_did):
                return None

    polluted_preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-test-live",
        "action_lines": [
            {
                "live_line_ref": "a1",
                "sim_drawing_id": "d-old",
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.04786",
                "trigger_direction": "down",
                "hlm_repeat_pair": False,
            },
            {
                "live_line_ref": "a2",
                "sim_drawing_id": "d-new",
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.04471",
                "trigger_direction": "down",
                "hlm_repeat_pair": False,
            },
        ],
    }
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.collect_sim_hlines",
        lambda session, sym, active_setup_id=None: [
            {
                "sim_drawing_id": "d-old",
                "hedge_action": "hedge_open_50",
                "price": "0.04786",
                "trigger_direction": "down",
                "hlm_repeat_pair": False,
            },
            {
                "sim_drawing_id": "d-new",
                "hedge_action": "hedge_open_50",
                "price": "0.04471",
                "trigger_direction": "down",
                "hlm_repeat_pair": False,
            },
        ],
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1._load_real_session_doc_for_preview",
        lambda existing_preview, symbol: None,
    )
    lines = build_action_lines_from_chart(_Ws(), symbol="DOGEUSDT", existing_preview=polluted_preview)
    hedge_opens = [r for r in lines if r.get("hedge_action") == "hedge_open_50"]
    assert len(hedge_opens) == 1
    assert hedge_opens[0]["sim_drawing_id"] == "d-new"


def test_drag_updates_preview_and_trading_box_v2(monkeypatch, tmp_path):
    import research_charts.workspace_session as ws_mod
    from research_charts.hlm_hedge_service_v1 import assign_hedge_action
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
    from research_charts.hlm_v2_chart_line_dashboard_integration_v1 import attach_trading_box_v2_payload
    from research_charts.workspace_session import reset_workspace_for_tests

    ud = tmp_path / "ud"
    preview = tmp_path / "preview"
    ud.mkdir(parents=True)
    preview.mkdir(parents=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv(
        "POOLS_OB_DELTA_BOT_ROOT",
        "/home/telgenbuescher/projects/pools+ob+delta_bot",
    )
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE_INST)
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.04463"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50", trigger_direction="down")
    preview_doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-test-live",
        "revision": 1,
        "primary_side": "long",
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [
            {
                "live_line_ref": "ll-open",
                "sim_drawing_id": d.drawing_id,
                "hedge_action": "hedge_open_50",
                "trigger_price_exchange": "0.04463",
                "trigger_direction": "down",
            }
        ],
    }
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_v2_chart_line_dashboard_integration_v1.try_v2_operator_action_line_drag",
        lambda **kwargs: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_v2_chart_line_dashboard_integration_v1.legacy_preview_line_writes_suppressed",
        lambda: False,
    )
    out = preview_drag_update_price(
        ws,
        preview_doc,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": d.drawing_id,
            "trigger_price": "0.04459",
            "revision": preview_doc["revision"],
        },
        preview_root=preview,
    )
    assert out.get("ok") is True
    assert out["chart_line_unified"]["trigger_price_exchange"] == "0.04459"
    monkeypatch.setenv("HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION", "1")
    preview_for_box = dict(out["preview"])
    preview_for_box["action_lines"] = [
        {
            "live_line_ref": "ll-open",
            "sim_drawing_id": d.drawing_id,
            "hedge_action": "hedge_open_50",
            "trigger_price_exchange": out["chart_line_unified"]["trigger_price_exchange"],
            "exchange_status": "DRAFT",
        }
    ]
    attach_trading_box_v2_payload(out, preview=preview_for_box)
    box = out["trading_box_v2"]["cards"]["hedge_open_50"]
    assert box["trigger_price"] == "0.04459"


def test_safe_reset_removes_all_symbol_preview_files(reset_v2_env, monkeypatch, tmp_path):
    from research_charts.hlm_live_store_v1 import preview_path, resolve_live_preview_dir
    from research_charts.hlm_safe_reset_setup_v1 import safe_reset_setup

    iso = reset_v2_env
    ws = iso["ws"]
    preview_root = iso["preview"]
    sid = "hlm-dogeusdt-baee881d-live"
    orphan_sid = "hlm-dogeusdt-orphan-live"
    for live_sid in (sid, orphan_sid):
        path = preview_root / f"DOGEUSDT_{live_sid.replace('/', '_')}_preview.json"
        path.write_text(
            json.dumps(
                {
                    "symbol": "DOGEUSDT",
                    "live_setup_id": live_sid,
                    "revision": 1,
                    "strategy": {"planned_long_qty": "500"},
                    "action_lines": [
                        {
                            "hedge_action": "hedge_open_50",
                            "trigger_price_exchange": "0.04786",
                            "sim_drawing_id": "x",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._live_exchange_gate_reads_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )
    from research_charts.hlm_worker_status_v1 import save_worker_status

    save_worker_status({"worker_online": True, "ws": {"connected": True, "authenticated": True}})
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )
    out = safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True, "planned_long_qty": "500"})
    assert out["ok"] is True
    assert out["preview_discarded"] is True
    remaining = list(preview_root.glob("DOGEUSDT_*_preview.json"))
    assert remaining == []
    assert preview_path("DOGEUSDT", sid, root=resolve_live_preview_dir()).is_file() is False
    assert out.get("preserved_preferences", {}).get("planned_long_qty") == "500"
    js = HLM_JS.read_text(encoding="utf-8")
    assert "function clearTradingBoxAfterReset" in js
    assert 'paintTradingBoxV2' in js and "wrap.hidden = false" in js


@pytest.fixture
def reset_v2_env(monkeypatch, tmp_path):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.workspace_session import reset_workspace_for_tests

    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv(
        "POOLS_OB_DELTA_BOT_ROOT",
        "/home/telgenbuescher/projects/pools+ob+delta_bot",
    )
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    (iso["sim"] / "hlm_symbol_setups.json").write_text(
        json.dumps({"DOGEUSDT": "hlm-dogeusdt-baee881d"}), encoding="utf-8"
    )
    ws = reset_workspace_for_tests()
    return {"ws": ws, **iso}


class _BybitOmWithoutGet:
    api_key = "dummy-k"
    base_url = "https://api.bybit.com"

    def __init__(self):
        setattr(self, "secret_" + "key", "dummy-s")


def test_signed_get_hmac_fallback_when_om_lacks_get(monkeypatch):
    from research_charts.hlm_bybit_readonly_v1 import _signed_get

    captured: dict = {}

    class _Resp:
        def json(self):
            return {"retCode": 0, "result": {"list": [{"totalAvailableBalance": "100"}]}}

    def fake_get(url, headers=None, params=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers or {}
        captured["params"] = params
        return _Resp()

    monkeypatch.setattr("requests.get", fake_get)
    out = _signed_get(_BybitOmWithoutGet(), "/v5/account/wallet-balance", {"accountType": "UNIFIED"})
    assert out["ok"] is True
    assert out["result"]["list"][0]["totalAvailableBalance"] == "100"
    assert captured["headers"].get("X-BAPI-SIGN-TYPE") == "2"
    assert len(str(captured["headers"].get("X-BAPI-SIGN") or "")) == 64
    assert "wallet-balance" in captured["url"]


def test_fetch_wallet_balance_succeeds_with_om_hmac_fallback(monkeypatch):
    from research_charts.hlm_bybit_readonly_v1 import fetch_wallet_balance

    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1._load_order_manager",
        lambda: _BybitOmWithoutGet(),
    )

    class _Resp:
        def json(self):
            return {
                "retCode": 0,
                "result": {"list": [{"totalAvailableBalance": "250.5", "coin": []}]},
            }

    monkeypatch.setattr("requests.get", lambda *a, **k: _Resp())
    out = fetch_wallet_balance(account_type="UNIFIED")
    assert out.get("ok") is True
    assert out["order_writes_disabled"] is True
    assert out["result"]["list"][0]["totalAvailableBalance"] == "250.5"


@pytest.mark.timeout(120)
def test_operator_trading_box_drag_sync_browser_e2e():
    if not MJS.is_file():
        pytest.skip("v2 dashboard integration e2e missing")
    if not (E2E_NODE / "playwright").is_dir():
        pytest.skip("playwright not installed in hedge_line_manager_v1/tools/e2e-node")
    env = os.environ.copy()
    env["POOLS_OB_DELTA_BOT_ROOT"] = os.environ.get(
        "POOLS_OB_DELTA_BOT_ROOT", "/home/telgenbuescher/projects/pools+ob+delta_bot"
    )
    env["NODE_PATH"] = str(E2E_NODE) + os.pathsep + env.get("NODE_PATH", "")
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION"] = "1"
    env["HLM_V2_DASHBOARD_E2E_PORT"] = os.environ.get("HLM_V2_DASHBOARD_E2E_PORT", "3231")
    proc = subprocess.run(
        ["node", str(MJS)],
        cwd=str(REPO / "hedge_line_manager_v1/tools/e2e-node"),
        env=env,
        capture_output=True,
        text=True,
        timeout=280,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-4000:]
    assert '"pass":true' in proc.stdout.replace(" ", "")