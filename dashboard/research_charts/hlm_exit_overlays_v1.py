"""Build readonly/draggable HLM exit overlays for TRP chart."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

HLM_EXIT_NS = "hlm_exit"


def overlay_id(setup_id: str, kind: str) -> str:
    return f"hlm-exit:{setup_id}:{kind}"


def build_exit_overlay_payloads(
    *,
    hedge_setup_id: str,
    symbol: str,
    combined_be_price: str,
    long_tp_price: str | None,
    short_sl_price: str | None,
    short_open: bool,
    selected: str | None = None,
    include_combined_be: bool = True,
    short_tp_price: str | None = None,
    long_sl_price: str | None = None,
    long_open: bool | None = None,
    profile: Any | None = None,
) -> list[dict[str, Any]]:
    from hlm.core.direction.profile import LONG_PRIMARY_PROFILE

    prof = profile or LONG_PRIMARY_PROFILE
    sid = hedge_setup_id
    sym = symbol.upper()
    out: list[dict[str, Any]] = []
    draggable_kinds = frozenset({"long_tp", "short_sl", "short_tp", "long_sl"})

    def _hline(
        kind: str,
        price: str,
        *,
        color: str,
        line_style: str,
        label: str,
        label_x_frac: float,
        locked: bool,
        draggable: bool,
    ) -> dict[str, Any]:
        oid = overlay_id(sid, kind)
        return {
            "id": oid,
            "type": "line",
            "kind": "horizontal",
            "symbol": sym,
            "price": float(price),
            "label_text": label,
            "axis_price_label": str(price),
            "style": {
                "color": color,
                "width": 2 if kind != "combined_be" else 2,
                "line_style": line_style,
                "opacity": 1.0,
            },
            "metadata": {
                "hlm_system": True,
                "hlm_exit_kind": kind,
                "hedge_setup_id": sid,
                "locked": locked,
                "draggable": draggable,
                "drag_handler": kind if draggable and kind in draggable_kinds else None,
                "label_x_frac": label_x_frac,
                "selected": selected == kind,
            },
            "visible": True,
        }

    if include_combined_be and combined_be_price:
        out.append(
            _hline(
                "combined_be",
                combined_be_price,
                color="#60a5fa",
                line_style="dashed",
                label="COMBINED BREAK-EVEN",
                label_x_frac=0.18,
                locked=True,
                draggable=False,
            )
        )

    tp_leg = prof.dynamic_primary_tp_exit_leg_key
    sl_leg = prof.dynamic_hedge_sl_exit_leg_key
    if prof.is_long_primary():
        tp_px, sl_px = long_tp_price, short_sl_price
        hedge_open = short_open
        tp_label, sl_label = "LONG TP", "SHORT SL"
    else:
        tp_px = short_tp_price or long_tp_price
        sl_px = long_sl_price or short_sl_price
        hedge_open = long_open if long_open is not None else not short_open
        tp_label, sl_label = "SHORT TP", "LONG SL"

    if tp_px:
        out.append(
            _hline(
                tp_leg,
                tp_px,
                color="#43a047",
                line_style="solid",
                label=tp_label,
                label_x_frac=0.42,
                locked=False,
                draggable=True,
            )
        )
    if hedge_open and sl_px:
        out.append(
            _hline(
                sl_leg,
                sl_px,
                color="#e53935",
                line_style="solid",
                label=sl_label,
                label_x_frac=0.66,
                locked=False,
                draggable=True,
            )
        )
    return out