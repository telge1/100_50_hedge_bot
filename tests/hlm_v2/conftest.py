from __future__ import annotations

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_SRC = _REPO / "src"
_DASH = _REPO / "dashboard"
for p in (_SRC, _DASH, _REPO):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


def repo_root() -> Path:
    return _REPO


def fixture_session_path(name: str) -> Path:
    return _REPO / "tests" / "hlm_v2" / "fixtures" / name


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: optional high-volume observability benchmarks")