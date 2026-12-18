"""Disposable-git tests for assignment scope enforcement (not in 1038 manifest)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_PROD = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev")
_TOOLS = _PROD / "hedge_line_manager_v1" / "tools"
_SCOPE_PY = _TOOLS / "hlm_assignment_scope_staged_v1.py"

sys.path.insert(0, str(_TOOLS))
import hlm_assignment_scope_staged_v1 as scope_mod  # noqa: E402


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture()
def mini_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "scope@test")
    _git(repo, "config", "user.name", "scope")
    (repo / "hedge_line_manager_v1" / "tools").mkdir(parents=True)
    (repo / "functional" / "a.py").parent.mkdir(parents=True)
    (repo / "functional" / "a.py").write_text("v1\n", encoding="utf-8")
    (repo / "functional" / "b.py").write_text("v1\n", encoding="utf-8")
    (repo / "readme.txt").write_text("ok\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    baseline = _git(repo, "rev-parse", "HEAD").stdout.strip()
    manifest = tmp_path / "mini.sha256"
    manifest.write_text(
        f"{'0'*64}  functional/a.py\n"
        f"{'0'*64}  functional/b.py\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HLM_ASSIGNMENT_SCOPE_MANIFEST", str(manifest))
    scope_text = (
        f"baseline {baseline}\n"
        "permit functional/a.py\n"
        "require functional/a.py\n"
    )
    scope_file = repo / ".hlm_assignment_scope"
    scope_file.write_text(scope_text, encoding="utf-8")
    monkeypatch.setenv("HLM_ASSIGNMENT_SCOPE_FILE", str(scope_file))
    return repo


def test_missing_scope_blocks_hlm_staged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "a@b.c")
    _git(repo, "config", "user.name", "a")
    (repo / "hedge_line_manager_v1" / "x.py").parent.mkdir(parents=True)
    (repo / "hedge_line_manager_v1" / "x.py").write_text("# x\n")
    _git(repo, "add", "hedge_line_manager_v1/x.py")
    manifest = tmp_path / "m.sha256"
    manifest.write_text(f"{'0'*64}  other\n", encoding="utf-8")
    monkeypatch.setenv("HLM_ASSIGNMENT_SCOPE_MANIFEST", str(manifest))
    monkeypatch.delenv("HLM_ASSIGNMENT_SCOPE_FILE", raising=False)
    ok, errors = scope_mod.evaluate(repo)
    assert ok is False
    assert any("scope file missing" in e for e in errors)


def test_valid_scope_passes(mini_repo: Path) -> None:
    path = mini_repo / "functional" / "a.py"
    path.write_text("v2\n", encoding="utf-8")
    _git(mini_repo, "add", "functional/a.py")
    ok, errors = scope_mod.evaluate(mini_repo)
    assert ok is True, errors


def test_unauthorized_staged_rejected(mini_repo: Path) -> None:
    (mini_repo / "hedge_line_manager_v1" / "tools" / "extra.py").write_text("# e\n")
    _git(mini_repo, "add", "hedge_line_manager_v1/tools/extra.py")
    ok, errors = scope_mod.evaluate(mini_repo)
    assert ok is False
    assert any("staged path not permitted" in e for e in errors)


def test_unauthorized_functional_wt_detected(mini_repo: Path) -> None:
    repo = mini_repo
    (repo / "functional" / "b.py").write_text("dirty\n", encoding="utf-8")
    (repo / "hedge_line_manager_v1" / "tools" / "probe.py").write_text("# p\n", encoding="utf-8")
    scope_path = Path(os.environ["HLM_ASSIGNMENT_SCOPE_FILE"])
    text = scope_path.read_text(encoding="utf-8")
    scope_path.write_text(
        text + "permit hedge_line_manager_v1/tools/probe.py\n",
        encoding="utf-8",
    )
    _git(repo, "add", "hedge_line_manager_v1/tools/probe.py")
    ok, errors = scope_mod.evaluate(repo)
    assert ok is False, errors
    assert any("functional working-tree change" in e for e in errors)


def test_unrelated_non_hlm_commit_skips_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "r2"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "a@b.c")
    _git(repo, "config", "user.name", "a")
    (repo / "notes.txt").write_text("n\n")
    _git(repo, "add", "notes.txt")
    manifest = tmp_path / "m2.sha256"
    manifest.write_text(f"{'0'*64}  functional/z.py\n", encoding="utf-8")
    monkeypatch.setenv("HLM_ASSIGNMENT_SCOPE_MANIFEST", str(manifest))
    monkeypatch.delenv("HLM_ASSIGNMENT_SCOPE_FILE", raising=False)
    ok, errors = scope_mod.evaluate(repo)
    assert ok is True, errors


def test_invalid_scope_rejected(mini_repo: Path) -> None:
    scope_path = Path(os.environ["HLM_ASSIGNMENT_SCOPE_FILE"])
    scope_path.write_text("baseline deadbeef\npermit functional/a.py\n", encoding="utf-8")
    (mini_repo / "hedge_line_manager_v1" / "tools" / "z.py").write_text("# z\n", encoding="utf-8")
    _git(mini_repo, "add", "hedge_line_manager_v1/tools/z.py")
    ok, errors = scope_mod.evaluate(mini_repo)
    assert ok is False, errors


def test_main_cli_zero_on_skip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HLM_ASSIGNMENT_SCOPE_FILE", raising=False)
    monkeypatch.delenv("HLM_ASSIGNMENT_SCOPE_MANIFEST", raising=False)
    repo = tmp_path / "r3"
    repo.mkdir()
    _git(repo, "init", "-q")
    proc = subprocess.run(
        [sys.executable, str(_SCOPE_PY), "--root", str(repo)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    assert "PASS" in proc.stdout