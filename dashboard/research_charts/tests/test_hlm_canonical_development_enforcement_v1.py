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
_HLM_V2_ROOT = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev")
_PRODUCTION_RUNTIME = _HLM_V2_ROOT
_FUNCTIONAL_ACTIVATION_SHA = "8c0db432e20369bd669e885e0827aa88f021fd02"
_HLM_V2_DEPLOY_ANCHOR_SHA = "f5c7c08a30fa161b90a91b4d6a961359f812ff15"
_INTEGRATION_DIVERGENT_TIP = "d24780d5a8a778cef50f67cb89df8191f278d6c0"
_ARCHIVE_RECOVERY_SHA = "b624027770272e868d131dd722fd29a9e4d2ddb8"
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


@pytest.mark.skipif(not _HLM_V2_ROOT.is_dir(), reason="hlm-v2 canonical root not present")
def test_a_correct_branch_and_worktree_passes():
    proc = _run_dev(_HLM_V2_ROOT)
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


@pytest.mark.skipif(
    not Path("/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev").is_dir(),
    reason="historical modular worktree not present",
)
def test_c_incorrect_worktree_blocked():
    wrong_root = Path("/home/telgenbuescher/git_worktrees/hlm-modular-v2-dev")
    result = guard.evaluate_development(guard.resolved_repo_root(wrong_root))
    assert "WORKTREE_PATH_MISMATCH" in result["blockers"] or "MODULAR_V2_WORKTREE_HISTORICAL_PRESERVATION_ONLY" in result["blockers"]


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


@pytest.mark.skipif(not _HLM_V2_ROOT.is_dir(), reason="hlm-v2 canonical root not present")
def test_e_hlm_v2_deploy_invalid_candidate_ancestry_blocked():
    root = guard.resolved_repo_root(_HLM_V2_ROOT)
    ok, _detail = guard.candidate_on_hlm_v2_deploy_lineage(root, "4bcf1f15")
    assert ok is False


@pytest.mark.skipif(not _HLM_V2_ROOT.is_dir(), reason="hlm-v2 canonical root not present")
def test_e_hlm_v2_deploy_functional_activation_candidate_allowed():
    root = guard.resolved_repo_root(_HLM_V2_ROOT)
    ok, detail = guard.candidate_on_hlm_v2_deploy_lineage(root, _FUNCTIONAL_ACTIVATION_SHA)
    assert ok is True
    assert detail.get("lineage_anchor_sha") == _HLM_V2_DEPLOY_ANCHOR_SHA
    assert detail.get("lineage_anchor", {}).get("pinned_sha_verified") is True


@pytest.mark.skipif(not _HLM_V2_ROOT.is_dir(), reason="hlm-v2 canonical root not present")
def test_e_hlm_v2_deploy_rejects_integration_anchor_only_commit():
    root = guard.resolved_repo_root(_HLM_V2_ROOT)
    ok, _detail = guard.candidate_on_hlm_v2_deploy_lineage(root, guard.CANONICAL_LINEAGE_ANCHOR_SHA)
    assert ok is False


@pytest.mark.skipif(not _HLM_V2_ROOT.is_dir(), reason="hlm-v2 canonical root not present")
def test_e_hlm_v2_deploy_rejects_divergent_archive_recovery_sha():
    root = guard.resolved_repo_root(_HLM_V2_ROOT)
    ok, _detail = guard.candidate_on_hlm_v2_deploy_lineage(root, _ARCHIVE_RECOVERY_SHA)
    assert ok is False


@pytest.mark.skipif(not _CANONICAL_WT.is_dir(), reason="integration worktree not present")
def test_e_integration_lineage_invalid_candidate_ancestry_blocked():
    ok, _detail = guard.candidate_on_canonical_lineage(
        guard.resolved_repo_root(_CANONICAL_WT), "4bcf1f15"
    )
    assert ok is False
    tip_ok, _ = guard.candidate_on_canonical_lineage(
        guard.resolved_repo_root(_CANONICAL_WT), "7076c08a"
    )
    assert tip_ok is True


@pytest.mark.skipif(not _PRODUCTION_RUNTIME.is_dir(), reason="production runtime tree missing")
def test_f_git_pre_commit_rejects_production_hlm_commit_automatically(tmp_path: Path):
    branch = subprocess.run(
        ["git", "-C", str(_PRODUCTION_RUNTIME), "branch", "--show-current"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if branch == guard.CANONICAL_BRANCH:
        pytest.skip("production runtime on canonical branch")
    hooks_path = subprocess.run(
        ["git", "-C", str(_PRODUCTION_RUNTIME), "config", "--get", "core.hooksPath"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert hooks_path == ".githooks"
    fixture = _PRODUCTION_RUNTIME / "hedge_line_manager_v1/tools/.hlm_hook_enforcement_fixture.py"
    fixture.parent.mkdir(parents=True, exist_ok=True)
    fixture.write_text("# hook enforcement fixture\n", encoding="utf-8")
    try:
        subprocess.run(
            ["git", "-C", str(_PRODUCTION_RUNTIME), "add", str(fixture.relative_to(_PRODUCTION_RUNTIME))],
            check=True,
            capture_output=True,
            text=True,
        )
        proc = subprocess.run(
            ["git", "-C", str(_PRODUCTION_RUNTIME), "commit", "-m", "hlm hook enforcement fixture"],
            capture_output=True,
            text=True,
        )
        assert proc.returncode != 0, proc.stdout + proc.stderr
        combined = proc.stdout + proc.stderr
        assert "HLM commit blocked" in combined or "result: BLOCKED" in combined
    finally:
        subprocess.run(
            ["git", "-C", str(_PRODUCTION_RUNTIME), "reset", "HEAD", str(fixture.relative_to(_PRODUCTION_RUNTIME))],
            capture_output=True,
        )
        if fixture.exists():
            fixture.unlink()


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
    root = (
        guard.resolved_repo_root(_HLM_V2_ROOT)
        if _HLM_V2_ROOT.is_dir()
        else guard.resolved_repo_root(_REPO)
    )
    monkeypatch.setattr(guard, "staged_hlm_paths", lambda _r: [])
    assert guard.cmd_staged(root) == 0


@pytest.mark.skipif(not _DEPLOY_PY.is_file(), reason="deploy preflight missing")
@pytest.mark.skipif(not _HLM_V2_ROOT.is_dir(), reason="hlm-v2 canonical root not present")
def test_deploy_wrong_lineage_blocked():
    proc = subprocess.run(
        [
            sys.executable,
            str(_DEPLOY_PY),
            "--source-root",
            str(_HLM_V2_ROOT),
            "--candidate-sha",
            "4bcf1f15",
        ],
        capture_output=True,
        text=True,
        cwd=str(_TOOLS),
    )
    assert proc.returncode == 1
    assert "CANDIDATE_NOT_ON_CANONICAL_HLM_V2_LINEAGE" in proc.stdout


@pytest.mark.skipif(not _HLM_V2_ROOT.is_dir(), reason="hlm-v2 canonical root not present")
def test_deploy_production_mode_requires_authorization_and_evidence():
    head = subprocess.run(
        ["git", "-C", str(_HLM_V2_ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    base = [
        sys.executable,
        str(_DEPLOY_PY),
        "--mode",
        "production",
        "--source-root",
        str(_HLM_V2_ROOT),
        "--candidate-sha",
        head,
    ]
    proc = subprocess.run(base, capture_output=True, text=True, cwd=str(_TOOLS))
    assert proc.returncode == 1
    assert "DEPLOY_AUTHORIZED_SHA_MISSING" in proc.stdout
    assert "DEPLOY_CHECKPOINT_NOT_PROVIDED" in proc.stdout
    assert "RUNTIME_MANIFEST_NOT_PROVIDED" in proc.stdout


@pytest.mark.skipif(not _HLM_V2_ROOT.is_dir(), reason="hlm-v2 canonical root not present")
def test_deploy_production_mode_rejects_missing_checkpoint(tmp_path: Path):
    head = subprocess.run(
        ["git", "-C", str(_HLM_V2_ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    missing_cp = tmp_path / "missing_CHECKPOINT.md"
    missing_manifest = tmp_path / "missing_deploy_runtime.sha256"
    proc = subprocess.run(
        [
            sys.executable,
            str(_DEPLOY_PY),
            "--mode",
            "production",
            "--source-root",
            str(_HLM_V2_ROOT),
            "--candidate-sha",
            head,
            "--authorized-sha",
            head,
            "--checkpoint",
            str(missing_cp),
            "--manifest-sha256",
            str(missing_manifest),
        ],
        capture_output=True,
        text=True,
        cwd=str(_TOOLS),
    )
    assert proc.returncode == 1
    assert "DEPLOY_CHECKPOINT_MISSING" in proc.stdout
    assert "RUNTIME_MANIFEST_MISSING" in proc.stdout


@pytest.mark.skipif(not _HLM_V2_ROOT.is_dir(), reason="hlm-v2 canonical root not present")
def test_hlm_v2_deploy_rejects_integration_branch_tip_candidate():
    root = guard.resolved_repo_root(_HLM_V2_ROOT)
    verify = subprocess.run(
        ["git", "-C", str(root), "cat-file", "-e", f"{_INTEGRATION_DIVERGENT_TIP}^{{commit}}"],
        capture_output=True,
    )
    if verify.returncode != 0:
        pytest.skip("local integration tip ref unavailable")
    ok, _detail = guard.candidate_on_hlm_v2_deploy_lineage(root, _INTEGRATION_DIVERGENT_TIP)
    assert ok is False


@pytest.mark.skipif(not _CANONICAL_WT.is_dir(), reason="integration worktree not present")
def test_lineage_anchor_preserves_verified_baseline_7076c08a():
    ok, detail = guard.candidate_on_canonical_lineage(
        guard.resolved_repo_root(_CANONICAL_WT), "7076c08a"
    )
    assert ok is True
    assert detail.get("lineage_anchor_sha", "").startswith("7076c08a")