from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SRC = _REPO / "src"
_DASH = _REPO / "dashboard"
_DEFAULT_POOLS = Path("/home/telgenbuescher/projects/pools+ob+delta_bot")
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
    if _DEFAULT_POOLS.is_dir():
        os.environ.setdefault("POOLS_OB_DELTA_BOT_ROOT", str(_DEFAULT_POOLS))


@pytest.fixture(autouse=True)
def _isolate_real_exec_data_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent reconciliation shims from pinning REAL session writes to production paths."""
    monkeypatch.delenv("HLM_LIVE_REAL_EXEC_DATA_DIR", raising=False)


@pytest.fixture(scope="session", autouse=True)
def _wire_hlm_v2_dashboard_runtime_ports() -> None:
    """Ensure reconciliation/execution ports and normalize trace for V2 tests."""
    from research_charts.hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    _wire_execution_runtime_ports()