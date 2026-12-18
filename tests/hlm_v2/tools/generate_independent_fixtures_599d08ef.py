#!/usr/bin/env python3
"""Generate independent ``599d08ef`` baseline JSON fixtures (oracle subprocess)."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

_REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO / "tests" / "hlm_v2"))

from baseline_oracle.invoke import run_baseline_call  # noqa: E402

SHA = "599d08ef8f1f3ced73caf3e1bbf532481d50c840"
OUT = _REPO / "tests" / "hlm_v2" / "fixtures"
SCHEMA = 1


def _d(v: str | None) -> dict:
    return {"__decimal__": True, "value": v} if v is not None else None


def hedge_fn(name: str, **kw: object) -> str:
    raw = run_baseline_call(
        module="research_charts.hlm_hedge_targets_v1",
        function=name,
        kwargs=kw,
        include=frozenset({"hlm_hedge_targets_v1.py"}),
    )
    return raw["value"]


def main() -> None:
    f1_cases = []
    for q0, step, label in [
        ("10000", None, "q0_no_step"),
        ("5000", "1", "half_step_1"),
        ("500.9", "1", "round_down_boundary"),
        ("100", "10", "step_10"),
        ("0", "1", "zero_q0"),
        ("-5", "1", "negative_q0"),
    ]:
        kwargs = {"original_long_qty": _d(q0), "step": _d(step) if step else None}
        f1_cases.append(
            {
                "label": label,
                "original_long_qty": q0,
                "step": step,
                "expected": hedge_fn("initial_hedge_qty", **kwargs),
            }
        )

    f2_cases = []
    for q0, step, label in [
        ("10000", None, "q0_25pct"),
        ("400", "1", "f2_not_hedge_qty"),
        ("1000", "10", "step_boundary"),
        ("0", "1", "zero"),
    ]:
        kwargs = {"original_long_qty": _d(q0), "step": _d(step) if step else None}
        f2_cases.append(
            {
                "label": label,
                "original_long_qty": q0,
                "step": step,
                "expected": hedge_fn("partial_close_25_qty", **kwargs),
            }
        )

    f4_cases = []
    for q0, short, step, label in [
        ("10000", "2500", None, "verified_2500"),
        ("10000", "5000", None, "satisfied"),
        ("8000", "4000", "1", "step_1"),
        ("100", "150", "1", "over_short"),
    ]:
        kwargs = {
            "original_long_qty": _d(q0),
            "current_short_qty": _d(short),
            "step": _d(step) if step else None,
        }
        f4_cases.append(
            {
                "label": label,
                "original_long_qty": q0,
                "current_short_qty": short,
                "step": step,
                "expected": hedge_fn("re_hedge_target_qty", **kwargs),
            }
        )

    g1_cases = []
    for long, short, step, label in [
        ("100", "40", None, "gap_60"),
        ("100", "100", None, "locked"),
        ("100", "110", None, "over_hedged"),
        ("49.9", "10", "10", "step_round"),
    ]:
        kwargs = {
            "current_long_qty": _d(long),
            "current_short_qty": _d(short),
            "step": _d(step) if step else None,
        }
        g1_cases.append(
            {
                "label": label,
                "long": long,
                "short": short,
                "step": step,
                "expected": hedge_fn("emergency_hedge_qty", **kwargs),
            }
        )

    be_cases = []
    for case in [
        dict(
            label="combined_ok",
            q_l="10000",
            q_s="5000",
            p_l="0.060000",
            p_s="0.058000",
            r_gross="0",
            f_paid="4.95",
            funding_net="0",
        ),
        dict(label="no_positions", q_l="0", q_s="0", p_l=None, p_s=None, r_gross="0", f_paid="0", funding_net="0"),
        dict(label="missing_long_avg", q_l="1", q_s="0", p_l=None, p_s=None, r_gross="0", f_paid="0", funding_net="0"),
        dict(
            label="near_zero_den",
            q_l="1",
            q_s="1",
            p_l="1",
            p_s="1",
            r_gross="0",
            f_paid="0",
            funding_net="0",
        ),
    ]:
        kwargs = {
            "q_l": _d(case["q_l"]),
            "q_s": _d(case["q_s"]),
            "p_l": _d(case["p_l"]) if case.get("p_l") else None,
            "p_s": _d(case["p_s"]) if case.get("p_s") else None,
            "r_gross": _d(case["r_gross"]),
            "f_paid": _d(case["f_paid"]),
            "funding_net": _d(case["funding_net"]),
        }
        raw = run_baseline_call(
            module="research_charts.hlm_combined_be_v1",
            function="combined_be_price",
            kwargs=kwargs,
            include=frozenset({"hlm_combined_be_v1.py"}),
        )
        tup = raw["__tuple__"]
        price, err = tup[0], tup[1]
        be_cases.append(
            {
                **{k: case[k] for k in case if k != "label"},
                "label": case["label"],
                "expected_price": price["value"] if price else None,
                "expected_error": err,
            }
        )
        if price and price.get("value"):
            net = run_baseline_call(
                module="research_charts.hlm_combined_be_v1",
                function="net_pnl_at_price",
                kwargs={
                    "price": price,
                    **kwargs,
                },
                include=frozenset({"hlm_combined_be_v1.py"}),
            )
            be_cases[-1]["expected_net_pnl_at_be"] = net["value"]

    dyn_cases = []
    for row in [
        dict(
            label="initial_long_400",
            fn="initial_rehedge_qty",
            kwargs={
                "symbol": "DOGEUSDT",
                "long_qty": _d("400"),
                "short_qty": _d("200"),
                "lifecycle": {"tp_state": "TP_ACTIVE", "tp_ack": True, "tp_submitted_qty": "100"},
                "session_doc": {"order_map": {}},
                "primary_side": "long",
            },
        ),
        dict(
            label="initial_satisfied",
            fn="initial_rehedge_qty",
            kwargs={
                "symbol": "DOGEUSDT",
                "long_qty": _d("400"),
                "short_qty": _d("200"),
                "lifecycle": {},
                "session_doc": {"order_map": {}},
                "primary_side": "long",
            },
        ),
        dict(
            label="required_after_close_rest_exclude",
            fn="required_rehedge_qty",
            kwargs={
                "symbol": "DOGEUSDT",
                "long_qty": _d("400"),
                "short_qty": _d("0"),
                "order_map": {
                    "rh1": {
                        "hedge_action": "re_hedge_50",
                        "order_id": "rh-oid",
                        "rehedge_qty": "100",
                    }
                },
                "open_orders": [
                    {
                        "orderId": "rh-oid",
                        "side": "Sell",
                        "qty": "100",
                        "reduceOnly": False,
                        "orderStatus": "New",
                    }
                ],
                "exclude_rehedge_order_id": "rh-oid",
                "primary_side": "long",
            },
        ),
    ]:
        raw = run_baseline_call(
            module="research_charts.hlm_live_rehedge_qty_v1",
            function=row["fn"],
            kwargs=row["kwargs"],
            include=frozenset({"hlm_live_rehedge_qty_v1.py", "hlm_hedge_targets_v1.py"}),
            qty_step="1",
        )
        entry = {"label": row["label"], "function": row["fn"], "kwargs": row["kwargs"], "expected": raw}
        if row["fn"] == "required_rehedge_qty":
            po = raw.get("pending_other_open") if isinstance(raw, dict) else None
            entry["modular_input"] = {
                "pending_other_open": po if po is not None else _d("0"),
            }
        dyn_cases.append(entry)

    def write(name: str, body: dict) -> None:
        path = OUT / name
        path.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
        print("wrote", path)

    meta = {
        "schema_version": SCHEMA,
        "functional_reference": SHA,
        "oracle": "tests/hlm_v2/baseline_oracle (subprocess, no src/hlm)",
        "reproduction": "python3 tests/hlm_v2/tools/generate_independent_fixtures_599d08ef.py",
        "decimal_rule": "outputs serialized as format(Decimal, 'f') strings",
    }

    write(
        "hedge_f1_baseline_599d08ef.json",
        {
            **meta,
            "source_module": "dashboard/research_charts/hlm_hedge_targets_v1.py",
            "source_function": "initial_hedge_qty",
            "cases": f1_cases,
        },
    )
    write(
        "partial_tp_f2_baseline_599d08ef.json",
        {
            **meta,
            "source_module": "dashboard/research_charts/hlm_hedge_targets_v1.py",
            "source_function": "partial_close_25_qty",
            "cases": f2_cases,
        },
    )
    write(
        "rehedge_f4_baseline_599d08ef.json",
        {
            **meta,
            "source_module": "dashboard/research_charts/hlm_hedge_targets_v1.py",
            "source_function": "re_hedge_target_qty",
            "cases": f4_cases,
        },
    )
    write(
        "emergency_hedge_g1_baseline_599d08ef.json",
        {
            **meta,
            "source_module": "dashboard/research_charts/hlm_hedge_targets_v1.py",
            "source_function": "emergency_hedge_qty",
            "cases": g1_cases,
        },
    )
    write(
        "break_even_baseline_599d08ef.json",
        {
            **meta,
            "source_module": "dashboard/research_charts/hlm_combined_be_v1.py",
            "source_functions": ["combined_be_price", "net_pnl_at_price"],
            "cases": be_cases,
        },
    )
    write(
        "rehedge_dynamic_baseline_599d08ef.json",
        {
            **meta,
            "source_module": "dashboard/research_charts/hlm_live_rehedge_qty_v1.py",
            "cases": dyn_cases,
        },
    )


if __name__ == "__main__":
    main()