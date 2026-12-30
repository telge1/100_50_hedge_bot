"""Wire Position Authority into productive reconcile paths (canonical V2 body)."""

from __future__ import annotations

from hlm.core.timebase import exchange_ms_to_seconds

import copy
import time as _time
from decimal import Decimal
from typing import Any

from hlm.positions.confirmed_runtime import ingest_position_hints, ingest_rest_reconcile
from hlm.positions.confirmed_store import confirmed_store_invalidate_observation
from hlm.positions.models import EvidenceScope
from hlm.positions.reconcile_normalize import normalize_reconcile_positions_bundle

from .reconciliation_port_guard import (
    ReconciliationRuntimePortMissingError,
    require_persist_real_session_port,
    require_productive_reconciliation_ports,
    require_session_apply_ports,
    require_session_patch_unset_port,
    require_ws_position_normalize_port,
)
from hlm.persistence.session_revision import RealSessionPersistError
from hlm.observability import ComponentId, log_decision

from .reconciliation_runtime_ports import RECONCILIATION_PORT_MISSING_TRANSIENT_HINT
from .reconciliation_runtime_ports import reconciliation_runtime_ports


def authority_scope_from_session(session_doc: dict[str, Any] | None) -> dict[str, Any]:
    doc = session_doc or {}
    return {
        "symbol": str(doc.get("symbol") or "").upper(),
        "live_setup_id": str(doc.get("live_setup_id") or ""),
        "trade_generation": doc.get("trade_generation"),
    }


def accounting_hint_from_values(*, long_qty: Any, short_qty: Any) -> dict[str, str]:
    return {
        "long_qty": format(long_qty, "f") if isinstance(long_qty, Decimal) else str(long_qty),
        "short_qty": format(short_qty, "f") if isinstance(short_qty, Decimal) else str(short_qty),
    }


def resolve_trade_generation_for_live_setup(*, symbol: str, live_setup_id: str) -> int | str | None:
    ports = reconciliation_runtime_ports()
    if ports.load_real_session is None:
        return None
    try:
        doc = ports.load_real_session(symbol.upper(), live_setup_id) or {}
        return doc.get("trade_generation")
    except Exception:
        return None


def ws_position_leg_hint(
    *,
    leg: str,
    qty: Decimal | None,
    explicit_zero: bool = False,
    source: str | None = None,
    observation_timestamp: float | None = None,
    received_timestamp: float | None = None,
    avg_entry_price: str | None = None,
    mark_price: str | None = None,
    unrealised_pnl: str | None = None,
    take_profit: str | None = None,
    stop_loss: str | None = None,
    position_status: str | None = None,
    seq: int | None = None,
    updated_time_ms: int | None = None,
    connection_epoch: int | None = None,
) -> dict[str, Any]:
    leg_key = leg.strip().lower()
    hint: dict[str, Any] = {"update_leg": leg_key, "source": source or "ws_position"}
    if observation_timestamp is not None:
        hint["observation_timestamp"] = observation_timestamp
    if received_timestamp is not None:
        hint["received_timestamp"] = received_timestamp
    if explicit_zero:
        hint["long_qty_explicit_zero" if leg_key == "long" else "short_qty_explicit_zero"] = True
        hint[f"{leg_key}_qty"] = "0"
    elif qty is not None:
        hint[f"{leg_key}_qty"] = format(qty, "f")
    if avg_entry_price is not None:
        hint[f"{leg_key}_avg_entry_price"] = avg_entry_price
    if mark_price is not None:
        hint["mark_price"] = mark_price
    if unrealised_pnl is not None:
        hint[f"{leg_key}_unrealised_pnl"] = unrealised_pnl
    if take_profit is not None:
        hint[f"{leg_key}_take_profit"] = take_profit
    if stop_loss is not None:
        hint[f"{leg_key}_stop_loss"] = stop_loss
    if position_status is not None:
        hint[f"{leg_key}_position_status"] = position_status
    if seq is not None:
        hint[f"{leg_key}_seq"] = seq
    if updated_time_ms is not None:
        hint[f"{leg_key}_updated_time_ms"] = updated_time_ms
    if connection_epoch is not None:
        hint["connection_epoch"] = connection_epoch
    return hint


def ws_position_hint_from_normalized_row(
    normalized: dict[str, Any],
    *,
    source: str = "ws_position",
    observation_timestamp: float | None = None,
    received_timestamp: float | None = None,
    connection_epoch: int | None = None,
) -> dict[str, Any]:
    require_ws_position_normalize_port()
    ports = reconciliation_runtime_ports()
    normalize_ws_position_row = ports.normalize_ws_position_row
    assert normalize_ws_position_row is not None

    if normalized.get("ok") and normalized.get("row"):
        row = normalized["row"]
        leg = normalized["leg"]
    else:
        parsed = normalize_ws_position_row(normalized)
        if not parsed.get("ok"):
            return {}
        row = parsed["row"]
        leg = parsed["leg"]

    qty = Decimal(str(row["size"])) if row.get("size_explicit") and row.get("size") is not None else None
    explicit_zero = bool(row.get("size_explicit") and row.get("size") == "0")

    if received_timestamp is None:
        received_timestamp = _time.time()
    obs_ts = observation_timestamp
    if obs_ts is None:
        obs_ts = exchange_ms_to_seconds(row.get("updated_time_ms"))
    return ws_position_leg_hint(
        leg=leg,
        qty=qty if qty is not None and qty > 0 else None,
        explicit_zero=explicit_zero,
        source=source,
        observation_timestamp=obs_ts,
        received_timestamp=received_timestamp,
        avg_entry_price=row.get("avg_entry_price"),
        mark_price=row.get("mark_price"),
        unrealised_pnl=row.get("unrealised_pnl"),
        take_profit=row.get("take_profit"),
        stop_loss=row.get("stop_loss"),
        position_status=row.get("position_status"),
        seq=row.get("seq"),
        updated_time_ms=int(row.get("updated_time_ms") or 0),
        connection_epoch=connection_epoch,
    )


def ws_position_hint_from_probe(
    *,
    long_qty: Decimal | None = None,
    short_qty: Decimal | None = None,
    source: str | None = None,
    timestamp: float | None = None,
) -> dict[str, Any] | None:
    hint: dict[str, Any] = {}
    if long_qty is not None:
        hint["long_qty"] = format(long_qty, "f")
    if short_qty is not None:
        hint["short_qty"] = format(short_qty, "f")
    if source:
        hint["source"] = source
    if timestamp is not None:
        hint["timestamp"] = timestamp
    return hint or None


def update_position_authority_from_reconcile(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    reconcile: dict[str, Any],
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    require_productive_reconciliation_ports()
    sym = symbol.upper()
    norm = normalize_reconcile_positions_bundle(reconcile, symbol=sym)
    bundle = ingest_rest_reconcile(
        symbol=sym,
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        reconcile=reconcile,
        normalized=norm,
        accounting=accounting,
        ws_position_hint=ws_position_hint,
        ws_execution_hint=ws_execution_hint,
    )
    return norm, bundle


def update_position_authority_from_hints(
    *,
    symbol: str,
    live_setup_id: str,
    trade_generation: int | str | None,
    accounting: dict[str, Any] | None = None,
    ws_position_hint: dict[str, Any] | None = None,
    ws_execution_hint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return ingest_position_hints(
        symbol=symbol.upper(),
        live_setup_id=live_setup_id,
        trade_generation=trade_generation,
        accounting=accounting,
        ws_position_hint=ws_position_hint,
        ws_execution_hint=ws_execution_hint,
    )


def attach_position_authority(target: dict[str, Any], bundle: dict[str, Any] | None) -> None:
    if bundle is not None:
        target["position_authority"] = bundle


def _session_discrepancy_from_bundle(
    bundle: dict[str, Any],
    *,
    accounting: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    ports = reconciliation_runtime_ports()
    transient = ports.transient_hint_accounting_mismatch
    if transient is None:
        raise ReconciliationRuntimePortMissingError(RECONCILIATION_PORT_MISSING_TRANSIENT_HINT)
    if transient(bundle, accounting=accounting):
        return None

    conflicts = list(bundle.get("conflicts") or [])
    acct_long = (accounting or {}).get("long_qty")
    acct_short = (accounting or {}).get("short_qty")
    if acct_long is None:
        acct_long = bundle.get("accounting_observed_long_qty")
    if acct_short is None:
        acct_short = bundle.get("accounting_observed_short_qty")
    ex_long = bundle.get("current_long_qty")
    if ex_long is None:
        ex_long = bundle.get("last_confirmed_long_qty")
    ex_short = bundle.get("current_short_qty")
    if ex_short is None:
        ex_short = bundle.get("last_confirmed_short_qty")
    mismatch_long = (
        acct_long is not None
        and ex_long is not None
        and str(acct_long) != str(ex_long)
        and (Decimal(str(acct_long)) > 0 or Decimal(str(ex_long)) > 0)
    )
    mismatch_short = (
        acct_short is not None
        and ex_short is not None
        and str(acct_short) != str(ex_short)
        and (Decimal(str(acct_short)) > 0 or Decimal(str(ex_short)) > 0)
    )
    if not mismatch_long and not mismatch_short and not any(
        c in conflicts for c in ("accounting_long_mismatch", "accounting_short_mismatch")
    ):
        return None
    import logging
    logging.getLogger(__name__).warning(
        "hlm_accounting_position_discrepancy "
        "symbol=%s setup=%s generation=%s source=%s freshness=%s "
        "exchange_long=%s exchange_short=%s "
        "accounting_long=%s accounting_short=%s "
        "rest_long=%s rest_short=%s "
        "last_confirmed_long=%s last_confirmed_short=%s "
        "snapshot_timestamp=%s conflicts=%s",
        bundle.get("symbol"),
        bundle.get("live_setup_id"),
        bundle.get("trade_generation"),
        bundle.get("source"),
        bundle.get("freshness"),
        ex_long,
        ex_short,
        acct_long,
        acct_short,
        bundle.get("observed_rest_long_qty"),
        bundle.get("observed_rest_short_qty"),
        bundle.get("last_confirmed_long_qty"),
        bundle.get("last_confirmed_short_qty"),
        bundle.get("snapshot_timestamp"),
        conflicts,
    )
    return {
        "exchange_long_qty": str(ex_long) if ex_long is not None else None,
        "exchange_short_qty": str(ex_short) if ex_short is not None else None,
        "accounting_long_qty": str(acct_long) if acct_long is not None else None,
        "accounting_short_qty": str(acct_short) if acct_short is not None else None,
        "conflicts": list(
            dict.fromkeys(
                conflicts
                + (["accounting_long_mismatch"] if mismatch_long else [])
                + (["accounting_short_mismatch"] if mismatch_short else [])
            )
        ),
        "position_authority_freshness": bundle.get("freshness"),
        "position_authority_source": bundle.get("source"),
    }


def apply_authoritative_position_authority_to_session(
    session_doc: dict[str, Any],
    bundle: dict[str, Any] | None,
    *,
    accounting: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(session_doc, dict) or not isinstance(bundle, dict) or not bundle:
        return None
    freshness = str(bundle.get("freshness") or "")
    if freshness not in ("fresh", "hint_only"):
        return None
    require_session_apply_ports()
    public = dict(bundle)
    session_doc["position_authority"] = public
    snap = session_doc.get("confirmed_position_snapshot")
    if isinstance(snap, dict):
        snap["position_authority"] = dict(public)
        snap.setdefault("schema", "hlm_confirmed_position_snapshot_v1")
    discrepancy = _session_discrepancy_from_bundle(public, accounting=accounting)
    ports = reconciliation_runtime_ports()
    if discrepancy:
        session_doc["accounting_position_discrepancy"] = discrepancy
        blockers = list((snap or {}).get("reconciliation_blockers") or []) if isinstance(snap, dict) else []
        for code in discrepancy.get("conflicts") or []:
            if code not in blockers:
                blockers.append(code)
        if isinstance(snap, dict):
            snap["reconciliation_blockers"] = blockers
        session_doc["execution_accounting_recovery_recommended"] = True
    else:
        session_doc.pop("accounting_position_discrepancy", None)
        gate = ports.reconcile_execution_accounting_recovery_gate
        assert gate is not None
        gate(session_doc)
    return public


def _position_authority_for_session_patch(bundle: dict[str, Any]) -> dict[str, Any]:
    public = dict(bundle)
    public.pop("observation_seq", None)
    return public


def session_patch_from_position_authority(
    bundle: dict[str, Any] | None,
    *,
    accounting: dict[str, Any] | None = None,
) -> dict[str, Any]:
    patch: dict[str, Any] = {}
    if not isinstance(bundle, dict) or not bundle:
        return patch
    if str(bundle.get("freshness") or "") not in ("fresh", "hint_only"):
        return patch
    require_session_apply_ports()
    ports = reconciliation_runtime_ports()
    session_patch_unset = ports.session_patch_unset
    patch["position_authority"] = _position_authority_for_session_patch(bundle)
    discrepancy = _session_discrepancy_from_bundle(bundle, accounting=accounting)
    if discrepancy:
        patch["accounting_position_discrepancy"] = discrepancy
        patch["execution_accounting_recovery_recommended"] = True
    else:
        require_session_patch_unset_port()
        patch["accounting_position_discrepancy"] = session_patch_unset
        patch["execution_accounting_recovery_recommended"] = session_patch_unset
    return patch


from .worker_dependent_evidence import (  # noqa: F401
    block_worker_dependent_position_evidence,
    merge_pa_persist_failure_block_onto_disk_doc,
)

def _safe_state_revision(doc: dict[str, Any] | None) -> int:
    if not isinstance(doc, dict):
        return 0
    raw = doc.get("state_revision")
    try:
        return int(raw) if raw is not None else 0
    except (TypeError, ValueError):
        return 0


def _disk_revision_trusted(doc: dict[str, Any] | None) -> bool:
    if not isinstance(doc, dict):
        return False
    raw = doc.get("state_revision")
    if raw is None:
        return True
    try:
        int(raw)
        return True
    except (TypeError, ValueError):
        return False


def _revert_session_after_failed_pa_persist(
    session_doc: dict[str, Any],
    session_snapshot: dict[str, Any],
    *,
    disk_doc: dict[str, Any] | None,
    disk_readable: bool,
) -> None:
    snap_rev = _safe_state_revision(session_snapshot)
    disk_trusted = disk_readable and _disk_revision_trusted(disk_doc)
    disk_rev = _safe_state_revision(disk_doc if isinstance(disk_doc, dict) else None)
    if disk_trusted and disk_rev > snap_rev and isinstance(disk_doc, dict):
        session_doc.clear()
        session_doc.update(copy.deepcopy(disk_doc))
        return
    if not disk_readable or not disk_trusted:
        block_worker_dependent_position_evidence(session_doc)
        return
    if disk_rev < snap_rev:
        block_worker_dependent_position_evidence(session_doc)
        return
    session_doc.clear()
    session_doc.update(copy.deepcopy(session_snapshot))


def persist_authoritative_position_authority(
    *,
    symbol: str,
    live_setup_id: str,
    session_doc: dict[str, Any] | None,
    bundle: dict[str, Any] | None,
    accounting: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    sym = symbol.upper()
    session_snapshot = copy.deepcopy(session_doc) if session_doc is not None else None
    trade_generation = None
    if session_doc is not None:
        trade_generation = session_doc.get("trade_generation")
    if trade_generation is None:
        trade_generation = resolve_trade_generation_for_live_setup(symbol=sym, live_setup_id=live_setup_id)
    bundle_gen = trade_generation
    if isinstance(bundle, dict) and bundle.get("trade_generation") is not None:
        bundle_gen = bundle.get("trade_generation")
    if session_doc is not None and isinstance(bundle, dict) and bundle.get("trade_generation") is not None:
        sess_gen = session_doc.get("trade_generation")
        if sess_gen is not None and str(sess_gen) != str(bundle.get("trade_generation")):
            raise RealSessionPersistError("position_authority_trade_generation_mismatch")
    scope = EvidenceScope(symbol=sym, live_setup_id=live_setup_id, trade_generation=bundle_gen)
    scope_key = scope.store_key()

    if session_doc is not None:
        applied = apply_authoritative_position_authority_to_session(
            session_doc, bundle, accounting=accounting
        )
    else:
        applied = bundle
    patch = session_patch_from_position_authority(bundle, accounting=accounting)
    if not patch:
        return applied
    expected_gen: int | str | None = None
    if isinstance(bundle, dict) and bundle.get("trade_generation") is not None:
        expected_gen = bundle.get("trade_generation")
    require_persist_real_session_port()
    try:
        reconciliation_runtime_ports().persist_real_session_patch(  # type: ignore[misc]
            sym,
            live_setup_id,
            patch,
            expected_trade_generation=expected_gen,
        )
    except Exception as exc:
        disk_doc: dict[str, Any] | None = None
        disk_readable = False
        load = reconciliation_runtime_ports().load_real_session
        if load is not None:
            try:
                loaded = load(sym, live_setup_id)
                disk_doc = loaded if isinstance(loaded, dict) else None
                disk_readable = isinstance(disk_doc, dict)
            except Exception:
                disk_doc = None
                disk_readable = False
        obs_seq = 0
        if isinstance(bundle, dict):
            try:
                obs_seq = int(bundle.get("observation_seq") or 0)
            except (TypeError, ValueError):
                obs_seq = 0
        confirmed_store_invalidate_observation(scope_key, obs_seq)
        if session_doc is not None and session_snapshot is not None:
            _revert_session_after_failed_pa_persist(
                session_doc,
                session_snapshot,
                disk_doc=disk_doc,
                disk_readable=disk_readable,
            )
        elif session_doc is not None:
            block_worker_dependent_position_evidence(session_doc)
        log_decision(
            ComponentId.RECONCILIATION,
            event_name="position_authority_session_persist_failed",
            message="PA session patch persist failed",
            decision="block",
            inputs={
                "symbol": sym,
                "live_setup_id": live_setup_id,
                "error": str(exc),
            },
        )
        raise RealSessionPersistError(str(exc)) from exc
    return applied