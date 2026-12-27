"""Overlap two independent read-only REST calls (same request count, shorter wall time)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable, TypeVar

_T = TypeVar("_T")
_U = TypeVar("_U")


def run_independent_read_pair(
    first: Callable[[], _T],
    second: Callable[[], _U],
) -> tuple[_T, _U]:
    """Run two read-only callables concurrently; each callable must own its I/O session."""
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="hlm_rest_read") as pool:
        fut_first = pool.submit(first)
        fut_second = pool.submit(second)
        return fut_first.result(), fut_second.result()


__all__ = ["run_independent_read_pair"]