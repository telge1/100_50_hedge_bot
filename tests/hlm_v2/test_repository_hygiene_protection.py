"""Repository hygiene staged checks (Phase 1e.4)."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_MOD_PATH = _REPO / "hedge_line_manager_v1/tools/hlm_repository_hygiene_staged_v1.py"
_spec = importlib.util.spec_from_file_location("hlm_repository_hygiene_staged_v1", _MOD_PATH)
assert _spec and _spec.loader
_hygiene = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_hygiene)
evaluate_staged = _hygiene.evaluate_staged
check_path_rules = _hygiene.check_path_rules

_HYGIENE = _REPO / "hedge_line_manager_v1/tools/hlm_repository_hygiene_staged_v1.py"
_CANONICAL = _REPO / "hedge_line_manager_v1/tools/hlm_canonical_development_preflight_v1.py"


@pytest.fixture
def mini_git(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "hygiene@test"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Hygiene Test"], cwd=root, check=True)
    subprocess.run(["git", "commit", "--allow-empty", "-q", "-m", "init"], cwd=root, check=True)
    return root


def _stage(root: Path, rel: str, content: bytes | str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_bytes(content)
    subprocess.run(["git", "add", rel], cwd=root, check=True)


def test_allows_application_source(mini_git: Path) -> None:
    _stage(mini_git, "src/hlm/strategy/hedge/calculator.py", "def x():\n    return 1\n")
    ok, errs = evaluate_staged(mini_git)
    assert ok, errs


def test_allows_deterministic_fixture(mini_git: Path) -> None:
    _stage(
        mini_git,
        "tests/hlm_v2/fixtures/hedge_f1_baseline_599d08ef.json",
        '{"cases": []}\n',
    )
    ok, errs = evaluate_staged(mini_git)
    assert ok, errs


def test_allows_recovery_checkpoint_doc(mini_git: Path) -> None:
    _stage(
        mini_git,
        "hedge_line_manager_v1/reports/recovery_checkpoints/FOO/CHECKPOINT.md",
        "# checkpoint\n",
    )
    ok, errs = evaluate_staged(mini_git)
    assert ok, errs


def test_blocks_post_recovery_path(mini_git: Path) -> None:
    _stage(
        mini_git,
        "hedge_line_manager_v1/reports/recovery_checkpoints/X/post_recovery/state/x.json",
        "{}",
    )
    ok, errs = evaluate_staged(mini_git)
    assert not ok
    assert any("post_recovery" in e for e in errs)


def test_blocks_generated_log(mini_git: Path) -> None:
    _stage(mini_git, "dashboard/logs/hlm_run.log", "line\n")
    ok, errs = evaluate_staged(mini_git)
    assert not ok
    assert any(".log" in e for e in errs)


def test_blocks_runtime_session_outside_allowlist(mini_git: Path) -> None:
    _stage(mini_git, "scratch/DOGEUSDT_hlm-dogeusdt-x-live_real_exec.json", "{}")
    ok, errs = evaluate_staged(mini_git)
    assert not ok
    assert any("live_real_exec" in e for e in errs)


def test_blocks_synthetic_secret(mini_git: Path) -> None:
    _stage(mini_git, "src/hlm/x.py", 'KEY = "AKIAIOSFODNN7EXAMPLE"\n')
    ok, errs = evaluate_staged(mini_git)
    assert not ok
    assert any("secret" in e.lower() for e in errs)


def test_blocks_oversized_staged_blob(mini_git: Path) -> None:
    _stage(mini_git, "src/hlm/big.txt", "x" * 300_000)
    ok, errs = evaluate_staged(mini_git)
    assert not ok
    assert any("too large" in e for e in errs)


def test_unstaged_not_inspected(mini_git: Path) -> None:
    path = mini_git / "src/hlm/evil.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("nope\n", encoding="utf-8")
    ok, errs = evaluate_staged(mini_git)
    assert ok, errs


def test_path_rules_allow_recovery_allowlist_prefix() -> None:
    p = (
        "hedge_line_manager_v1/reports/recovery_checkpoints/"
        "HLM_V1_TG21_CANONICAL_HISTORICAL_RETIREMENT_20261212/pre_recovery/"
        "state/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json"
    )
    assert check_path_rules(p) == []


def test_canonical_guard_script_still_present() -> None:
    assert _CANONICAL.is_file()
    assert _HYGIENE.is_file()


def test_hygiene_cli_passes_on_empty_stage(mini_git: Path) -> None:
    proc = subprocess.run(
        ["python3", str(_HYGIENE), "--root", str(mini_git)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "PASS" in proc.stdout