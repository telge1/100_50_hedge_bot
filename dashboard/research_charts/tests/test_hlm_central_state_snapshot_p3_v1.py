"""P3 central state snapshot and session writer tests."""

from __future__ import annotations

import json
import threading
from decimal import Decimal

import pytest

from research_charts.hlm_central_state_snapshot_v1 import (
    S0_IDLE,
    S10_COMPLETED,
    S1_PREPARED,
    S2_ENTRY_PENDING,
    S3_LONG_CONFIRMED,
    S4_HEDGE_PENDING,
    S5_HEDGE_CONFIRMED,
    S6_PARTIAL_TP_PENDING,
    S7_PARTIAL_TP_COMPLETE,
    S8_HEDGE_CYCLE_ACTIVE,
    S9_EXIT_RECONCILIATION,
    apply_central_state_snapshot_dual_write,
    build_central_state_snapshot,
    derive_hlm_main_state,
    partial_tp_ack_without_fill,
)
from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    REHEDGE_ACTIVE,
    TP_ACTIVE,
    TP_FILLED,
)
from research_charts.hlm_live_real_store_v1 import (
    HlmSessionRevisionStaleError,
    load_real_session,
    mutate_real_session,
    save_real_session,
    session_path,
)
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    root = tmp_path / "real_exec"
    root.mkdir()
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(root))
    return {"root": root}


def _base(**over) -> dict:
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "p3-test-live",
        "trade_generation": 1,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "accounting": {"long_qty": "500", "short_qty": "0"},
        "position_authority": {
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "0",
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": "HEDGE_PREPARED",
            "hedge_cum_filled_qty": "0",
        },
    }
    doc.update(over)
    return doc


def test_s0_to_s5_progression(env):
    snap0 = derive_hlm_main_state({"symbol": "DOGEUSDT", "live_setup_id": "x"})
    assert snap0["main_state"] == S0_IDLE

    snap1 = derive_hlm_main_state(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": "x",
            "entry_submit_status": "EXCHANGE_ACCEPTED",
            "entry_type": "limit",
            "order_map": {"live-entry": {"order_id": "entry-oid", "order_link_id": "entry-link"}},
        }
    )
    assert snap1["main_state"] == S1_PREPARED

    ack_only = _base(
        entry_submit_status="EXCHANGE_ACCEPTED",
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "0",
        },
        accounting={"long_qty": "0", "short_qty": "0"},
    )
    assert derive_hlm_main_state(ack_only)["main_state"] == S2_ENTRY_PENDING

    assert derive_hlm_main_state(_base())["main_state"] == S3_LONG_CONFIRMED

    s4 = _base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_PARTIALLY_FILLED,
            "hedge_cum_filled_qty": "100",
        }
    )
    assert derive_hlm_main_state(s4)["main_state"] == S4_HEDGE_PENDING

    s5 = _base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
        }
    )
    assert derive_hlm_main_state(s5)["main_state"] == S5_HEDGE_CONFIRMED


def test_ack_is_not_fill(env):
    lifecycle = {"tp_state": TP_ACTIVE, "first_tp_done": True, "tp_ack": True}
    doc = _base(hedge_lifecycle_p1hfg={**_base()["hedge_lifecycle_p1hfg"], **lifecycle})
    assert partial_tp_ack_without_fill(session_doc=doc, lifecycle=lifecycle) is True
    assert derive_hlm_main_state(doc)["main_state"] == S6_PARTIAL_TP_PENDING


def test_partial_entry_stays_active_trade(env):
    doc = _base(
        entry_submit_status="ORDER_CONFIRMED",
        accounting={"long_qty": "400", "short_qty": "0"},
        position_authority={
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "400",
            "observed_rest_short_qty": "0",
        },
        hedge_lifecycle_p1hfg={"schema": "p1hfg_v1", "hedge_state": "HEDGE_PREPARED", "hedge_cum_filled_qty": "0"},
    )
    assert derive_hlm_main_state(doc)["main_state"] == S3_LONG_CONFIRMED


def test_rehedge_preplacement_in_s6(env):
    doc = _base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "first_tp_done": False,
            "rehedge_state": REHEDGE_ACTIVE,
        }
    )
    snap = derive_hlm_main_state(doc)
    assert snap["main_state"] == S6_PARTIAL_TP_PENDING
    assert "rehedge_preplace_allowed_in_s6" in snap["reasons"]


def test_close_rest_not_complete_until_partial_tp_filled(env):
    doc = _base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_ACTIVE,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_ACTIVE,
        }
    )
    assert derive_hlm_main_state(doc)["main_state"] == S6_PARTIAL_TP_PENDING

    filled = _base(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
            "close_rest_state": CLOSE_REST_ACTIVE,
        },
    )
    assert derive_hlm_main_state(filled)["main_state"] == S8_HEDGE_CYCLE_ACTIVE


def test_long_zero_short_positive_not_completed(env):
    doc = _base(
        accounting={"long_qty": "0", "short_qty": "50"},
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "50",
        },
    )
    assert derive_hlm_main_state(doc)["main_state"] == S9_EXIT_RECONCILIATION
    assert derive_hlm_main_state(doc)["main_state"] != S10_COMPLETED


def test_pending_intent_blocks_s10(env):
    doc = _base(
        accounting={"long_qty": "0", "short_qty": "0"},
        position_authority={
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_FLAT,
            "observed_rest_long_qty": "0",
            "observed_rest_short_qty": "0",
        },
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "close_rest_state": "CLOSE_REST_FILLED",
            "close_rest_done": True,
        },
        pending_intent={"action_id": "pi-1", "action": "HEDGE_OPEN_50", "status": "pending"},
    )
    snap = derive_hlm_main_state(doc)
    assert snap["main_state"] != S10_COMPLETED


def test_stale_session_revision_rejected(env, monkeypatch):
    monkeypatch.setenv("HLM_SESSION_REVISION_STRICT", "1")
    save_real_session(_base(), root=env["root"])
    stale_copy = load_real_session("DOGEUSDT", "p3-test-live", root=env["root"])
    assert stale_copy is not None
    fresh = load_real_session("DOGEUSDT", "p3-test-live", root=env["root"])
    fresh["marker"] = "newer_writer"
    save_real_session(fresh, root=env["root"])
    with pytest.raises(HlmSessionRevisionStaleError):
        save_real_session(stale_copy, root=env["root"])


def test_parallel_session_mutations_serialized(env):
    doc = _base(state_revision=0)
    save_real_session(doc, root=env["root"])
    errors: list[Exception] = []

    def worker(tag: str) -> None:
        try:
            mutate_real_session(
                "DOGEUSDT",
                "p3-test-live",
                lambda d: d.setdefault("markers", []).append(tag),
                root=env["root"],
            )
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(f"t{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    final = load_real_session("DOGEUSDT", "p3-test-live", root=env["root"])
    assert len(final.get("markers") or []) == 4
    assert int(final.get("state_revision") or 0) >= 2


def test_atomic_persist_and_restart_recovery(env):
    doc = _base()
    save_real_session(doc, root=env["root"])
    path = session_path("DOGEUSDT", "p3-test-live", root=env["root"])
    assert path.is_file()
    assert not path.with_suffix(path.suffix + ".tmp").exists()
    reloaded = load_real_session("DOGEUSDT", "p3-test-live", root=env["root"])
    assert reloaded.get("hlm_main_state") == S3_LONG_CONFIRMED
    assert isinstance(reloaded.get("hlm_order_substates"), dict)
    assert int(reloaded.get("state_revision") or 0) == 1
    raw = json.loads(path.read_text())
    assert raw["hlm_main_state"] == S3_LONG_CONFIRMED


def test_dual_write_fields_on_save(env):
    doc = _base(
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "first_tp_done": True,
            "tp_state": None,
        }
    )
    snap = apply_central_state_snapshot_dual_write(doc)
    assert snap["dual_write_mismatch"] is True
    assert doc["hlm_main_state"] == S6_PARTIAL_TP_PENDING
    assert doc["hlm_legacy_main_state_hint"] == S7_PARTIAL_TP_COMPLETE


def test_s7_after_confirmed_partial_tp(env):
    doc = _base(
        hedge_close_25_fill_confirmed=True,
        hedge_lifecycle_p1hfg={
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_FILLED,
            "first_tp_done": True,
        },
    )
    assert build_central_state_snapshot(doc)["main_state"] == S7_PARTIAL_TP_COMPLETE