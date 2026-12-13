"""Entry calculator — isolation and 599d08ef baseline equivalence."""

from __future__ import annotations

import ast
import copy
import json
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.strategy.entry import (
    EntryLimitPriceInput,
    EntryQtyResolveInput,
    EntryStrategyValidationInput,
    compute_entry_limit_price,
    format_entry_order_qty,
    resolve_main_long_open_qty,
    resolve_main_short_open_qty,
    validate_entry_strategy_fields,
)

_REPO = Path(__file__).resolve().parents[2]
_PKG = _REPO / "src" / "hlm" / "strategy" / "entry"
_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "entry_baseline_599d08ef.json"


@pytest.fixture(scope="module")
def baseline() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def test_baseline_fixture_self_consistent(baseline: dict):
    assert baseline["functional_reference"] == "599d08ef8f1f3ced73caf3e1bbf532481d50c840"
    proc = subprocess.run(
        [
            "git",
            "show",
            "599d08ef8f1f3ced73caf3e1bbf532481d50c840:dashboard/research_charts/hlm_live_qty_state_v1.py",
        ],
        cwd=_REPO,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "main_long_open" in proc.stdout
    assert "planned_q0" in proc.stdout


@pytest.mark.parametrize("case", json.loads(_FIXTURE.read_text(encoding="utf-8"))["long_open_cases"])
def test_modular_long_open_matches_baseline_fixture(case: dict):
    inp = EntryQtyResolveInput(
        planned_q0=Decimal(case["planned_q0"]),
        long_qty=Decimal(case["long_qty"]),
        short_qty=Decimal(case["short_qty"]),
        variant=case["variant"],
        adopt_existing_long=case["adopt_existing_long"],
        qty_step=Decimal(case["qty_step"]) if case.get("qty_step") else None,
    )
    res = resolve_main_long_open_qty(inp)
    assert res["ok"] == case["expected_ok"]
    if case.get("expected_qty") is not None:
        assert format(res["qty"], "f") == case["expected_qty"]
    if case.get("expected_error"):
        assert res.get("error") == case["expected_error"]


def test_modular_limit_prices_match_baseline_matrix(baseline: dict):
    for row in baseline["limit_price_matrix"]:
        px, err = compute_entry_limit_price(
            EntryLimitPriceInput(
                raw_limit_price=Decimal(row["raw"]),
                tick_size=Decimal("0.00001"),
                price_decimal_places=5,
            )
        )
        assert err is None
        assert px == row["expected"]


def test_validate_entry_strategy_matches_legacy_function():
    from research_charts.hlm_live_entry_preparation_v1 import validate_entry_config

    preview = {
        "symbol": "DOGEUSDT",
        "status": "PREVIEW",
        "execution_locked": True,
        "strategy": {"planned_long_qty": "400", "entry_type": "Limit", "limit_price": "0.05275"},
    }
    ok_leg, reasons_leg = validate_entry_config(preview)
    ok_mod, reasons_mod = validate_entry_strategy_fields(
        EntryStrategyValidationInput(
            symbol="DOGEUSDT",
            planned_long_qty_raw="400",
            entry_type_raw="Limit",
            limit_price_raw="0.05275",
        )
    )
    assert ok_mod is True
    assert "invalid_planned_long_qty" not in reasons_leg
    assert ok_leg is True


def test_short_primary_entry_blocked_on_long_primary():
    res = resolve_main_short_open_qty(
        EntryQtyResolveInput(
            planned_q0=Decimal("100"),
            long_qty=Decimal("0"),
            short_qty=Decimal("0"),
            variant="B",
            qty_step=Decimal("1"),
            primary_side="long",
        )
    )
    assert res["ok"] is False and res["error"] == "not_short_primary"


def test_input_immutability():
    inp = EntryQtyResolveInput(
        planned_q0=Decimal("500"), long_qty=Decimal("0"), short_qty=Decimal("0"), variant="A"
    )
    before = copy.deepcopy(inp)
    resolve_main_long_open_qty(inp)
    assert inp == before


def test_format_entry_order_qty():
    assert format_entry_order_qty(Decimal("400")) == "400"


def test_entry_package_no_prohibited_imports():
    forbidden = ("research_charts", "dashboard", "requests", "httpx", "websocket", "hlm.observability")
    for path in _PKG.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden