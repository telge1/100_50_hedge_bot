"""Deploy flat preflight snapshot and DISARMED operational safety decision tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_TOOLS = _REPO / "hedge_line_manager_v1" / "tools"
sys.path.insert(0, str(_TOOLS))

import hlm_deploy_flat_preflight_snapshot_v1 as snap  # noqa: E402


def _runtime_tree(tmp_path: Path) -> Path:
    root = tmp_path / "runtime"
    worker = root / "dashboard/research_charts/user_data/hlm_worker/status.json"
    worker.parent.mkdir(parents=True, exist_ok=True)
    return root


def _worker_doc(*, fault: str | None = None, observe_only: bool = True) -> dict:
    return {
        "worker_online": True,
        "ws": {"connected": True, "authenticated": True},
        "autonomous_worker": {"observe_only": observe_only},
        "last_execution_fault": fault,
        "active_sessions": 0,
    }


def _flat_exchange(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda _sym: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda _sym: {"ok": True, "orders": []},
    )


def _registry(monkeypatch: pytest.MonkeyPatch, symbols: list[str] | None = None) -> None:
    syms = symbols or ["DOGEUSDT"]

    def _fake_registry() -> dict:
        return {"symbol_setups": {s: f"hlm-{s.lower()}-test" for s in syms}}

    monkeypatch.setattr("research_charts.hlm_setup_registry_v1.registry_snapshot", _fake_registry)


def _no_owned_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions",
        lambda **_: iter([]),
    )
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.count_owned_sessions",
        lambda **_: {"active_sessions": 0, "pending_sessions": 0},
    )


def _mainpid_disarmed(monkeypatch: pytest.MonkeyPatch, exec_dir: Path | None = None) -> None:
    env = {"HLM_LIVE_REAL_WRITES": "0", "HLM_LIVE_USER_REAL_ARMED": "0"}
    if exec_dir is not None:
        env["HLM_LIVE_REAL_EXEC_DATA_DIR"] = str(exec_dir)

    monkeypatch.setattr(snap, "read_dashboard_service_mainpid_environ", lambda: (99999, env, []))


def test_snapshot_position_read_failure_not_flat(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc()), encoding="utf-8"
    )
    _registry(monkeypatch)
    _no_owned_sessions(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda _sym: {"ok": False, "error": "offline"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda _sym: {"ok": True, "orders": []},
    )
    out = snap.build_deploy_flat_snapshot(root)
    assert out["preflight_ok"] is False
    assert out["gates"]["position_reads_ok"] is False
    assert out["gates"]["exchange_flat"] is True


def test_snapshot_order_read_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc()), encoding="utf-8"
    )
    _registry(monkeypatch)
    _no_owned_sessions(monkeypatch)
    _flat_exchange(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda _sym: {"ok": False},
    )
    out = snap.build_deploy_flat_snapshot(root)
    assert out["gates"]["order_reads_ok"] is False
    assert out["preflight_ok"] is False


def test_snapshot_historical_fault_sole_failure_disarmed_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc(fault="sticky-fault-2026")), encoding="utf-8"
    )
    _registry(monkeypatch)
    _no_owned_sessions(monkeypatch)
    _flat_exchange(monkeypatch)
    out = snap.build_deploy_flat_snapshot(root)
    assert out["preflight_ok"] is False
    assert out["preflight_ok_disarmed"] is True
    assert snap.blockers_from_snapshot_for_disarmed_deploy(out) == []


def test_snapshot_fault_plus_pending_blocked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc(fault="sticky-fault-2026")), encoding="utf-8"
    )
    _registry(monkeypatch)
    _flat_exchange(monkeypatch)

    pending_doc = {
        "real_session_active": False,
        "entry_submit_status": "SUBMIT_PENDING",
        "order_map": {"LIVE_ENTRY": {"order_id": "pending-1"}},
    }

    def _owned(**_kwargs):
        yield "DOGEUSDT", "hlm-dogeusdt-test", pending_doc

    monkeypatch.setattr("research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions", _owned)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.count_owned_sessions",
        lambda **_: {"active_sessions": 0, "pending_sessions": 1},
    )
    out = snap.build_deploy_flat_snapshot(root)
    assert out["preflight_ok_disarmed"] is False
    blockers = snap.blockers_from_snapshot_for_disarmed_deploy(out)
    assert "OPERATIONAL_OWNED_PENDING_SESSIONS_PRESENT" in blockers or "OPERATIONAL_PENDING_ENTRY_ACTIVE" in blockers


def test_snapshot_unknown_reconciliation_blocked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc()), encoding="utf-8"
    )
    _registry(monkeypatch)
    _flat_exchange(monkeypatch)

    def _owned(**_kwargs):
        yield (
            "DOGEUSDT",
            "hlm-dogeusdt-test",
            {"real_session_active": False, "flat_reconcile_status": "UNKNOWN"},
        )

    monkeypatch.setattr("research_charts.hlm_autonomous_session_scan_v1.iter_owned_real_sessions", _owned)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_session_scan_v1.count_owned_sessions",
        lambda **_: {"active_sessions": 0, "pending_sessions": 0},
    )
    out = snap.build_deploy_flat_snapshot(root)
    blockers = snap.blockers_from_snapshot_for_disarmed_deploy(out)
    assert "OPERATIONAL_UNKNOWN_RECONCILIATION_SESSION" in blockers


def test_disarmed_operational_flat_and_mainpid_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc()), encoding="utf-8"
    )
    _registry(monkeypatch)
    _no_owned_sessions(monkeypatch)
    _flat_exchange(monkeypatch)
    _mainpid_disarmed(monkeypatch)
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    ok, blockers, _detail = snap.evaluate_disarmed_operational_safety(root)
    assert ok is True
    assert blockers == []


def test_disarmed_operational_mainpid_real_armed_blocks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc()), encoding="utf-8"
    )
    monkeypatch.setattr(
        snap,
        "read_dashboard_service_mainpid_environ",
        lambda: (99999, {"HLM_LIVE_REAL_WRITES": "0", "HLM_LIVE_USER_REAL_ARMED": "1"}, []),
    )
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    ok, blockers, _detail = snap.evaluate_disarmed_operational_safety(root)
    assert ok is False
    assert "OPERATIONAL_DASHBOARD_REAL_ARMED_NOT_DISABLED" in blockers


def test_disarmed_operational_listener_mismatch_blocks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc()), encoding="utf-8"
    )
    monkeypatch.setattr(
        snap,
        "read_dashboard_service_mainpid_environ",
        lambda: (99999, {"HLM_LIVE_REAL_WRITES": "0", "HLM_LIVE_USER_REAL_ARMED": "0"}, ["OPERATIONAL_DASHBOARD_MAINPID_LISTENER_MISMATCH"]),
    )
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    ok, blockers, _detail = snap.evaluate_disarmed_operational_safety(root)
    assert ok is False
    assert "OPERATIONAL_DASHBOARD_MAINPID_LISTENER_MISMATCH" in blockers


def test_disarmed_observe_only_required(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc(observe_only=False)), encoding="utf-8"
    )
    _registry(monkeypatch)
    _no_owned_sessions(monkeypatch)
    _flat_exchange(monkeypatch)
    _mainpid_disarmed(monkeypatch)
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    ok, blockers, _detail = snap.evaluate_disarmed_operational_safety(root)
    assert ok is False
    assert "OPERATIONAL_AUTONOMOUS_NOT_OBSERVE_ONLY" in blockers


def test_empty_symbol_scope_blocks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    root = _runtime_tree(tmp_path)
    (root / "dashboard/research_charts/user_data/hlm_worker/status.json").write_text(
        json.dumps(_worker_doc()), encoding="utf-8"
    )
    monkeypatch.setattr(
        "research_charts.hlm_setup_registry_v1.registry_snapshot",
        lambda: {"symbol_setups": {}},
    )
    _no_owned_sessions(monkeypatch)
    _flat_exchange(monkeypatch)
    out = snap.build_deploy_flat_snapshot(root)
    assert "safety_exchange_symbol_scope_empty" in out["scope_errors"]