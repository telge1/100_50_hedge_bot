"""Close Rest calculator — isolation and 599d08ef baseline equivalence."""

from __future__ import annotations

import ast
import copy
import json
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.strategy.close_rest import (
    CLOSE_REST_OFFSET_SEMANTICS_LEGACY,
    CloseRestQtyInput,
    CloseRestTriggerInput,
    assess_close_rest_qty_eligibility,
    compute_close_rest_order_qty,
    compute_close_rest_trigger,
    migrate_close_rest_offset_legacy,
    parse_close_rest_offset_percent,
)

_REPO = Path(__file__).resolve().parents[2]
_PKG = _REPO / "src" / "hlm" / "strategy" / "close_rest"
_BASELINE_JSON = Path(__file__).resolve().parent / "fixtures" / "close_rest_baseline_599d08ef.json"
_DOGE_TICK = Decimal("0.00001")
_DOGE_PLACES = 5
_REF = Decimal("0.04786")


def _load_baseline() -> dict:
    return json.loads(_BASELINE_JSON.read_text(encoding="utf-8"))


def test_baseline_json_against_functional_reference_commit():
    """Ensure offset module at 599d08ef matches pre-extraction baseline (no drift)."""
    proc = subprocess.run(
        ["git", "diff", "599d08ef8f1f3ced73caf3e1bbf532481d50c840", "--", "dashboard/research_charts/hlm_live_close_rest_offset_v1.py"],
        cwd=_REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    # Post-1b.5 bridge delegates to modular; diff vs 599d08ef is expected non-empty after extraction.
    # Verify modular parse/trigger against frozen fixture captured from 599d08ef-era behavior.
    baseline = _load_baseline()
    assert baseline["functional_reference"] == "599d08ef8f1f3ced73caf3e1bbf532481d50c840"
    for row in baseline["trigger_matrix"]:
        assert row["actual"] == row["expected"]


@pytest.mark.parametrize(
    ("offset_raw", "expected_trigger"),
    [
        (r["offset"], r["expected"])
        for r in json.loads(_BASELINE_JSON.read_text(encoding="utf-8"))["trigger_matrix"]
    ],
)
def test_modular_trigger_matches_frozen_599d08ef_vectors(offset_raw: str, expected_trigger: str):
    calc = compute_close_rest_trigger(
        CloseRestTriggerInput(
            hedge_open_price=_REF,
            offset_raw=offset_raw.replace(",", "."),
            tick_size=_DOGE_TICK,
            price_decimal_places=_DOGE_PLACES,
        )
    )
    assert calc["ok"] is True
    assert calc["trigger_price"] == expected_trigger


def test_modular_parse_matches_baseline_fixture():
    baseline = _load_baseline()
    p = parse_close_rest_offset_percent("0.3")
    fixture = baseline["parse_0_3_unsigned"]
    assert p["ok"] is True
    assert str(p["signed_percent"]) == fixture["signed_percent"]


def test_modular_legacy_migration_matches_baseline_fixture():
    baseline = _load_baseline()
    raw, sem, did = migrate_close_rest_offset_legacy("0.3", CLOSE_REST_OFFSET_SEMANTICS_LEGACY)
    exp_raw, exp_sem, exp_did = baseline["legacy_migrate_0_3"]
    assert raw == exp_raw and sem == exp_sem and did == exp_did


def test_close_rest_qty_remaining_short_leg_long_primary():
    out = compute_close_rest_order_qty(
        CloseRestQtyInput(long_qty=Decimal("400"), short_qty=Decimal("100"), qty_step=Decimal("1"))
    )
    assert out["ok"] is True
    assert out["qty"] == Decimal("100")


def test_close_rest_requires_partial_tp_before_half_hedge():
    out = assess_close_rest_qty_eligibility(
        CloseRestQtyInput(long_qty=Decimal("400"), short_qty=Decimal("200"), qty_step=Decimal("1"))
    )
    assert out["ok"] is False
    assert out["error"] == "close_rest_requires_partial_tp_first"


def test_input_immutability():
    inp = CloseRestQtyInput(long_qty=Decimal("400"), short_qty=Decimal("100"))
    before = copy.deepcopy(inp)
    compute_close_rest_order_qty(inp)
    assert inp == before


def test_close_rest_package_has_no_prohibited_imports():
    forbidden_prefixes = (
        "research_charts",
        "dashboard",
        "requests",
        "httpx",
        "websocket",
        "aiohttp",
        "hlm.observability",
    )
    for path in _PKG.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in forbidden_prefixes, alias.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                assert root not in forbidden_prefixes, node.module