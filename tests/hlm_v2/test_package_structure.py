"""On-disk package layout and component documentation contracts."""

from __future__ import annotations

from pathlib import Path

from hlm.architecture.package_structure import missing_component_dirs, readme_violations


_REPO = Path(__file__).resolve().parents[2]
_PKG = _REPO / "src" / "hlm"


def test_required_component_directories_exist() -> None:
    missing = missing_component_dirs(_PKG)
    assert missing == [], f"missing dirs: {missing}"


def test_component_readmes_sections() -> None:
    violations = readme_violations(_PKG)
    assert violations == [], violations


def test_no_duplicate_coordinator_facade() -> None:
    sm = _PKG / "core" / "state_machine" / "coordinator_facade.py"
    tm = _PKG / "core" / "trading_manager" / "coordinator_facade.py"
    assert not sm.exists(), "duplicate coordinator in state_machine"
    assert tm.is_file(), "coordinator must live under trading_manager"


def test_v2_worktree_markers() -> None:
    assert (_REPO / "hlm-modular-v2.code-workspace").is_file()
    assert (_REPO / "docs" / "hlm_v2" / "LINEAGE.md").is_file()