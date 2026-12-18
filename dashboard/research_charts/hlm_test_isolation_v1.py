"""Fail-closed: pytest must not write production HLM state trees."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from research_charts.hlm_live_real_audit_v1 import resolve_audit_dir
from research_charts.hlm_live_store_v1 import resolve_live_preview_dir


class HlmTestProductionWriteForbidden(RuntimeError):
    """Raised when a test attempts to mutate production user_data paths."""


def production_user_data_root() -> Path:
    return Path(__file__).resolve().parent / "user_data"


def assert_hlm_state_write_allowed(target: Path) -> None:
    """Block writes under production user_data during pytest unless under HLM_TEST_ISOLATION_ROOT."""
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        return
    if os.environ.get("HLM_TEST_ALLOW_PROD_WRITE", "").strip() == "1":
        return
    resolved = target.resolve()
    prod = production_user_data_root().resolve()
    try:
        resolved.relative_to(prod)
    except ValueError:
        return
    iso = os.environ.get("HLM_TEST_ISOLATION_ROOT", "").strip()
    if iso:
        iso_root = Path(iso).resolve()
        try:
            resolved.relative_to(iso_root)
            return
        except ValueError:
            pass
    raise HlmTestProductionWriteForbidden(
        f"pytest blocked production HLM state write: {resolved} (set HLM_TEST_ISOLATION_ROOT under tmp_path)"
    )


def patch_workspace_user_data_paths(monkeypatch: Any, ud: Path) -> None:
    """Rebind import-time workspace paths (drawings/settings/overlay flags)."""
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = ud.resolve()
    ud.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(ws_mod, "OVERLAY_FLAGS_PATH", ud / "research_overlay_flags.json")


def patch_hlm_registry_and_sim_lab(monkeypatch: Any, sim_root: Path) -> None:
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod

    sim_root = sim_root.resolve()
    sim_root.mkdir(parents=True, exist_ok=True)
    (sim_root / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: sim_root / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: sim_root / "sim_lab"


def production_state_inventory(root: Path | None = None) -> dict[str, str]:
    """SHA256 hex digest per file under production user_data (relative posix path -> digest)."""
    base = (root or production_user_data_root()).resolve()
    out: dict[str, str] = {}
    if not base.is_dir():
        return out
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(base).as_posix()
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            digest = "READ_ERROR"
        out[rel] = digest
    return out


def apply_hlm_test_isolation(monkeypatch: Any, root: Path) -> dict[str, Path]:
    """Route all HLM LIVE/SIM/REAL stores and workspace paths to subdirs of ``root``."""
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    ud = root / "ud"
    preview = root / "hlm_live_preview_v1"
    real_exec = root / "hlm_live_real_exec_v1"
    audit = root / "hlm_live_real_audit_v1"
    drag_audit = root / "hlm_entry_drag_audit_v1"
    sim = root / "hlm_sim_prod_v1"
    for p in (ud, preview, real_exec, audit, drag_audit, sim, sim / "sim_lab", ud / "sim_lab"):
        p.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("HLM_TEST_ISOLATION_ROOT", str(root))
    monkeypatch.setenv("HLM_TEST_ISOLATION_ACTIVE", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    # Parent shell may export Cursor audit flags; pytest must not inherit them.
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)
    monkeypatch.delenv("HLM_DIAGNOSTIC_READ_ONLY", raising=False)
    monkeypatch.delenv("HLM_IN_PROCESS_DIAGNOSTIC", raising=False)
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(real_exec))
    monkeypatch.setenv("HLM_LIVE_REAL_AUDIT_DIR", str(audit))
    monkeypatch.setenv("HLM_ENTRY_DRAG_AUDIT_DIR", str(drag_audit))
    monkeypatch.setenv("HLM_SIM_USER_DATA_DIR", str(sim))
    guard = real_exec / "hlm_active_live_symbols.json"
    monkeypatch.setenv("HLM_SYMBOL_GUARD_PATH", str(guard))
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)
    monkeypatch.delenv("HLM_LIVE_USER_REAL_ARMED", raising=False)
    # Reference mock suites assume coordinator enforcement off (gate default). Production
    # dashboard / systemd shells may export HLM_TRADE_COORDINATOR_ENFORCEMENT=1.
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "0")
    monkeypatch.setenv("HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM", "1")

    patch_workspace_user_data_paths(monkeypatch, ud)
    worker_ud = ud / "hlm_worker"
    worker_ud.mkdir(parents=True, exist_ok=True)
    import research_charts.hlm_worker_status_v1 as worker_status_mod

    monkeypatch.setattr(worker_status_mod, "worker_data_dir", lambda: worker_ud)
    patch_hlm_registry_and_sim_lab(monkeypatch, sim)
    recovery = sim / "hlm_recovery"
    recovery.mkdir(parents=True, exist_ok=True)
    import research_charts.hlm_recovery_v1 as recovery_mod

    monkeypatch.setattr(recovery_mod, "_recovery_dir", lambda: recovery)

    return {
        "root": root,
        "ud": ud,
        "preview": preview,
        "real_exec": real_exec,
        "audit": audit,
        "sim": sim,
        "symbol_guard": guard,
    }


def verify_isolation_dirs_under(root: Path) -> bool:
    """Sanity check resolved dirs stay under isolation root."""
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir

    root = root.resolve()
    for resolver in (resolve_real_exec_dir, resolve_live_preview_dir, resolve_audit_dir):
        p = resolver().resolve()
        try:
            p.relative_to(root)
        except ValueError:
            return False
    return True