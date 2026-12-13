"""Read-only Bybit REST snapshot port (Phase 2a.1)."""

from .auth import PrivateReadAuthProbe, auth_status_from_legacy_dict
from .models import (
    ExchangeReadOutcome,
    InstrumentMeta,
    InstrumentReadResult,
    OpenOrderSnapshot,
    OpenOrdersReadResult,
    PositionLegSnapshot,
    PositionsReadResult,
    PrivateAuthOutcome,
    PrivateReadAuthStatus,
    ReadonlyExchangeSnapshot,
)
from .normalize import (
    merge_open_order_items,
    normalize_instrument_from_list_item,
    normalize_open_order_info,
    normalize_position_row,
)
from .port import BybitRestSnapshotPort
from .transport import FakeBybitRestTransport, ReadonlyBybitRestTransport, TransportEnvelope

__all__ = [
    "BybitRestSnapshotPort",
    "ExchangeReadOutcome",
    "FakeBybitRestTransport",
    "InstrumentMeta",
    "InstrumentReadResult",
    "OpenOrderSnapshot",
    "OpenOrdersReadResult",
    "PositionLegSnapshot",
    "PositionsReadResult",
    "PrivateAuthOutcome",
    "PrivateReadAuthProbe",
    "PrivateReadAuthStatus",
    "ReadonlyBybitRestTransport",
    "ReadonlyExchangeSnapshot",
    "TransportEnvelope",
    "auth_status_from_legacy_dict",
    "merge_open_order_items",
    "normalize_instrument_from_list_item",
    "normalize_open_order_info",
    "normalize_position_row",
]