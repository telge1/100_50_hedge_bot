"""Context propagation (contextvars) for correlation fields."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

from .models import ObservabilityContext

_bound: ContextVar[ObservabilityContext | None] = ContextVar("hlm_observability_context", default=None)


def get_observability_context() -> ObservabilityContext:
    return _bound.get() or ObservabilityContext()


def bind_observability_context(ctx: ObservabilityContext) -> None:
    _bound.set(ctx)


@contextmanager
def observability_context_scope(ctx: ObservabilityContext) -> Iterator[ObservabilityContext]:
    token = _bound.set(ctx)
    try:
        yield ctx
    finally:
        _bound.reset(token)