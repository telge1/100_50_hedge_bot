"""Regression for durable removal of a resolved accounting recovery flag."""

from __future__ import annotations

import copy
import inspect

import pytest

from hlm.accounting.gate_convergence import (
    canonical_accounting_economics_blocked,
)

from dashboard.research_charts import (
    hlm_live_real_worker_bridge_v1 as bridge,
)
from dashboard.research_charts import (
    hlm_live_real_store_v1 as store,
)
from dashboard.research_charts import (
    hlm_execution_accounting_gate_convergence_v1 as gate,
)


FLAG = "execution_accounting_recovery_recommended"


@pytest.fixture
def persisted_session(monkeypatch):
    def invoke(
        *,
        primary_side="long",
        foreign_pending=False,
        discrepancy=False,
        foreign_unaccounted=False,
        owned_deficit=False,
        session_after_recovery=False,
    ):
        symbol = "DOGEUSDT"
        sid = "hlm-accounting-gate-test-live"
        oid = "hedge-order-test"
        generation = 128
        key = "hedge_open_50"
        ref = "ll-test-hedge"

        confirmation = {
            "schema": "test",
            "confirmation_key": key,
            "trade_generation": generation,
            "action": "HEDGE_OPEN_50",
            "live_line_ref": ref,
            "order_id": oid,
            "order_status": "Filled",
            "exchange_fill_confirmed": True,
            "accounting_complete": False,
            "cum_exec_qty": "250",
        }

        doc = {
            "symbol": symbol,
            "setup_id": sid.removesuffix("-live"),
            "live_setup_id": sid,
            "trade_generation": generation,
            "primary_side": primary_side,
            "state_revision": 1,
            FLAG: True,
            "execution_accounting_pending": {key: True},
            "exchange_lifecycle_confirmations": {
                key: copy.deepcopy(confirmation)
            },
            "hedge_lifecycle_p1hfg": {
                "hedge_order_id": oid,
                "hedge_state": "HEDGE_FILLED",
            },
            "order_map": {
                ref: {
                    "action": "HEDGE_OPEN_50",
                    "hedge_action": "hedge_open_50",
                    "order_id": oid,
                    "exchange_order_id": oid,
                    "live_line_ref": ref,
                    "trade_generation": generation,
                    "exchange_status": "Filled",
                }
            },
        }

        before = copy.deepcopy(
            doc["exchange_lifecycle_confirmations"]
        )

        session_after = copy.deepcopy(doc)

        session_after.pop(FLAG, None)
        session_after.pop(
            "execution_accounting_pending", None
        )

        session_after[
            "exchange_lifecycle_confirmations"
        ][key]["accounting_complete"] = True

        if session_after_recovery:
            session_after[FLAG] = True

        # Simulate newer information in the locked session:
        # it must never be discarded by an older worker result.
        if foreign_pending:
            doc["execution_accounting_pending"][
                "re_hedge_50"
            ] = True

        if discrepancy:
            doc["accounting_position_discrepancy"] = {
                "conflicts": ["accounting_short_mismatch"]
            }

        if foreign_unaccounted:
            doc["exchange_lifecycle_confirmations"][
                "re_hedge_50"
            ] = {
                "trade_generation": generation,
                "order_id": "another-order",
                "exchange_fill_confirmed": True,
                "accounting_complete": False,
            }

        deficits = []

        if owned_deficit:
            deficits = [{
                "order_id": "another-owned-order",
                "needs_recovery": True,
            }]

        monkeypatch.setattr(
            gate,
            "_accounting_deficits_for_session",
            lambda: (
                lambda *args, **kwargs: copy.deepcopy(deficits)
            ),
        )

        def mutate(symbol_arg, sid_arg, callback, *args, **kwargs):
            assert symbol_arg == symbol
            assert sid_arg == sid

            callback(doc)

            return copy.deepcopy(doc)

        monkeypatch.setattr(
            store,
            "mutate_real_session",
            mutate,
        )

        kwargs = {
            "outcomes": [{
                "ok": True,
                "confirmation_key": key,
                "action": "HEDGE_OPEN_50",
                "order_id": oid,
                "order_status": "Filled",
                "accounting_complete": True,
            }],
            "confirmations_before": before,
            "session_after": session_after,
        }

        signature = inspect.signature(
            bridge._persist_pending_lifecycle_outcomes
        )

        if "worker_state" in signature.parameters:
            kwargs["worker_state"] = object()

        persisted = bridge._persist_pending_lifecycle_outcomes(
            symbol,
            sid,
            **kwargs,
        )

        assert persisted is True, (
            "TEST_FIXTURE_DID_NOT_REACH_PERSISTENCE"
        )

        assert doc[
            "exchange_lifecycle_confirmations"
        ][key]["accounting_complete"] is True

        return doc, session_after

    return invoke


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_resolved_recovery_flag_is_durably_removed(
    persisted_session,
    primary_side,
):
    doc, session_after = persisted_session(
        primary_side=primary_side
    )

    assert not doc.get(FLAG), (
        "STALE_RECOVERY_FLAG_SURVIVED"
    )

    assert not session_after.get(FLAG), (
        "STALE_RECOVERY_FLAG_REIMPORTED"
    )

    assert canonical_accounting_economics_blocked(
        doc
    ) == (False, "")


@pytest.mark.parametrize("blocker", [
    "foreign_pending",
    "discrepancy",
    "foreign_unaccounted",
    "owned_deficit",
    "session_after_recovery",
])
def test_real_accounting_blockers_remain(
    persisted_session,
    blocker,
):
    doc, session_after = persisted_session(
        **{blocker: True}
    )

    assert doc.get(FLAG) is True
    assert session_after.get(FLAG) is True

    assert canonical_accounting_economics_blocked(
        doc
    )[0] is True

    if blocker == "foreign_pending":
        assert doc[
            "execution_accounting_pending"
        ]["re_hedge_50"] is True
