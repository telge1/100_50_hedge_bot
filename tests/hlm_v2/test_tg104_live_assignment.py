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
def test_live_assignment_promotes_entry_only(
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
