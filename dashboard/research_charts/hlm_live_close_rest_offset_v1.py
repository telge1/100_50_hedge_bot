"""Close Rest % offset from Hedge Open — bridge to ``hlm.strategy.close_rest`` (Phase 1b.5)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC = _REPO_ROOT / "src"
if _SRC.is_dir():
    _src = str(_SRC)
    if _src not in sys.path:
        sys.path.insert(0, _src)

from hlm.strategy.close_rest import (  # noqa: E402
    CLOSE_REST_OFFSET_SEMANTICS_LEGACY,
    CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
    DEFAULT_CLOSE_REST_OFFSET_DISPLAY,
    CloseRestTriggerInput,
    canonical_close_rest_offset_display,
    compute_close_rest_trigger,
    effective_close_rest_offset_raw,
    migrate_close_rest_offset_legacy,
    parse_close_rest_offset_from_strategy,
    parse_close_rest_offset_percent,
)
from .hlm_instrument_precision_v1 import get_instrument_meta  # noqa: E402

HEDGE_OPEN_ACTION = "hedge_open_50"


def close_rest_trigger_from_hedge_open(
    *,
    symbol: str,
    hedge_open_price: Decimal,
    offset_raw: str | None,
    strategy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    meta = get_instrument_meta(sym)
    if not meta:
        parsed_only = (
            parse_close_rest_offset_from_strategy(strategy)
            if strategy is not None
            else parse_close_rest_offset_percent(offset_raw, apply_legacy_migration=False)
        )
        if not parsed_only.get("ok"):
            return {**parsed_only, "trigger_price": None}
        return {"ok": False, "error": "instrument_meta_missing", "trigger_price": None}
    tick = Decimal(str(meta["tick_size"]))
    dec = int(meta.get("price_scale") if meta.get("price_scale") is not None else 8)
    return compute_close_rest_trigger(
        CloseRestTriggerInput(
            hedge_open_price=hedge_open_price,
            offset_raw=offset_raw,
            strategy=strategy,
            tick_size=tick,
            price_decimal_places=dec,
        )
    )


def _hedge_open_from_preview(preview: dict[str, Any]) -> str | None:
    for row in preview.get("action_lines") or []:
        if str(row.get("hedge_action") or "") == HEDGE_OPEN_ACTION:
            px = row.get("trigger_price_exchange") or row.get("trigger_price_raw")
            if px not in (None, ""):
                return str(px)
    return None


def _hedge_open_from_chart(
    session: Any | None,
    symbol: str,
    *,
    active_setup_id: str | None = None,
) -> str | None:
    if session is None:
        return None
    from .hlm_live_transfer_v1 import collect_sim_hlines
    from .hlm_instrument_precision_v1 import round_trade_price

    sym = symbol.upper()
    for row in collect_sim_hlines(session, sym, active_setup_id=active_setup_id):
        if str(row.get("hedge_action") or "") != HEDGE_OPEN_ACTION:
            continue
        px = row.get("price")
        if px is None:
            continue
        px_ex = round_trade_price(sym, Decimal(str(px)))
        return format(px_ex, "f")
    return None


def resolve_hedge_open_price_for_close_rest(
    preview: dict[str, Any],
    session: Any | None = None,
) -> str | None:
    open_px = _hedge_open_from_preview(preview)
    if open_px:
        return open_px
    setup = str(preview.get("hedge_setup_id") or "").replace("-live", "") or None
    return _hedge_open_from_chart(session, str(preview.get("symbol") or ""), active_setup_id=setup)


def close_rest_offset_status(
    *,
    symbol: str,
    offset_raw: str | None,
    hedge_open_price: str | Decimal,
    strategy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if strategy is not None:
        parsed = parse_close_rest_offset_from_strategy(strategy)
    else:
        parsed = parse_close_rest_offset_percent(offset_raw, apply_legacy_migration=False)
    if not parsed.get("ok"):
        return {
            "ok": False,
            "error": parsed.get("error"),
            "display": parsed.get("display"),
            "trigger_preview": None,
        }
    try:
        entry = hedge_open_price if isinstance(hedge_open_price, Decimal) else Decimal(str(hedge_open_price))
    except Exception:
        return {
            "ok": False,
            "error": "invalid_hedge_open_price",
            "display": parsed.get("display"),
            "trigger_preview": None,
        }
    calc = close_rest_trigger_from_hedge_open(
        symbol=symbol.upper(),
        hedge_open_price=entry,
        offset_raw=parsed.get("display"),
    )
    return {
        "ok": bool(calc.get("ok")),
        "display": parsed.get("display"),
        "signed_percent_display": parsed.get("signed_percent_display"),
        "signed_percent": format(parsed.get("signed_percent"), "f") if parsed.get("signed_percent") is not None else None,
        "trigger_preview": calc.get("trigger_price"),
        "hedge_open_price": calc.get("hedge_open_price"),
        "offset_direction_label": calc.get("offset_direction_label"),
        "migration": parsed.get("migration"),
        "semantics": CLOSE_REST_OFFSET_SEMANTICS_SIGNED_V2,
        "error": calc.get("error"),
    }


def close_rest_offset_status_for_preview(
    preview: dict[str, Any] | None,
    session: Any | None = None,
) -> dict[str, Any]:
    if not preview:
        return {"ok": False, "error": "no_preview"}
    strat = preview.get("strategy") or {}
    sym = str(preview.get("symbol") or "")
    open_px = resolve_hedge_open_price_for_close_rest(preview, session=session)
    if not open_px:
        parsed = parse_close_rest_offset_from_strategy(strat if isinstance(strat, dict) else {})
        if not parsed.get("ok"):
            return {
                "ok": False,
                "error": parsed.get("error"),
                "display": parsed.get("display"),
                "trigger_preview": None,
            }
        return {
            "ok": True,
            "display": parsed.get("display"),
            "signed_percent_display": parsed.get("signed_percent_display"),
            "trigger_preview": None,
            "reason": "missing_hedge_open_line",
            "parsed": {k: parsed[k] for k in parsed if k not in ("uses_default",)},
            "migration": parsed.get("migration"),
        }
    return close_rest_offset_status(
        symbol=sym,
        offset_raw=None,
        hedge_open_price=open_px,
        strategy=strat if isinstance(strat, dict) else {},
    )