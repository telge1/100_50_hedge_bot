import copy
import pytest

from research_charts import hlm_live_real_worker_bridge_v1 as worker
from research_charts import hlm_live_real_store_v1 as store


@pytest.mark.parametrize(
    "scenario",
    [
        "own_confirmed_binding",
        "foreign_binding",
        "confirmed_fill",
        "different_generation",
    ],
)
def test_tg106_persistence_safety(monkeypatch, scenario):
    before = {
        "trade_generation": 26,
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_PREPARED",
            "hedge_cum_filled_qty": "0",
            "blockers": [],
        },
        "order_map": {
            "live-entry": {"order_id": "entry-1"}
        },
    }

    disk = copy.deepcopy(before)
    after = copy.deepcopy(before)

    disk["hedge_lifecycle_p1hfg"].update(
        hedge_order_id="hedge-1",
        hedge_order_link_id="link-1",
    )

    disk["order_map"]["hedge-line"] = {
        "hedge_action": "hedge_open_50",
        "order_id": "hedge-1",
        "order_link_id": "link-1",
    }

    after["hedge_lifecycle_p1hfg"].update(
        hedge_state="HEDGE_PENDING_TRIGGER",
        hedge_order_id="hedge-1",
        hedge_order_link_id="link-1",
    )

    if scenario == "foreign_binding":
        disk["order_map"]["foreign-line"] = {
            "order_id": "foreign-1"
        }

    elif scenario == "confirmed_fill":
        disk["hedge_lifecycle_p1hfg"].update(
            hedge_state="HEDGE_FILLED",
            hedge_cum_filled_qty="250",
        )

    elif scenario == "different_generation":
        disk["trade_generation"] = 27

    expected = copy.deepcopy(disk)

    if scenario == "own_confirmed_binding":
        expected["hedge_lifecycle_p1hfg"][
            "hedge_state"
        ] = "HEDGE_PENDING_TRIGGER"

    def isolated_mutation(symbol, live_setup_id, mutator):
        mutator(disk)
        return copy.deepcopy(disk)

    monkeypatch.setattr(
        store,
        "mutate_real_session",
        isolated_mutation,
    )

    worker._persist_owned_session_field_delta(
        "DOGEUSDT",
        "tg106-isolated",
        before=before,
        after=after,
        keys=worker._P1HFG_WORKER_OWNED_SESSION_KEYS,
    )

    assert disk == expected
    print("TG106_SAFETY_PASS:", scenario)
