"""Setup-scoped order ownership (legacy import path)."""

from __future__ import annotations

try:
    from hlm.execution.order_ownership import *  # noqa: F403
except ImportError:  # legacy-only PYTHONPATH (no ``src``)
    import importlib.util
    from pathlib import Path

    _body_path = (
        Path(__file__).resolve().parents[2] / "src/hlm/execution/order_ownership.py"
    )
    _spec = importlib.util.spec_from_file_location("_hlm_order_ownership_v1_body", _body_path)
    if _spec is None or _spec.loader is None:
        raise
    _mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_mod)
    globals().update(
        {k: v for k, v in vars(_mod).items() if not k.startswith("_") or k in ("__all__",)}
    )