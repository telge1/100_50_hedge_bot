"""Isolated organizational enforcement for hlm-v2 single-source authority (not in 1038 manifest)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_PROD = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev")
_TOOLS = _PROD / "hedge_line_manager_v1" / "tools"
_DEV_PY = _TOOLS / "hlm_canonical_development_preflight_v1.py"
_MODULAR = Path("/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev")
_INTEGRATION = Path("/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev")

sys.path.insert(0, str(_TOOLS))
import hlm_canonical_development_preflight_v1 as guard  # noqa: E402


def _run_dev(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_DEV_PY), "dev", "--root", str(root)],
        capture_output=True,
        text=True,
    )


@pytest.mark.skipif(not _PROD.is_dir(), reason="production source root missing")
def test_production_hlm_v2_passes():
    branch = subprocess.run(
        ["git", "-C", str(_PROD), "branch", "--show-current"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if branch != guard.CANONICAL_BRANCH:
        pytest.skip(f"expected branch {guard.CANONICAL_BRANCH!r}, got {branch!r}")
    proc = _run_dev(_PROD)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "result: PASS" in proc.stdout


@pytest.mark.skipif(not _MODULAR.is_dir(), reason="historical modular worktree missing")
def test_modular_worktree_blocked():
    proc = _run_dev(_MODULAR)
    assert proc.returncode == 1
    assert "MODULAR_V2_WORKTREE_HISTORICAL_PRESERVATION_ONLY" in proc.stdout or "BRANCH_MISMATCH" in proc.stdout


@pytest.mark.skipif(not _INTEGRATION.is_dir(), reason="historical integration worktree missing")
def test_integration_worktree_blocked():
    proc = _run_dev(_INTEGRATION)
    assert proc.returncode == 1
    assert "INTEGRATION_BRANCH_HISTORICAL_PRESERVATION_ONLY" in proc.stdout or "BRANCH_MISMATCH" in proc.stdout


def test_staged_non_hlm_paths_do_not_require_preflight_pass(monkeypatch: pytest.MonkeyPatch):
    root = guard.resolved_repo_root(_PROD)
    monkeypatch.setattr(guard, "staged_hlm_paths", lambda _r: [])
    assert guard.cmd_staged(root) == 0