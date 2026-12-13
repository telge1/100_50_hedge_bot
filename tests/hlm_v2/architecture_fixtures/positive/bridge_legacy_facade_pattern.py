"""Mirrors approved state_machine facade bridge imports."""


def build() -> None:
    from research_charts.hlm_central_state_snapshot_v1 import build_central_state_snapshot

    return build_central_state_snapshot