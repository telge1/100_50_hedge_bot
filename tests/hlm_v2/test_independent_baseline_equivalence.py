"""Independent ``599d08ef`` oracle fixtures vs modular calculators (EQ-01)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from baseline_oracle import BASELINE_SHA, baseline_byte_identical, run_baseline_call
from hlm.strategy.break_even import combined_be_price, net_pnl_at_price
from hlm.strategy.hedge import emergency_hedge_qty, initial_hedge_qty
from hlm.strategy.partial_tp import partial_close_25_qty
from hlm.strategy.rehedge import (
    InitialRehedgeQtyInput,
    RequiredRehedgeQtyInput,
    RehedgeTargetInput,
    compute_initial_rehedge_qty,
    compute_required_rehedge_qty,
    re_hedge_target_qty,
)

_FIX = Path(__file__).resolve().parent / "fixtures"
_REPO = Path(__file__).resolve().parents[2]


def _load(name: str) -> dict:
    return json.loads((_FIX / name).read_text(encoding="utf-8"))


def _step(s: str | None) -> Decimal | None:
    return Decimal(s) if s is not None else None


def test_baseline_oracle_uses_599d08ef_git_object():
    """Reference implementation is loaded from ``git show 599d08ef:…`` (not V2 ``src/hlm``)."""
    proc_sha = __import__("subprocess").run(
        ["git", "cat-file", "-e", f"{BASELINE_SHA}:dashboard/research_charts/hlm_hedge_targets_v1.py"],
        cwd=_REPO,
        check=False,
    )
    assert proc_sha.returncode == 0
    # HEAD bridge differs post-extraction; oracle always materializes baseline SHA bytes.
    assert (
        baseline_byte_identical("dashboard/research_charts/hlm_hedge_targets_v1.py", _REPO) is False
    )


@pytest.mark.parametrize("fixture_name", [
    "hedge_f1_baseline_599d08ef.json",
    "partial_tp_f2_baseline_599d08ef.json",
    "rehedge_f4_baseline_599d08ef.json",
    "emergency_hedge_g1_baseline_599d08ef.json",
])
def test_oracle_fixture_reproduces_via_subprocess(fixture_name: str) -> None:
    data = _load(fixture_name)
    assert data["functional_reference"] == BASELINE_SHA
    fn = data["source_function"]
    for case in data["cases"]:
        kwargs: dict = {}
        if fn == "emergency_hedge_qty":
            kwargs = {
                "current_long_qty": {"__decimal__": True, "value": case["long"]},
                "current_short_qty": {"__decimal__": True, "value": case["short"]},
                "step": {"__decimal__": True, "value": case["step"]} if case.get("step") else None,
            }
        elif fn == "re_hedge_target_qty":
            kwargs = {
                "original_long_qty": {"__decimal__": True, "value": case["original_long_qty"]},
                "current_short_qty": {"__decimal__": True, "value": case["current_short_qty"]},
                "step": {"__decimal__": True, "value": case["step"]} if case.get("step") else None,
            }
        else:
            kwargs = {
                "original_long_qty": {"__decimal__": True, "value": case["original_long_qty"]},
                "step": {"__decimal__": True, "value": case["step"]} if case.get("step") else None,
            }
        got = run_baseline_call(
            module="research_charts.hlm_hedge_targets_v1",
            function=fn,
            kwargs=kwargs,
            include=frozenset({"hlm_hedge_targets_v1.py"}),
        )
        assert got["value"] == case["expected"]


def test_modular_f1_matches_independent_fixture():
    data = _load("hedge_f1_baseline_599d08ef.json")
    for case in data["cases"]:
        qty = initial_hedge_qty(Decimal(case["original_long_qty"]), step=_step(case.get("step")))
        assert format(qty, "f") == case["expected"]


def test_modular_f2_matches_independent_fixture():
    data = _load("partial_tp_f2_baseline_599d08ef.json")
    for case in data["cases"]:
        qty = partial_close_25_qty(Decimal(case["original_long_qty"]), step=_step(case.get("step")))
        assert format(qty, "f") == case["expected"]


def test_modular_f4_matches_independent_fixture():
    data = _load("rehedge_f4_baseline_599d08ef.json")
    for case in data["cases"]:
        qty = re_hedge_target_qty(
            Decimal(case["original_long_qty"]),
            Decimal(case["current_short_qty"]),
            step=_step(case.get("step")),
        )
        assert format(qty, "f") == case["expected"]


def test_modular_g1_matches_independent_fixture():
    data = _load("emergency_hedge_g1_baseline_599d08ef.json")
    for case in data["cases"]:
        qty = emergency_hedge_qty(
            Decimal(case["long"]), Decimal(case["short"]), step=_step(case.get("step"))
        )
        assert format(qty, "f") == case["expected"]


def test_modular_break_even_matches_independent_fixture():
    data = _load("break_even_baseline_599d08ef.json")
    for case in data["cases"]:
        kw = dict(
            q_l=Decimal(case["q_l"]),
            q_s=Decimal(case["q_s"]),
            p_l=Decimal(case["p_l"]) if case.get("p_l") else None,
            p_s=Decimal(case["p_s"]) if case.get("p_s") else None,
            r_gross=Decimal(case["r_gross"]),
            f_paid=Decimal(case["f_paid"]),
            funding_net=Decimal(case["funding_net"]),
        )
        price, err = combined_be_price(**kw)
        if case["expected_price"] is None:
            assert price is None
        else:
            assert format(price, "f") == case["expected_price"]
        assert err == case["expected_error"]
        if case.get("expected_net_pnl_at_be"):
            net = net_pnl_at_price(price, **kw)
            assert format(net, "f") == case["expected_net_pnl_at_be"]


def _fixture_decimal(v: object) -> Decimal:
    if isinstance(v, dict) and v.get("__decimal__"):
        return Decimal(str(v["value"]))
    if isinstance(v, Decimal):
        return v
    return Decimal(str(v))


def _decimal_fmt(v: object) -> str:
    return format(_fixture_decimal(v), "f")


def _modular_from_dynamic_case(case: dict) -> dict:
    k = case["kwargs"]
    fn = case["function"]
    if fn == "initial_rehedge_qty":
        lc = k.get("lifecycle") or {}
        pending = Decimal(str(lc.get("tp_submitted_qty") or "0"))
        return compute_initial_rehedge_qty(
            InitialRehedgeQtyInput(
                long_qty=_fixture_decimal(k["long_qty"]),
                short_qty=_fixture_decimal(k["short_qty"]),
                pending_partial_tp=pending,
                qty_step=Decimal("1"),
                primary_side=k.get("primary_side", "long"),
            )
        )
    if fn == "required_rehedge_qty":
        side = str(k.get("primary_side") or "long").strip().lower()
        mi = case.get("modular_input") or {}
        pending_other = _fixture_decimal(mi.get("pending_other_open", {"value": "0"}))
        return compute_required_rehedge_qty(
            RequiredRehedgeQtyInput(
                long_qty=_fixture_decimal(k["long_qty"]),
                short_qty=_fixture_decimal(k["short_qty"]),
                pending_other_open=pending_other,
                qty_step=Decimal("1"),
                primary_side=side,
            )
        )
    raise AssertionError(f"unsupported dynamic function {fn!r}")


def test_oracle_reproduces_dynamic_rehedge_fixtures():
    data = _load("rehedge_dynamic_baseline_599d08ef.json")
    include = frozenset({"hlm_live_rehedge_qty_v1.py", "hlm_hedge_targets_v1.py"})
    for case in data["cases"]:
        got = run_baseline_call(
            module="research_charts.hlm_live_rehedge_qty_v1",
            function=case["function"],
            kwargs=case["kwargs"],
            include=include,
            qty_step="1",
        )
        assert got == case["expected"]


def test_modular_dynamic_rehedge_matches_independent_fixture():
    data = _load("rehedge_dynamic_baseline_599d08ef.json")
    for case in data["cases"]:
        mod = _modular_from_dynamic_case(case)
        exp = case["expected"]
        assert mod["ok"] == exp["ok"]
        assert _decimal_fmt(mod["qty"]) == _decimal_fmt(exp["qty"])
        if not mod["ok"]:
            assert mod.get("error") == exp.get("error")
        for key in ("target", "pending_partial_tp", "projected_short", "projected_long", "covered", "pending_other_open"):
            if key in exp:
                assert _decimal_fmt(mod[key]) == _decimal_fmt(exp[key])
        if exp.get("rule"):
            assert mod.get("rule") == exp["rule"]


@pytest.mark.parametrize(
    "offset,expected",
    [
        (r["offset"], r["expected"])
        for r in _load("close_rest_baseline_599d08ef.json")["trigger_matrix"]
    ],
)
def test_oracle_close_rest_trigger_matches_frozen_fixture(offset: str, expected: str) -> None:
    got = run_baseline_call(
        module="research_charts.hlm_live_close_rest_offset_v1",
        function="close_rest_trigger_from_hedge_open",
        kwargs={
            "symbol": "DOGEUSDT",
            "hedge_open_price": {"__decimal__": True, "value": "0.04786"},
            "offset_raw": offset.replace(",", "."),
            "strategy": None,
        },
        include=frozenset({"hlm_live_close_rest_offset_v1.py"}),
    )
    assert got["ok"] is True
    assert got["trigger_price"] == expected


def test_oracle_close_rest_parse_matches_frozen_fixture() -> None:
    data = _load("close_rest_baseline_599d08ef.json")
    got = run_baseline_call(
        module="research_charts.hlm_live_close_rest_offset_v1",
        function="parse_close_rest_offset_percent",
        kwargs={"raw": "0.3", "apply_legacy_migration": True},
        include=frozenset({"hlm_live_close_rest_offset_v1.py"}),
    )
    exp = data["parse_0_3_unsigned"]
    assert got["ok"] == exp["ok"]
    assert got["signed_percent"]["value"] == exp["signed_percent"] if isinstance(got.get("signed_percent"), dict) else format(got["signed_percent"], "f") == exp["signed_percent"]


def test_close_rest_fixture_has_independent_schema():
    data = _load("close_rest_baseline_599d08ef.json")
    assert data["functional_reference"] == BASELINE_SHA


def test_entry_fixture_has_independent_schema():
    data = _load("entry_baseline_599d08ef.json")
    assert data["functional_reference"] == BASELINE_SHA