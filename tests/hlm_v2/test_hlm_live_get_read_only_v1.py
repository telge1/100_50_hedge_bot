"""V2 gate: live_get read-only tests live under dashboard/research_charts/tests."""

from pathlib import Path
import sys


def _ensure_paths():
    root = Path(__file__).resolve().parents[2]
    for p in (root / "src", root / "dashboard"):
        sp = str(p)
        if sp not in sys.path:
            sys.path.insert(0, sp)


def test_live_get_read_only_research_charts_tests_importable():
    _ensure_paths()
    import dashboard.research_charts.tests.test_hlm_live_get_read_only_v1 as mod  # noqa: F401

    assert hasattr(mod, "test_live_get_light_existing_preview_no_persistence")