"""In-process single-flight and duplicate-submit guard (not a persistent ledger)."""

from __future__ import annotations

import threading

from hlm.safety.rejection_codes import DUPLICATE_OPERATION_SUBMISSION

from .models import ExecutionOperationResult


class InFlightOperationGuard:
    """
    Serializes concurrent attempts for the same ``operation_id`` and blocks repeat transport.

    Not a competing execution ledger — complements legacy order_map / coordinator pending actions.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._in_flight: set[str] = set()
        self._transport_completed: set[str] = set()

    def try_begin(self, operation_id: str) -> str | None:
        with self._lock:
            if operation_id in self._transport_completed or operation_id in self._in_flight:
                return DUPLICATE_OPERATION_SUBMISSION
            self._in_flight.add(operation_id)
        return None

    def complete(self, operation_id: str, result: ExecutionOperationResult) -> None:
        with self._lock:
            self._in_flight.discard(operation_id)
            if result.exchange_acknowledged or result.dry_run:
                self._transport_completed.add(operation_id)

    def reset(self) -> None:
        with self._lock:
            self._in_flight.clear()
            self._transport_completed.clear()