"""Priority worker wake from owned order lifecycle (no execution.fast required)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_order_authority_v1 import observation_lifecycle_evidence
from .hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN, MAIN_SHORT_OPEN
from .hlm_direction_config_v1 import established_session_primary_side


def _dec(val: Any) -> Decimal | None:
    try:
        return Decimal(str(val))
    except Exception:
        return None


def priority_wake_hint_from_order_result(
    result: dict[str, Any],
    *,
    session_doc: dict[str, Any],
) -> dict[str, Any] | None:
    if result.get("ownership") != "owned":
        return None
    if result.get("duplicate_filled_message"):
        return None
    lc = dict(result.get("lifecycle") or {})
    obs_updated = int((result.get("observation") or {}).get("updated_time_ms") or lc.get("updated_time_ms") or 0)
    sym = str(session_doc.get("symbol") or result.get("symbol") or "").upper()
    sid = str(session_doc.get("live_setup_id") or "")
    oid = str(lc.get("order_id") or "")
    action = str(result.get("action") or "")
    cum = _dec(lc.get("cum_exec_qty")) or Decimal("0")
    if lc.get("is_untriggered") or (lc.get("order_status") == "Untriggered"):
        return None
    if not lc.get("is_filled") and cum <= 0:
        return None
    token = f"{oid or 'none'}:{obs_updated or cum}"
    if action in (MAIN_LONG_OPEN, MAIN_SHORT_OPEN) or (session_doc.get("order_map") or {}).get(LIVE_ENTRY_REF, {}).get("order_id") == oid:
        return {
            "exec_id": f"order_lifecycle_entry:{token}",
            "symbol": sym,
            "live_setup_id": sid,
            ("confirmed_short_qty" if established_session_primary_side(session_doc) == "short"
             else "confirmed_long_qty"): str(cum or lc.get("original_qty") or ""),
            "source": "order_lifecycle_entry_filled",
            "order_id": oid,
        }
    if action == HEDGE_OPEN_50:
        return {
            "exec_id": f"order_lifecycle_hedge:{token}",
            "symbol": sym,
            "live_setup_id": sid,
            "source": "order_lifecycle_hedge_progress",
            "order_id": oid,
            "hedge_cum_exec_qty": str(cum),
        }
    if lc.get("is_filled") or cum > 0:
        return {
            "exec_id": f"order_lifecycle_order:{token}",
            "symbol": sym,
            "live_setup_id": sid,
            "source": "order_lifecycle_progress",
            "order_id": oid,
            "cum_exec_qty": str(cum),
            "action": action,
        }
    return None