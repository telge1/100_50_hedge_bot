"""Fail-closed: pytest must not write production HLM state trees."""

from __future__ import annotations

import os
from pathlib import Path

from research_charts.hlm_live_real_audit_v1 import resolve_audit_dir
from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir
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


def apply_hlm_test_isolation(monkeypatch, root: Path) -> dict[str, Path]:
    """Route all HLM LIVE/SIM/REAL stores to subdirs of ``root``."""
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    ud = root / "ud"
    preview = root / "hlm_live_preview_v1"
    real_exec = root / "hlm_live_real_exec_v1"
    audit = root / "hlm_live_real_audit_v1"
    drag_audit = root / "hlm_entry_drag_audit_v1"
    sim = root / "hlm_sim_prod_v1"
    for p in (ud, preview, real_exec, audit, drag_audit, sim, sim / "sim_lab"):
        p.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("HLM_TEST_ISOLATION_ROOT", str(root))
    monkeypatch.setenv("HLM_TEST_ISOLATION_ACTIVE", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(real_exec))
    monkeypatch.setenv("HLM_LIVE_REAL_AUDIT_DIR", str(audit))
    monkeypatch.setenv("HLM_ENTRY_DRAG_AUDIT_DIR", str(drag_audit))
    monkeypatch.setenv("HLM_SIM_USER_DATA_DIR", str(sim))
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)
    monkeypatch.delenv("HLM_LIVE_USER_REAL_ARMED", raising=False)

    # Clear any cached default path usage in helpers (re-read env on each call).
    return {
        "root": root,
        "ud": ud,
        "preview": preview,
        "real_exec": real_exec,
        "audit": audit,
        "sim": sim,
    }


def verify_isolation_dirs_under(root: Path) -> bool:
    """Sanity check resolved dirs stay under isolation root."""
    root = root.resolve()
    for resolver in (resolve_real_exec_dir, resolve_live_preview_dir, resolve_audit_dir):
        p = resolver().resolve()
        try:
            p.relative_to(root)
        except ValueError:
            return False
    return True