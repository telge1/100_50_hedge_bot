import socket
from copy import deepcopy

import pytest

from research_charts.hlm_live_service_v1 import (
    validate_preview_doc,
)
from research_charts import hlm_live_p6_real_gate_v1 as gate
from research_charts import hlm_live_sync_coordinator_v1 as sync
from research_charts import hlm_live_real_store_v1 as store


@pytest.fixture
def isolated(monkeypatch):
    assert sorted(
        name for _, name in socket.if_nameindex()
    ) == ["lo"]

    monkeypatch.setattr(
        gate, "real_execution_armed", lambda: True
    )
    monkeypatch.setattr(
        sync, "start_real_sync_blockers", lambda *_: []
    )
    monkeypatch.setattr(
        store, "load_real_session", lambda *a, **k: None
    )


def make_preview(side, order_type, actions):
    lines = [
        {
            "live_line_ref": f"line-{i}",
            "sim_drawing_id": f"drawing-{i}",
            "hedge_action": action,
        }
        for i, action in enumerate(actions)
    ]

    return {
        "symbol": "DOGEUSDT",
        "primary_side": side,
        "status": "PREVIEW",
        "execution_locked": True,
        "live_armed": False,
        "strategy": {
            "primary_side": side,
            "planned_long_qty": "500",
            "entry_type": order_type,
            "limit_price": "0.04900",
            "preparation_mode": (
                "full_hedge" if lines else "entry_only"
            ),
        },
        "action_lines": lines,
        "sync_state": {"status": "SYNCED"},
        "exchange_blockers": [],
        "policy_blockers": [],
    }


@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize("order_type", ["Market", "Limit"])
def test_entry_without_lines(isolated, side, order_type):
    p = make_preview(side, order_type, [])
    result = validate_preview_doc(p)

    assert result["entry_valid"], result
    assert result["entry_only"], result
    assert result["ready_for_start"], result


@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize("order_type", ["Market", "Limit"])
def test_entry_with_one_line(isolated, side, order_type):
    p = make_preview(
        side, order_type, ["hedge_open_50"]
    )

    result = validate_preview_doc(p)

    assert result["entry_valid"], result
    assert result["ready_for_start"], result


@pytest.mark.parametrize("side", ["long", "short"])
def test_existing_full_strategy(isolated, side):
    p = make_preview(
        side,
        "Market",
        ["hedge_open_50", "hedge_close_25", "re_hedge_50"],
    )

    result = validate_preview_doc(p)

    assert result["hedge_valid"], result
    assert result["ready_for_start"], result


@pytest.mark.parametrize("side", ["long", "short"])
def test_safety_blockers_preserved(isolated, side):
    p = make_preview(side, "Market", [])

    blocked = deepcopy(p)
    blocked["exchange_blockers"] = ["PRIVATE_READ_BLOCKED"]

    assert not validate_preview_doc(
        blocked
    )["ready_for_start"]

    stale = deepcopy(p)
    stale["sync_state"] = {"status": "STALE"}

    assert not validate_preview_doc(
        stale
    )["ready_for_start"]

    policy = deepcopy(p)
    policy["policy_blockers"] = ["TEST_POLICY_BLOCKER"]

    assert not validate_preview_doc(
        policy
    )["ready_for_start"]

    invalid = deepcopy(p)
    invalid["strategy"]["planned_long_qty"] = "0"

    assert not validate_preview_doc(
        invalid
    )["ready_for_start"]

    unlocked = deepcopy(p)
    unlocked["execution_locked"] = False

    assert not validate_preview_doc(
        unlocked
    )["ready_for_start"]

    gate.real_execution_armed = lambda: False

    assert not validate_preview_doc(
        p
    )["ready_for_start"]


@pytest.mark.parametrize("side", ["long", "short"])
def test_invalid_line_reference_blocked(isolated, side):
    p = make_preview(side, "Market", ["hedge_open_50"])
    p["action_lines"][0]["live_line_ref"] = ""

    assert not validate_preview_doc(
        p
    )["ready_for_start"]


@pytest.mark.parametrize("side", ["long", "short"])
def test_missing_limit_price_blocked(isolated, side):
    p = make_preview(side, "Limit", [])
    p["strategy"]["limit_price"] = None

    assert not validate_preview_doc(
        p
    )["ready_for_start"]
