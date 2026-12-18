"""In-memory idempotent hedge-setup fill ledger (simulation only).

Authoritative implementation: ``hlm.accounting`` (Phase 3c.1 bridge).
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
if _SRC.is_dir():
    _src = str(_SRC)
    if _src not in sys.path:
        sys.path.insert(0, _src)

from hlm.accounting import (  # noqa: E402
    AccountingFill as HlmSetupFill,
    AccountingState as HlmAccountingState,
    apply_fill,
    replay_ledger,
    replay_ledger_prefix,
)

__all__ = [
    "HlmAccountingState",
    "HlmSetupFill",
    "apply_fill",
    "replay_ledger",
    "replay_ledger_prefix",
]