"""Single allowlisted legacy import surface for central state derivation (LEG-003)."""

from __future__ import annotations

from typing import Any


def build_central_state_snapshot(
    doc: dict[str, Any],
    *,
    open_orders: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from research_charts.hlm_central_state_snapshot_v1 import build_central_state_snapshot as _build

    return _build(doc, open_orders=open_orders)


def merge_lifecycle(doc: dict[str, Any]) -> dict[str, Any]:
    from research_charts.hlm_hedge_lifecycle_v1 import merge_lifecycle as _merge

    return dict(_merge(doc))


def evaluate_s10_completed_eligibility(
    doc: dict[str, Any],
    lifecycle: dict[str, Any],
    *,
    flat: dict[str, Any] | None = None,
    open_orders: list[dict[str, Any]] | None = None,
) -> tuple[bool, list[str]]:
    from research_charts.hlm_central_state_snapshot_v1 import (
        classify_flat_evidence,
        evaluate_s10_completed_eligibility as _eval,
    )

    flat_ev = flat or classify_flat_evidence(doc)
    return _eval(doc, lifecycle, flat=flat_ev, open_orders=open_orders)