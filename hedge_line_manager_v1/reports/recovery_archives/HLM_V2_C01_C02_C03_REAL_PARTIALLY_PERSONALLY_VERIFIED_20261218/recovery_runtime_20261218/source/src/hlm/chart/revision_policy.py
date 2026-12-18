"""Mandatory preview revision for external chart mutations."""

from __future__ import annotations

from .commands import ChartLineWriteKind

EXTERNAL_LINE_MUTATION_KINDS = frozenset(
    {
        ChartLineWriteKind.CREATE_LINE,
        ChartLineWriteKind.UPDATE_OPERATOR_PRICE,
        ChartLineWriteKind.UPDATE_CALCULATED_LINE,
        ChartLineWriteKind.REMOVE_LINE,
    }
)


def external_revision_blocker(
    *,
    kind: ChartLineWriteKind,
    expected_preview_revision: int | None,
    internal_projection: bool,
) -> str | None:
    if internal_projection:
        return None
    if kind not in EXTERNAL_LINE_MUTATION_KINDS:
        return None
    if expected_preview_revision is None:
        return "preview_revision_required_for_external_mutation"
    return None