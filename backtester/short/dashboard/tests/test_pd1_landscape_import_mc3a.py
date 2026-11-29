"""Ensure pd1 landscape viewer can import contract symbols (MC3A fix)."""

from __future__ import annotations


def test_historical_window_imports_viewer_scope():
    from pd1_landscape_viewer_v1 import historical_window_v1 as hw

    assert hw.ALLOWED_VIEWER_SCOPES is not None
    assert ("5m", 1) in hw.ALLOWED_VIEWER_SCOPES
