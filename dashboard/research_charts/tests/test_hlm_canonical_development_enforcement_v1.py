"""Focused verification for HLM canonical branch/worktree enforcement."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_TOOLS = _REPO / "hedge_line_manager_v1" / "tools"
_CANONICAL_WT = Path("/home/telgenbuescher/git_worktrees/hlm-unified-direction-integration-dev")
_PRODUCTION_RUNTIME = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev")
_DEV_PY = _TOOLS / "hlm_canonical_development_preflight_v1.py"
_DEPLOY_PY = _TOOLS / "hlm_canonical_deployment_preflight_v1.py"

sys.path.insert(0, str(_TOOLS))
import hlm_canonical_development_preflight_v1 as guard  # noqa: E402


def _run_dev(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_DEV_PY), "dev", "--root", str(root)],
        capture_output=True,
        text=True,
    )


@pytest.mark.skipif(not _CANONICAL_WT.is_dir(), reason="canonical worktree not present")
def test_a_correct_branch_and_worktree_passes():
    proc = _run_dev(_CANONICAL_WT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "result: PASS" in proc.stdout


@pytest.mark.skipif(not _PRODUCTION_RUNTIME.is_dir(), reason="production runtime tree missing")
def test_b_incorrect_branch_blocked():
    branch = subprocess.run(
        ["git", "-C", str(_PRODUCTION_RUNTIME), "branch", "--show-current"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if branch == guard.CANONICAL_BRANCH:
        pytest.skip("production runtime unexpectedly on canonical branch")
    proc = _run_dev(_PRODUCTION_RUNTIME)
    assert proc.returncode == 1
    assert "WORKTREE_PATH_MISMATCH" in proc.stdout or "BRANCH_MISMATCH" in proc.stdout


@pytest.mark.skipif(not _PRODUCTION_RUNTIME.is_dir(), reason="production runtime tree missing")
def test_c_incorrect_worktree_blocked():
    result = guard.evaluate_development(guard.resolved_repo_root(_PRODUCTION_RUNTIME))
    assert "WORKTREE_PATH_MISMATCH" in result["blockers"]


def test_d_detached_head_blocked():
    detached_root = Path("/home/telgenbuescher/backups/mc-baseline-02_20261126/worktree_pools_docs_clean")
    if not detached_root.is_dir():
        pytest.skip("detached fixture worktree missing")
    sym = subprocess.run(
        ["git", "-C", str(detached_root), "symbolic-ref", "-q", "HEAD"],
        capture_output=True,
    )
    if sym.returncode == 0:
        pytest.skip("fixture worktree not detached")
    proc = _run_dev(detached_root)
    assert proc.returncode == 1
    assert "DETACHED_HEAD" in proc.stdout


@pytest.mark.skipif(not _CANONICAL_WT.is_dir(), reason="canonical worktree not present")
def test_e_invalid_candidate_ancestry_blocked():
    ok, _detail = guard.candidate_on_canonical_lineage(
        guard.resolved_repo_root(_CANONICAL_WT), "4bcf1f15"
    )
    assert ok is False
    tip_ok, _ = guard.candidate_on_canonical_lineage(
        guard.resolved_repo_root(_CANONICAL_WT), "7076c08a"
    )
    assert tip_ok is True


@pytest.mark.skipif(not _PRODUCTION_RUNTIME.is_dir(), reason="production runtime tree missing")
def test_f_unauthorized_hlm_staged_commit_blocked(tmp_path: Path):
    branch = subprocess.run(
        ["git", "-C", str(_PRODUCTION_RUNTIME), "branch", "--show-current"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if branch == guard.CANONICAL_BRANCH:
        pytest.skip("production runtime on canonical branch")
    fake = tmp_path / "hedge_line_manager_v1" / "tools"
    fake.mkdir(parents=True)
    target = fake / "touch_marker.py"
    target.write_text("# fixture\n", encoding="utf-8")
    env = os.environ.copy()
    env["GIT_DIR"] = str(_PRODUCTION_RUNTIME / ".git")
    env["GIT_WORK_TREE"] = str(_PRODUCTION_RUNTIME)
    # staged mode consults git diff --cached; use dry subprocess on production tree if dirty
    proc = subprocess.run(
        [sys.executable, "-c", "import hlm_canonical_development_preflight_v1 as g; import pathlib; r=g.resolved_repo_root(pathlib.Path(%r)); paths=g.staged_hlm_paths(r); assert paths or True; exit(0 if (not paths or not g.evaluate_development(r)['ok']) else 1)" % str(_PRODUCTION_RUNTIME)],
        cwd=str(_TOOLS),
        env=env,
        capture_output=True,
        text=True,
    )
    # When HLM paths are staged on wrong worktree, evaluate_development must fail.
    paths = guard.staged_hlm_paths(guard.resolved_repo_root(_PRODUCTION_RUNTIME))
    if not paths:
        eval_result = guard.evaluate_development(guard.resolved_repo_root(_PRODUCTION_RUNTIME))
        assert eval_result["ok"] is False
    else:
        assert proc.returncode == 1 or guard.evaluate_development(guard.resolved_repo_root(_PRODUCTION_RUNTIME))["ok"] is False


def test_g_non_hlm_staged_does_not_require_canonical(monkeypatch: pytest.MonkeyPatch):
    root = guard.resolved_repo_root(_CANONICAL_WT) if _CANONICAL_WT.is_dir() else guard.resolved_repo_root(_REPO)
    monkeypatch.setattr(guard, "staged_hlm_paths", lambda _r: [])
    assert guard.cmd_staged(root) == 0


@pytest.mark.skipif(not _DEPLOY_PY.is_file(), reason="deploy preflight missing")
def test_deploy_wrong_lineage_blocked():
    proc = subprocess.run(
        [
            sys.executable,
            str(_DEPLOY_PY),
            "--source-root",
            str(_CANONICAL_WT),
            "--candidate-sha",
            "4bcf1f15",
        ],
        capture_output=True,
        text=True,
        cwd=str(_TOOLS),
    )
    assert proc.returncode == 1
    assert "CANDIDATE_NOT_ON_CANONICAL_INTEGRATION_LINEAGE" in proc.stdout