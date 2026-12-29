"""Shared exchange timestamp normalization.

Exchange observation time is never replaced by local receipt
time or monotonic time.
"""

from collections.abc import Iterable


def parse_exchange_ms(value: object) -> int | None:
    """Validate an exchange Unix timestamp in milliseconds."""
    try:
        ms = int(str(value))
    except (TypeError, ValueError):
        return None

    return ms if 10**12 <= ms < 10**13 else None


def exchange_ms_to_seconds(value: object) -> float | None:
    """Convert a valid exchange timestamp to Unix seconds."""
    ms = parse_exchange_ms(value)
    return ms / 1000.0 if ms is not None else None


def earliest_exchange_ms(values: Iterable[object]) -> int | None:
    """Return the oldest response time when all times are valid."""
    timestamps = []

    for value in values:
        ms = parse_exchange_ms(value)
        if ms is None:
            return None
        timestamps.append(ms)

    return min(timestamps) if timestamps else None
