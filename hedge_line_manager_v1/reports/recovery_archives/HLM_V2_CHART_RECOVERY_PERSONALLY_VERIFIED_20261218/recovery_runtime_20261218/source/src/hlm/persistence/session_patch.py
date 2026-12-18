"""In-memory REAL session patch merge (599d08ef parity)."""

from __future__ import annotations

from typing import Any

SESSION_PATCH_UNSET = object()


def _merge_mapping_field(target: dict[str, Any], key: str, value: Any) -> None:
    if not isinstance(value, dict):
        target[key] = value
        return
    cur = target.get(key)
    if isinstance(cur, dict):
        merged = dict(cur)
        merged.update(value)
        target[key] = merged
    else:
        target[key] = dict(value)


def merge_session_doc_patch(target: dict[str, Any], patch: dict[str, Any]) -> None:
    """Apply in-memory session mutations onto the latest on-disk document (no full replace)."""
    skip = frozenset({"state_revision", "updated_at", "data_source", "hlm_session_revision_stale_catch_up"})
    for key, value in patch.items():
        if key in skip:
            continue
        if value is SESSION_PATCH_UNSET:
            target.pop(key, None)
            continue
        if key in ("order_map", "hedge_submit_pending_identity"):
            _merge_mapping_field(target, key, value)
        else:
            target[key] = value


__all__ = ["SESSION_PATCH_UNSET", "merge_session_doc_patch"]