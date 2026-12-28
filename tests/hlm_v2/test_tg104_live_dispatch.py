import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(
        Path.cwd()
        / "dashboard/research_charts/tests"
    ),
)

from test_hlm_p1hc_entry_only_preparation_v1 import (
    p1hc_env,
)

from research_charts import (
    hlm_live_real_chart_sync_v1 as chart,
    hlm_live_real_session_v1 as real,
    hlm_live_real_sync_isolation_v1 as isolation,
    hlm_live_sync_coordinator_v1 as coordinator,
)

from research_charts.hlm_live_entry_preparation_v1 import (
    hedge_auto_placement_allowed,
    is_entry_only_preview,
)

from research_charts.hlm_hedge_service_v1 import (
    assign_hedge_action,
)

from research_charts.hlm_live_service_v1 import (
    live_prepare,
)


@pytest.mark.parametrize(
    "side,price,direction",
    [
        ("long", 0.04800, "down"),
        ("short", 0.05000, "up"),
    ],
)
def test_live_assignment_dispatch(
    p1hc_env,
    monkeypatch,
    side,
    price,
    direction,
):
    assert sorted(
        name for _, name in socket.if_nameindex()
    ) == ["lo"]

    ws = p1hc_env["ws"]

    prep = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "primary_side": side,
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04900",
        },
    )

    preview = prep["preview"]

    assert preview["primary_side"] == side
    assert is_entry_only_preview(preview)
    assert not preview.get("action_lines")
    assert not hedge_auto_placement_allowed(preview)

    sid = preview["live_setup_id"]

    active_doc = {
        "real_session_active": True,
        "pending_entry_session_active": False,
        "order_map": {
            "live-entry": {
                "order_id": "MOCK-ENTRY-001",
            },
        },
    }

    monkeypatch.setattr(
        real,
        "real_session_active",
        lambda *a, **k: True,
    )

    monkeypatch.setattr(
        isolation,
        "_load_real_session_doc_for_preview",
        lambda *a, **k: active_doc,
    )

    # Keep background validation out of this
    # synchronous component test.
    monkeypatch.setattr(
        coordinator,
        "schedule_full_validate",
        lambda *a, **k: None,
    )

    assert isolation.active_real_sync_locked(
        preview,
        symbol="DOGEUSDT",
    )

    d = ws._trp["make_hline"](
        symbol="DOGEUSDT",
        price=price,
        created_on_timeframe="5m",
    )

    ws.drawings.add_drawing(d)
    ws.persist_drawings()

    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action="hedge_open_50",
        trigger_direction=direction,
        drawing_lane="live",
    )

    import os

    root = Path(
        os.environ["HLM_LIVE_PREVIEW_DATA_DIR"]
    )

    args = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "drawing_id": d.drawing_id,
        "hedge_action": "hedge_open_50",
        "trigger_direction": direction,
        "preview_root": root,
    }

    result = chart.merge_drawing_assign_into_preview(
        ws,
        **args,
    )

    assert result["ok"], result

    updated = result["preview"]

    lines = [
        row
        for row in updated["action_lines"]
        if row["sim_drawing_id"] == d.drawing_id
    ]

    assert len(lines) == 1

    line_ref = lines[0]["live_line_ref"]

    print(
        "LIVE_ASSIGNMENT:",
        side,
        updated["strategy"]["preparation_mode"],
        "hedge_allowed=",
        hedge_auto_placement_allowed(updated),
        "line_ref=",
        line_ref,
    )

    # Repeated assignment must not duplicate the line.
    repeated = chart.merge_drawing_assign_into_preview(
        ws,
        **args,
    )

    assert repeated["ok"]
    assert repeated["idempotent"]

    matching = [
        row
        for row in repeated["preview"]["action_lines"]
        if row["sim_drawing_id"] == d.drawing_id
    ]

    assert len(matching) == 1
    assert matching[0]["live_line_ref"] == line_ref

    assert isolation.active_real_sync_locked(
        repeated["preview"],
        symbol="DOGEUSDT",
    )

    assert active_doc["order_map"]["live-entry"][
        "order_id"
    ] == "MOCK-ENTRY-001"

    assert not is_entry_only_preview(updated)
    assert hedge_auto_placement_allowed(updated)


    from decimal import Decimal
    from unittest.mock import MagicMock

    from research_charts.hlm_hedge_execution_v1 import (
        process_p1hfg_tick,
    )
    from research_charts.hlm_live_exchange_snapshot_v1 import (
        LiveExchangeSnapshot,
    )
    from research_charts.hlm_hedge_execution_gate_v1 import (
        hedge_execution_writes_allowed,
    )

    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")

    assert hedge_execution_writes_allowed()

    long_qty = Decimal("500") if side == "long" else Decimal("0")
    short_qty = Decimal("500") if side == "short" else Decimal("0")

    def snapshot(*args, **kwargs):
        return LiveExchangeSnapshot(
            symbol="DOGEUSDT",
            data_source="TG104_FAKE_EXCHANGE",
            variant="B",
            long_qty=long_qty,
            short_qty=short_qty,
            long_avg=Decimal("0.04900") if long_qty else None,
            short_avg=Decimal("0.04900") if short_qty else None,
            planned_q0=Decimal("500"),
            open_orders=[],
            last_price=Decimal("0.04900"),
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        snapshot,
    )

    calls = []

    def fake_submit(*args, **kwargs):
        calls.append({
            "args": args,
            "kwargs": kwargs,
        })
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "order_id": "TG104-MOCK-HEDGE",
        }

    session_doc = {
        "live_setup_id": sid,
        "trade_generation": 1,
        "order_map": {},
    }

    result = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id=sid.removesuffix("-live"),
        preview=updated,
        session_doc=session_doc,
        accounting=MagicMock(
            long_qty=long_qty,
            short_qty=short_qty,
        ),
        submit_hedge_fn=fake_submit,
        open_orders=[],
        open_orders_snapshot_ok=True,
    )

    print("TG104_DISPATCH_SIDE:", side)
    print("TG104_DISPATCH_LINE:", line_ref)
    print("TG104_DISPATCH_CALLS:", calls)
    print("TG104_DISPATCH_RESULT:", result)

    assert len(calls) == 1, result

    call = calls[0]

    submitted_ref = call["kwargs"].get("live_line_ref")

    if submitted_ref is None and call["args"]:
        submitted_ref = call["args"][0]

    assert submitted_ref == line_ref, call

    assert result["actual_exchange_writes"] == 1

    print("TG104_MOCK_DISPATCH_PASS:", side)
