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
) -> list[dict[str, Any]]:
    sid = hedge_setup_id
    sym = symbol.upper()
    out: list[dict[str, Any]] = []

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
                "drag_handler": kind if draggable and kind in ("long_tp", "short_sl") else None,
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
    if long_tp_price:
        out.append(
            _hline(
                "long_tp",
                long_tp_price,
                color="#43a047",
                line_style="solid",
                label="LONG TP",
                label_x_frac=0.42,
                locked=False,
                draggable=True,
            )
        )
    if short_open and short_sl_price:
        out.append(
            _hline(
                "short_sl",
                short_sl_price,
                color="#e53935",
                line_style="solid",
                label="SHORT SL",
                label_x_frac=0.66,
                locked=False,
                draggable=True,
            )
        )
    return out