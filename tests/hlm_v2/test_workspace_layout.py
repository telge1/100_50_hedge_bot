"""Cursor / VS Code workspace layout contracts for HLM Modular V2."""

from __future__ import annotations

import json
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_WORKSPACE = _REPO / "hlm-modular-v2.code-workspace"

# Prominent V2 navigation roots (paths relative to repository root).
_REQUIRED_FOLDERS: tuple[tuple[str, str], ...] = (
    ("src/hlm", "HLM V2 · src/hlm"),
    ("dashboard", "Dashboard & HLM runtime"),
    ("tests", "Tests"),
    ("config", "Config"),
    ("hedge_line_manager_v1/tools", "Tools"),
    ("docs", "Docs"),
    ("reports", "Reports"),
    (".cursor/rules", "Cursor rules"),
)

_ARCHIVE_ROOT_NAME = "Historical & unrelated"
_ESSENTIALS_ROOT_NAME = "Repo essentials"


def _load_workspace() -> dict:
    payload = json.loads(_WORKSPACE.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def test_workspace_file_exists_and_parses() -> None:
    assert _WORKSPACE.is_file()
    folders = _load_workspace().get("folders")
    assert isinstance(folders, list) and folders


def test_prominent_folder_roots_exist_on_disk() -> None:
    missing: list[str] = []
    for rel, _name in _REQUIRED_FOLDERS:
        if not (_REPO / rel).exists():
            missing.append(rel)
    assert missing == [], missing


def test_workspace_declares_prominent_roots() -> None:
    folders = _load_workspace()["folders"]
    by_path = {entry["path"]: entry.get("name", "") for entry in folders}
    for rel, display in _REQUIRED_FOLDERS:
        assert rel in by_path, f"missing workspace folder for {rel}"
        assert by_path[rel] == display


def test_workspace_pytest_cwd_points_at_repo_root() -> None:
    settings = _load_workspace().get("settings") or {}
    cwd = settings.get("python.testing.cwd")
    assert cwd == str(_REPO.resolve())


def test_archive_and_essentials_views_use_repository_root() -> None:
    folders = _load_workspace()["folders"]
    names = [f.get("name") for f in folders if f.get("path") == "."]
    assert _ARCHIVE_ROOT_NAME in names
    assert _ESSENTIALS_ROOT_NAME in names


def test_python_analysis_includes_src_and_dashboard() -> None:
    settings = _load_workspace().get("settings") or {}
    extra = settings.get("python.analysis.extraPaths") or []
    root = str(_REPO.resolve())
    assert f"{root}/src" in extra
    assert f"{root}/dashboard" in extra
    assert root in extra