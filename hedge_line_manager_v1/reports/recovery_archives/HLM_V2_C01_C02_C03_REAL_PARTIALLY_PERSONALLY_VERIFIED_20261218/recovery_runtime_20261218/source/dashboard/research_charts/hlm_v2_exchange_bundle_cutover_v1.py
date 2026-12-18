"""Isolated V2 REST cutover for ``fetch_exchange_bundle`` (feature-flagged)."""

from __future__ import annotations

from typing import Any

from hlm.exchange.bybit.rest import (
    BybitRestSnapshotPort,
    ExchangeSnapshotRequest,
    compose_exchange_snapshot,
    legacy_bundle_dict_from_composed,
)

from .hlm_bybit_read_coalesce_v1 import coalesced_read
from .hlm_v2_bybit_legacy_read_transport_v1 import (
    LegacyReadonlyBybitTransport,
    LegacyReadonlyTransportDeps,
    default_legacy_readonly_deps,
)
from . import hlm_bybit_readonly_v1 as ro
from .hlm_v2_bybit_rest_bridge_v1 import auth_probe_from_legacy_status


def fetch_exchange_bundle_v2(
    symbol: str,
    *,
    use_cache: bool = True,
    deps: LegacyReadonlyTransportDeps | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """
    Single coalesced V2 composed snapshot — does not run legacy per-section coalesce in parallel.
    """
    sym = symbol.strip().upper()
    transport_deps = deps or default_legacy_readonly_deps()

    def _bundle() -> dict[str, Any]:
        status = ro.private_read_status()
        auth = auth_probe_from_legacy_status(status)
        transport = LegacyReadonlyBybitTransport(transport_deps)
        port = BybitRestSnapshotPort(transport)
        request = ExchangeSnapshotRequest.legacy_preview_bundle(sym)
        composed = compose_exchange_snapshot(
            port,
            request,
            auth,
            correlation_id=correlation_id or f"bundle-v2:{sym}",
        )
        out = legacy_bundle_dict_from_composed(composed, authoritative=True)
        out["cache_eligible"] = use_cache
        out["exchange_bundle_path"] = "v2_rest_composed"
        if not status.get("private_read_enabled"):
            out["read_error"] = str(status.get("reason") or "private_read_blocked")[:200]
        return out

    return coalesced_read(f"exchange_bundle_v2:{sym}", _bundle, use_cache=use_cache)