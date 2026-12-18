"""HLM F0 manual simulation lab."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_hedge_targets_v1 import initial_hedge_qty, partial_close_25_qty, re_hedge_target_qty
from research_charts.hlm_instrument_precision_v1 import prime_instrument_cache
from research_charts.hlm_manual_sim_lab_v1 import (
    EXEC_SIM_FILLED,
    ensure_bundle,
    ingest_manual_sim_fill,
    reset_bundle,
    sim_setup_id,
)
from research_charts.hlm_exit_orders_v1 import bootstrap_be_exit_prices
from research_charts.hlm_setup_ledger_v1 import replay_ledger

DOGE_META = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture
def doge_setup_id(tmp_path):
    sid = f"hlm-f0-{tmp_path.name.replace('/', '_')}"
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=sid)
    yield sid
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=sid)


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", "/home/telgenbuescher/projects/orders_hlm_dev")
    prime_instrument_cache("DOGEUSDT", DOGE_META)
    import research_charts.hlm_manual_sim_lab_v1 as lab

    monkeypatch.setattr(lab, "_LAB_DIR_FN", lambda: tmp_path / "sim_lab")
    (tmp_path / "sim_lab").mkdir()
    yield


def _bundle(setup_id: str):
    return ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup_id)


def _step(setup_id: str, action: str, px: str, qty: Decimal | None = None):
    b = _bundle(setup_id)
    return ingest_manual_sim_fill(
        bundle=b,
        hedge_action=action,
        fill_price=Decimal(px),
        qty=qty,
        partial=False,
        drawing_id=None,
        line_price=Decimal(px),
        line_execution_status="DRAFT",
        repeat_pair=action in ("hedge_close_25", "re_hedge_50"),
    )


def test_f0_fixture_full_cycle(doge_setup_id):
    _step(doge_setup_id, "main_long_open", "0.06000", Decimal("10000"))
    r2 = _step(doge_setup_id, "hedge_open_50", "0.05800")
    acct = r2["accounting"]
    assert Decimal(acct["long_qty"]) == Decimal("10000")
    assert Decimal(acct["short_qty"]) == Decimal("5000")
    assert Decimal(acct["short_avg"]) == Decimal("0.058000")

    _step(doge_setup_id, "hedge_close_25", "0.05600")
    acct3 = _bundle(doge_setup_id).accounting
    assert acct3.short_qty == Decimal("2500")
    assert acct3.long_avg == Decimal("0.06000000")

    _step(doge_setup_id, "re_hedge_50", "0.05489")
    assert _bundle(doge_setup_id).accounting.short_qty == Decimal("5000")

    _step(doge_setup_id, "hedge_close_25", "0.05600")
    assert _bundle(doge_setup_id).accounting.short_qty == Decimal("2500")

    _step(doge_setup_id, "re_hedge_50", "0.05489")
    assert _bundle(doge_setup_id).accounting.short_qty == Decimal("5000")


def test_short_avg_unchanged_long_avg_on_hedge_actions(doge_setup_id):
    _step(doge_setup_id, "main_long_open", "0.06000", Decimal("10000"))
    _step(doge_setup_id, "hedge_open_50", "0.05800")
    la0 = _bundle(doge_setup_id).accounting.long_avg
    _step(doge_setup_id, "hedge_close_25", "0.05600")
    assert _bundle(doge_setup_id).accounting.long_avg == la0


def test_dl007_exit_prices_after_fill(doge_setup_id):  # noqa: ARG001
    _step(doge_setup_id, "main_long_open", "0.06000", Decimal("10000"))
    _step(doge_setup_id, "hedge_open_50", "0.05800")
    acct = _bundle(doge_setup_id).accounting
    st = {
        "symbol": "DOGEUSDT",
        "accounting": acct.to_dict(),
        "combined_be": {"price": "0.059", "calculation_status": "ok"},
        "exit_levels": {},
    }
    from research_charts.hlm_combined_be_v1 import compute_combined_be
    from research_charts.hlm_manual_sim_lab_v1 import _snapshot_from_accounting

    b = _bundle(doge_setup_id)
    snap = _snapshot_from_accounting(b, acct)
    be = compute_combined_be(acct, snap, calculated_at="2026-01-01T00:00:00Z")
    st["combined_be"] = be.to_dict()
    ltp, slp = bootstrap_be_exit_prices(st)
    assert ltp is not None and slp is not None
    assert ltp > slp


def test_close_rest_blocked_ki003(doge_setup_id):
    _step(doge_setup_id, "main_long_open", "0.06000", Decimal("10000"))
    _step(doge_setup_id, "hedge_open_50", "0.05800")
    with pytest.raises(HlmHedgeValidationError, match="KI-003"):
        _step(doge_setup_id, "hedge_close_rest", "0.05500")


def test_no_short_before_long():
    b = ensure_bundle(symbol="DOGEUSDT", hedge_setup_id="x")
    with pytest.raises(HlmHedgeValidationError):
        ingest_manual_sim_fill(
            bundle=b,
            hedge_action="hedge_open_50",
            fill_price=Decimal("0.05"),
            qty=None,
            partial=False,
            drawing_id=None,
            line_price=None,
        )


def test_duplicate_long_entry_blocked(doge_setup_id):
    _step(doge_setup_id, "main_long_open", "0.06000", Decimal("10000"))
    with pytest.raises(HlmHedgeValidationError, match="already open"):
        _step(doge_setup_id, "main_long_open", "0.06000", Decimal("100"))


def test_one_shot_line_blocked_twice(doge_setup_id):
    _step(doge_setup_id, "main_long_open", "0.06000", Decimal("10000"))
    _step(doge_setup_id, "hedge_open_50", "0.05800")
    with pytest.raises(HlmHedgeValidationError):
        _step(doge_setup_id, "hedge_open_50", "0.05700")


def test_reset_clears_lab(doge_setup_id):
    _step(doge_setup_id, "main_long_open", "0.06000", Decimal("10000"))
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=doge_setup_id)
    b = _bundle(doge_setup_id)
    assert len(b.fills) == 0


def test_isolated_sim_setup_id():
    sid = sim_setup_id("hlm-doge-abc", "DOGEUSDT")
    assert sid.endswith("-manual-sim")
    assert "manual-sim" in sid


def test_canonical_qty_targets():
    q0 = Decimal("10000")
    assert initial_hedge_qty(q0) == Decimal("5000")
    assert partial_close_25_qty(q0) == Decimal("2500")
    assert re_hedge_target_qty(q0, Decimal("2500")) == Decimal("2500")


def test_sim_fill_labeled_not_live(doge_setup_id):
    r = _step(doge_setup_id, "main_long_open", "0.06000", Decimal("10000"))
    assert r["history_entry"]["fill_label"] == "SIMULATED"
    assert r["data_source"] == "SIMULATION"


def test_repeat_pair_allows_second_25_close(doge_setup_id):
    """Second 25pp close after re-hedge (repeat-pair cycle)."""
    _step(doge_setup_id, "main_long_open", "0.06000", Decimal("10000"))
    r_open = _step(doge_setup_id, "hedge_open_50", "0.05800")
    assert Decimal(r_open["accounting"]["short_qty"]) == Decimal("5000")
    _step(doge_setup_id, "hedge_close_25", "0.05600")
    assert _bundle(doge_setup_id).accounting.short_qty == Decimal("2500")
    _step(doge_setup_id, "re_hedge_50", "0.05489")
    assert _bundle(doge_setup_id).accounting.short_qty == Decimal("5000")
    _step(doge_setup_id, "hedge_close_25", "0.05600")
    assert _bundle(doge_setup_id).accounting.short_qty == Decimal("2500")