"""Developer charts behind dash.immotel.de/developer-charts (proxy + isolation)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev

_PROD_SESSIONS_DEFAULT = Path(
    "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/logs/sessions.json"
)

_prod_sessions_cache: dict[str, Any] = {}
_prod_sessions_mtime: float = 0.0


def public_url_prefix() -> str:
    raw = os.environ.get("HLM_DEV_PUBLIC_PREFIX", "").strip().rstrip("/")
    return raw if raw.startswith("/") else ("/" + raw if raw else "")


def bind_host() -> str:
    if hlm_dev.dev_mode_enabled():
        return os.environ.get("HLM_DEV_BIND_HOST", "127.0.0.1").strip() or "127.0.0.1"
    return "0.0.0.0"


def allowed_roles() -> frozenset[str]:
    raw = os.environ.get("HLM_DEV_CHARTS_ROLES", "admin").strip()
    return frozenset(r.strip() for r in raw.split(",") if r.strip())


def user_may_access_dev_charts(user: dict[str, Any] | None) -> bool:
    if not user:
        return False
    if not hlm_dev.dev_mode_enabled():
        return True
    role = str(user.get("role") or "viewer")
    return role in allowed_roles()


def _prod_sessions_path() -> Path | None:
    raw = os.environ.get("HLM_DEV_PROD_SESSIONS_PATH", "").strip()
    if raw:
        return Path(raw).expanduser()
    if _PROD_SESSIONS_DEFAULT.is_file():
        return _PROD_SESSIONS_DEFAULT
    return None


def lookup_prod_session(session_id: str) -> dict[str, Any] | None:
    path = _prod_sessions_path()
    if not path or not path.is_file() or not session_id:
        return None
    global _prod_sessions_cache, _prod_sessions_mtime
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    if mtime != _prod_sessions_mtime:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            _prod_sessions_cache = raw if isinstance(raw, dict) else {}
            _prod_sessions_mtime = mtime
        except (OSError, json.JSONDecodeError):
            return None
    user = _prod_sessions_cache.get(session_id)
    return user if isinstance(user, dict) else None


def dev_banner_html() -> str:
    if not hlm_dev.dev_mode_enabled():
        return ""
    return (
        '<div class="hlm-dev-access-banner" role="status">'
        "DEVELOPMENT – ORDER EXECUTION DISABLED"
        "</div>"
    )