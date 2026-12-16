"""Byte fingerprints for Dec 15 chart baseline restore (manifest-verified).

JS chart bundles may gain authorized P1-only deltas; see test_p1_reset_perf_fingerprints_v1.py.
`hlm_live_preview_drag_v1.py` must remain on the Dec 15 drag baseline unless explicitly authorized.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

_DEC15_DRAG_BASELINE = {
    REPO / "dashboard/research_charts/hlm_live_preview_drag_v1.py": (
        "f9e3f8916bd711896f93272998d8938991496642d266a417774727badc82b0e7"
    ),
}

# Frozen reference (pre-P1 RESET perf); not asserted on JS after authorized P1 deltas.
_DEC15_CHART_JS_REFERENCE = {
    REPO / "dashboard/static/js/research/research_charts.js": (
        "3b3e0248ed71487350918974465f9fc3719044860ba2ce9ee1deed1b7ca438e1"
    ),
    REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js": (
        "2bd9eb4d5beb0b0b4ec7aa696120ef8486c782badcea5ca1329776798c0f0c2b"
    ),
}

_EXPECTED = {**_DEC15_DRAG_BASELINE}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    "path,expected",
    list(_EXPECTED.items()),
    ids=[p.name for p in _EXPECTED],
)
def test_chart_baseline_file_fingerprint(path: Path, expected: str):
    assert path.is_file(), f"missing {path}"
    actual = _sha256(path)
    assert actual == expected, f"{path}: expected {expected}, got {actual}"