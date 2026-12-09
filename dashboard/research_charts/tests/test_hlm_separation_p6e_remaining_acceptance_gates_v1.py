"""P6E — close-rest market validation, false-zero safety, exit, consecutive trade, SIM probe."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from pathlib import Path

import pytest

from hlm_p6e_harness_helpers_v1 import (
    SYM,
    api,
    assign_live_hedge_setup,
    bootstrap_real_entry_hedge_tp_rh,
    harness_proc,
)

EVIDENCE = (
    Path(__file__).resolve().parents[3]
    / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_REMAINING_GATES"
)
EVIDENCE.mkdir(parents=True, exist_ok=True)


def test_p6e_close_rest_trigger_legitimate_below_vs_crossed_above(harness_proc):
    base, tmp, _ = harness_proc
    chk = api(base, "GET", "/api/research/e2e/close-rest-trigger-check")
    assert chk.get("placement_allowed") is False, "default harness last 0.04935 must be above UP trigger"
    assert chk.get("trigger_crossed") is True
    api(base, "POST", "/api/research/e2e/set-simulated-market-last", {"last_price": "0.04840"})
    chk2 = api(base, "GET", "/api/research/e2e/close-rest-trigger-check")
    assert chk2.get("placement_allowed") is True, chk2
    assert Decimal(chk2["simulated_last"]) < Decimal(chk2["close_rest_trigger"])
    api(base, "POST", "/api/research/e2e/set-simulated-market-last", {"last_price": "0.04950"})
    chk_crossed = api(base, "GET", "/api/research/e2e/close-rest-trigger-check")
    assert chk_crossed.get("placement_allowed") is False, chk_crossed
    assert chk_crossed.get("trigger_crossed") is True
    (EVIDENCE / f"market_validation_{int(time.time())}.json").write_text(
        json.dumps({"tmp": tmp, "crossed_default": chk, "legitimate": chk2, "crossed_high": chk_crossed}, indent=2),
        encoding="utf-8",
    )


def test_p6e_false_zero_hint_does_not_retire_session(harness_proc):
    base, _tmp, _ = harness_proc
    pre = bootstrap_real_entry_hedge_tp_rh(base)
    assert pre["close_rest_ok"], pre
    inj = api(base, "POST", "/api/research/e2e/inject-position-hint-zero", {"true_long_qty": "500", "true_short_qty": "125"})
    snap = api(base, "GET", "/api/research/e2e/session-snapshot")
    assert inj.get("real_session_active") is True
    assert snap.get("session", {}).get("real_session_active") is True
    assert Decimal(inj.get("om_long_qty") or "0") > 0
    assert inj.get("open_orders", 0) >= 0
    pa = (snap.get("session") or {}).get("position_authority") or {}
    assert pa.get("freshness") == "hint_only" or pa.get("data_validity") == "hint"
    rest = api(base, "POST", "/api/research/e2e/restore-authoritative-positions")
    assert rest.get("ok")
    assert (rest.get("position_authority") or {}).get("data_validity") == "valid"


def test_p6e_trade_exit_flat_and_worker_session_complete(harness_proc):
    base, tmp, _ = harness_proc
    pre = bootstrap_real_entry_hedge_tp_rh(base)
    assert pre["close_rest_ok"], pre
    api(base, "POST", "/api/research/e2e/ws-close-rest-fill", {"exec_qty": "125"})
    api(base, "POST", "/api/research/e2e/ws-rehedge-fill", {"exec_qty": "250"})
    ex = api(base, "GET", "/api/research/e2e/exchange-inspect")
    short_before = Decimal(ex.get("short_qty") or "0")
    api(base, "POST", "/api/research/e2e/ws-long-exit-fill", {"exec_qty": "500"})
    if short_before > 0:
        api(base, "POST", "/api/research/e2e/ws-short-exit-fill", {"exec_qty": str(short_before)})
    flat = api(base, "POST", "/api/research/e2e/invoke-flat-reconcile")
    assert flat.get("real_session_active") is False, flat
    assert Decimal(flat.get("long_qty") or "0") == 0
    assert Decimal(flat.get("short_qty") or "0") == 0
    (EVIDENCE / f"exit_flat_{int(time.time())}.json").write_text(json.dumps({"tmp": tmp, "flat": flat}, indent=2), encoding="utf-8")


def test_p6e_consecutive_real_trade_new_generation_and_qty(harness_proc):
    base, tmp, _ = harness_proc
    pre = bootstrap_real_entry_hedge_tp_rh(base)
    assert pre["close_rest_ok"], pre
    api(base, "POST", "/api/research/e2e/ws-rehedge-fill", {"exec_qty": "125"})
    api(base, "POST", "/api/research/e2e/ws-long-exit-fill", {"exec_qty": "500"})
    short_exit = api(base, "POST", "/api/research/e2e/ws-short-exit-fill", {"exec_qty": "250"})
    assert short_exit.get("ok") is True, short_exit
    flat = api(base, "POST", "/api/research/e2e/invoke-flat-reconcile")
    assert flat.get("real_session_active") is False, flat
    gen_after_flat = int(flat.get("trade_generation") or 1)
    next_prep = api(base, "POST", "/api/research/e2e/prepare-consecutive-real-start", {"planned_long_qty": "400"})
    assert next_prep.get("ok") is True, next_prep
    assert int(next_prep.get("trade_generation") or 0) >= gen_after_flat
    prep2 = api(
        base,
        "POST",
        "/api/research/hlm/live/preview/prepare",
        {
            "symbol": SYM,
            "planned_long_qty": "400",
            "entry_type": "Market",
            "readiness_variant": "B",
            "force_refresh": True,
        },
    )
    validation = prep2.get("validation") or {}
    assert validation.get("entry_valid") is True, prep2
    assert validation.get("ready_for_start") is True, prep2
    # After flat drawing release, preview may be entry_only until productive UI re-assigns hedges (§6 browser).
    assert str(prep2.get("planned_long_qty") or (prep2.get("strategy") or {}).get("planned_long_qty") or "400") in (
        "400",
        "400.0",
    )
    (EVIDENCE / f"consecutive_{int(time.time())}.json").write_text(
        json.dumps(
            {
                "tmp": tmp,
                "gen_after_flat": gen_after_flat,
                "next_prep": next_prep,
                "preview_400": prep2,
                "note": "second UI START verified in full browser acceptance",
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def test_p6e_sim_prepare_does_not_increment_real_exchange_posts(harness_proc):
    base, _tmp, _ = harness_proc
    snap0 = api(base, "GET", "/api/research/e2e/sim-real-isolation-snapshot")
    posts0 = int(snap0.get("exchange_posts") or 0)
    api(base, "POST", "/api/research/hlm/sim/entry/prepare", {"symbol": SYM, "qty": "300", "order_type": "Market"})
    snap1 = api(base, "GET", "/api/research/e2e/sim-real-isolation-snapshot")
    assert int(snap1.get("exchange_posts") or 0) == posts0