"""QA delta: pending recovery marker, anchor validators, observability acceptance."""

from __future__ import annotations

import json
import math
import time
from decimal import Decimal

import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_real_clean_start_v1 import (
    capture_clean_start_disk_observation_anchor,
    clean_start_worker_sync_unresolved,
    parse_worker_sync_marker,
    persist_automatic_clean_start_session,
    worker_sync_marker_blocks_dependent,
)
from research_charts.hlm_position_authority_v1 import CONFIRMED_FLAT

_PRIMARY = (
    pytest.param("long", id="LONG_PRIMARY"),
    pytest.param("short", id="SHORT_PRIMARY"),
)


@pytest.fixture
def qa_disk_env(tmp_path, monkeypatch):
    from hlm.persistence.real_session_runtime_ports import install_real_session_runtime_ports
    from hlm.persistence.real_session_store import load_real_session, mutate_real_session, save_real_session

    root = tmp_path / "real_exec"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITE", "1")
    install_real_session_runtime_ports(assert_hlm_state_write_allowed=lambda _p: None)
    return {"root": root, "save": save_real_session, "load": load_real_session, "mutate": mutate_real_session}


def _flat(sym: str, sid: str, tg: int, *, primary_side: str) -> dict:
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": tg,
        "state_revision": 3,
        "primary_side": primary_side,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "order_map": {},
    }


@pytest.mark.parametrize("primary_side", _PRIMARY)
def test_persist_sets_pending_marker_atomically(qa_disk_env, primary_side: str) -> None:
    sym, sid = "DOGEUSDT", f"hlm-qa-pending-{primary_side}-live"
    root = qa_disk_env["root"]
    qa_disk_env["save"](_flat(sym, sid, 21, primary_side=primary_side), root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        qa_disk_env["load"](sym, sid, root=root),
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )
    cleaned = _flat(sym, sid, 22, primary_side=primary_side)
    persist_automatic_clean_start_session(
        cleaned,
        symbol=sym,
        live_setup_id=sid,
        cleared_fields=["order_map"],
        root=root,
        preflight_anchor=anchor,
        worker_sync_pending_commit=True,
    )
    disk = qa_disk_env["load"](sym, sid, root=root)
    marker = parse_worker_sync_marker(disk, symbol=sym, live_setup_id=sid)
    assert marker is not None and not marker.get("malformed")
    assert marker.get("phase") == "pending"
    assert marker.get("execution_baseline")
    assert worker_sync_marker_blocks_dependent(disk)


def test_persist_rejects_unknown_status_despite_same_fingerprint(qa_disk_env) -> None:
    from hlm.persistence.session_revision import RealSessionPersistError

    sym, sid = "DOGEUSDT", "hlm-qa-unknown-status-live"
    root = qa_disk_env["root"]
    base = _flat(sym, sid, 21, primary_side="long")
    base["order_map"] = {LIVE_ENTRY_REF: {"order_id": "x1", "exchange_status": "Filled"}}
    qa_disk_env["save"](base, root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        base, preflight_long_qty=Decimal("0"), preflight_short_qty=Decimal("0")
    )
    base["order_map"] = {LIVE_ENTRY_REF: {"order_id": "x1", "exchange_status": "WeirdUnknown"}}
    qa_disk_env["save"](base, root=root)
    with pytest.raises(RealSessionPersistError, match="concurrent_active_execution_on_disk"):
        persist_automatic_clean_start_session(
            _flat(sym, sid, 22, primary_side="long"),
            symbol=sym,
            live_setup_id=sid,
            cleared_fields=["order_map"],
            root=root,
            preflight_anchor=anchor,
        )


def test_persist_rejects_malformed_nan_qty(qa_disk_env) -> None:
    from hlm.persistence.session_revision import RealSessionPersistError

    sym, sid = "DOGEUSDT", "hlm-qa-nan-qty-live"
    root = qa_disk_env["root"]
    doc = _flat(sym, sid, 21, primary_side="long")
    doc["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": "confirmed",
        "trade_generation": 21,
        "long_qty": "NaN",
        "short_qty": "0",
    }
    qa_disk_env["save"](doc, root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        doc, preflight_long_qty=Decimal("0"), preflight_short_qty=Decimal("0")
    )
    with pytest.raises(RealSessionPersistError, match="concurrent_pending_reconciliation_snapshot"):
        persist_automatic_clean_start_session(
            _flat(sym, sid, 22, primary_side="long"),
            symbol=sym,
            live_setup_id=sid,
            cleared_fields=["order_map", "confirmed_position_snapshot"],
            root=root,
            preflight_anchor=anchor,
        )


def test_persist_rejects_new_pa_when_anchor_had_none(qa_disk_env) -> None:
    from hlm.persistence.session_revision import RealSessionPersistError

    sym, sid = "DOGEUSDT", "hlm-qa-new-pa-live"
    root = qa_disk_env["root"]
    qa_disk_env["save"](_flat(sym, sid, 21, primary_side="long"), root=root)
    anchor = capture_clean_start_disk_observation_anchor(
        qa_disk_env["load"](sym, sid, root=root),
        preflight_long_qty=Decimal("0"),
        preflight_short_qty=Decimal("0"),
    )

    def _race(doc: dict) -> None:
        doc["position_authority"] = {
            "trade_generation": 21,
            "current_long_qty": "100",
            "current_short_qty": "0",
            "long_state": CONFIRMED_FLAT,
            "short_state": CONFIRMED_FLAT,
        }

    qa_disk_env["mutate"](sym, sid, _race, root=root)
    with pytest.raises(RealSessionPersistError, match="concurrent_position_authority_conflict"):
        persist_automatic_clean_start_session(
            _flat(sym, sid, 22, primary_side="long"),
            symbol=sym,
            live_setup_id=sid,
            cleared_fields=["position_authority"],
            root=root,
            preflight_anchor=anchor,
        )


def test_malformed_marker_blocks_dependent(qa_disk_env) -> None:
    sym, sid = "DOGEUSDT", "hlm-qa-bad-marker-live"
    root = qa_disk_env["root"]
    doc = _flat(sym, sid, 21, primary_side="long")
    doc["clean_start_worker_sync_unresolved"] = {"schema": "bogus", "phase": "pending"}
    assert worker_sync_marker_blocks_dependent(doc)


def test_clean_start_observability_acceptance_matrix(tmp_path, monkeypatch) -> None:
    """Emit clean-start lifecycle events and verify component + main log evidence."""
    from hlm.observability import ComponentId, configure_observability, log_decision, shutdown_observability
    from hlm.observability.config import load_observability_config

    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path / "obs-accept")
    log_root = tmp_path / "obs_accept_logs"
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(log_root))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    configure_observability(force=True)

    from research_charts.hlm_live_real_clean_start_obs_v1 import (
        obs_clean_start_persist,
        obs_preflight_anchor_captured,
        obs_recovery_marker_created,
        obs_worker_sync_started,
    )

    obs_preflight_anchor_captured(symbol="DOGEUSDT", live_setup_id="hlm-obs-live", trade_generation=21)
    obs_recovery_marker_created(symbol="DOGEUSDT", live_setup_id="hlm-obs-live", recovery_id="rid-test")
    obs_worker_sync_started(symbol="DOGEUSDT", live_setup_id="hlm-obs-live")
    obs_clean_start_persist("accept", symbol="DOGEUSDT", live_setup_id="hlm-obs-live")

    for component in ComponentId:
        log_decision(
            component,
            event_name="observability_acceptance_probe",
            message=f"Probe {component.value}",
            decision="probe",
            inputs={"component": component.value, "api_key": "REDACT_ME_SECRET"},
            level="ERROR" if component == ComponentId.GLOBAL_ERROR else "INFO",
        )

    shutdown_observability()
    time.sleep(0.2)
    cfg = load_observability_config()
    main_path = cfg.log_path_for(ComponentId.GLOBAL)
    main_text = main_path.read_text(encoding="utf-8") if main_path.is_file() else ""
    matrix: list[tuple[str, bool, str]] = []
    required_clean_start = {
        ComponentId.SAFETY: "clean_start_preflight_anchor_captured",
        ComponentId.PERSISTENCE: "clean_start_recovery_marker_created",
        ComponentId.ACCOUNTING: "clean_start_worker_sync_started",
    }
    for component in ComponentId:
        path = cfg.log_path_for(component)
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        probe_ok = "observability_acceptance_probe" in text
        clean_ok = True
        if component in required_clean_start:
            clean_ok = required_clean_start[component] in text
        main_ok = "observability_acceptance_probe" in main_text and (
            required_clean_start.get(component, "observability_acceptance_probe") in main_text
            if component in required_clean_start
            else True
        )
        redaction_ok = "REDACT_ME_SECRET" not in text
        matrix.append((component.value, probe_ok and clean_ok and main_ok and redaction_ok, text[:120]))
    failed = [row for row in matrix if not row[1]]
    assert not failed, f"observability matrix failures: {failed[:5]}"
    assert "hlm_error.log" in str(cfg.log_path_for(ComponentId.GLOBAL_ERROR))
    assert cfg.retention_days >= 1
    assert worker_sync_marker_blocks_dependent(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": "x-live",
            "clean_start_worker_sync_unresolved": {"schema": "bogus"},
        },
        symbol="DOGEUSDT",
        live_setup_id="x-live",
    )