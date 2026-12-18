"""Minimal enforceable read-only views over nested JSON-like session documents."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any


def deep_copy_mutable(data: Mapping[str, Any] | dict[str, Any]) -> dict[str, Any]:
    """Return a private mutable deep copy for legacy bridge calls only."""
    return copy.deepcopy(dict(data))


def freeze_mapping_shallow(data: Mapping[str, Any]) -> Mapping[str, Any]:
    """One-level immutable view (values may still be mutable containers)."""
    return MappingProxyType(dict(data))


class ReadOnlySessionDocument:
    """Holds an isolated session snapshot; callers never pass live mutable dicts into legacy code."""

    __slots__ = ("_private",)

    def __init__(self, source: Mapping[str, Any] | dict[str, Any]) -> None:
        self._private = deep_copy_mutable(source)

    def legacy_mutable_copy(self) -> dict[str, Any]:
        """Use only inside approved legacy bridges (state machine, persistence adapters)."""
        return deep_copy_mutable(self._private)

    def to_readonly_mapping(self) -> Mapping[str, Any]:
        return freeze_mapping_shallow(self._private)

    def get(self, key: str, default: Any = None) -> Any:
        return self._private.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self._private[key]