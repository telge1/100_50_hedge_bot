"""Shared P4 test helpers (import p3a drive without package-relative imports)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_P3A = Path(__file__).resolve().parent / "test_hlm_native_amend_latency_p3a_position_authority_v1.py"
_spec = importlib.util.spec_from_file_location("hlm_p3a_position_authority_test", _P3A)
_mod = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(_mod)

drive_p3a = _mod._drive
save_p3a = _mod._save