"""HLM SIM JSON store directory resolution (parity with legacy dev runtime)."""

from __future__ import annotations

import os
from pathlib import Path


def _env_truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def resolve_hlm_sim_data_dir(default_parent: Path) -> Path:
    """HLM JSON stores only — does not relocate production drawings.json."""
    if _env_truthy("HLM_DEV_MODE") or _env_truthy("HLM_DEV_DASHBOARD"):
        raw = os.environ.get("HLM_USER_DATA_DIR", "").strip()
        if raw:
            return Path(raw).expanduser().resolve()
        return (default_parent / "user_data").resolve()
    if _env_truthy("HLM_SIM_ENABLED"):
        raw = os.environ.get("HLM_SIM_USER_DATA_DIR", "").strip()
        if raw:
            path = Path(raw).expanduser().resolve()
        else:
            path = default_parent / "hlm_sim_prod_v1"
        path.mkdir(parents=True, exist_ok=True)
        return path
    return default_parent