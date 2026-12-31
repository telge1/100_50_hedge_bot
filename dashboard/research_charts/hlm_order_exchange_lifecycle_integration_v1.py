"""Exchange-confirmed owned-order lifecycle (independent of execution ledger publication)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable
from collections.abc import Iterable
from typing import Any

from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_FILLED,
    HEDGE_FILLED,
    HEDGE_PARTIALLY_FILLED,
    REHEDGE_ACTIVE,
    REHEDGE_FILLED,
    TP_FILLED,
    TP_PARTIALLY_FILLED,
    TP_REJECTED,
    merge_lifecycle,
    persist_lifecycle,
)
from .hlm_order_authority_v1 import observation_lifecycle_evidence
from .hlm_ws_order_normalize_v1 import TERMINAL_ORDER_STATUSES
from .hlm_setup_actions_v1 import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_OPEN_50,
    MAIN_LONG_OPEN,
    MAIN_SHORT_OPEN,
    RE_HEDGE_50,
)

EXCHANGE_LIFECYCLE_SCHEMA = "hlm_exchange_lifecycle_confirmations_v1"

_OWNED_CHART_EXIT_ACTIONS = frozenset({HEDGE_CLOSE_25, RE_HEDGE_50})
_CANCELLED_ORDER_STATUSES = frozenset({"Cancelled", "Deactivated", "Rejected"})
_ACTIVE_ORDER_STATUSES = frozenset(
    {"Filled", "PartiallyFilled", "Triggered", "Untriggered", "Active", "New"}
)

_ACTION_CONFIRMATION_KEY: dict[str, str] = {
    MAIN_LONG_OPEN: "main_long_open",
    MAIN_SHORT_OPEN: "main_short_open",
    HEDGE_OPEN_50: "hedge_open_50",
    HEDGE_CLOSE_25: "hedge_close_25",
    HEDGE_CLOSE_REST: "hedge_close_rest",
    RE_HEDGE_50: "re_hedge_50",
}

_CONFIRMATION_KEY_ACTION: dict[str, str] = {v: k for k, v in _ACTION_CONFIRMATION_KEY.items()}


def _accounting_complete_for_key(session_doc: dict[str, Any], key: str) -> bool:
    if key == "hedge_close_25":
        return bool(session_doc.get("hedge_close_25_fill_confirmed"))
    elc = (session_doc.get("exchange_lifecycle_confirmations") or {}).get(key) or {}
    return bool(elc.get("accounting_complete"))


def mark_action_execution_accounting_complete(session_doc: dict[str, Any], confirmation_key: str) -> None:
    """Clear pending accounting marker after canonical ledger apply (does not set hedge_close_25_fill_confirmed)."""
    if not confirmation_key:
        return
    pending = dict(session_doc.get("execution_accounting_pending") or {})
    if confirmation_key in pending:
        pending.pop(confirmation_key, None)
        if pending:
            session_doc["execution_accounting_pending"] = pending
        else:
            session_doc.pop("execution_accounting_pending", None)
    elc_root = dict(session_doc.get("exchange_lifecycle_confirmations") or {})
    row = dict(elc_root.get(confirmation_key) or {})
    if row:
        row["accounting_complete"] = True
        elc_root[confirmation_key] = row
        session_doc["exchange_lifecycle_confirmations"] = elc_root
    if not session_doc.get("execution_accounting_pending"):
        from .hlm_execution_accounting_gate_convergence_v1 import reconcile_execution_accounting_recovery_gate

        reconcile_execution_accounting_recovery_gate(session_doc)


def mark_hedge_close_25_execution_accounting_complete(session_doc: dict[str, Any]) -> None:
    mark_action_execution_accounting_complete(session_doc, "hedge_close_25")


def mark_re_hedge_50_execution_accounting_complete(session_doc: dict[str, Any]) -> None:
    mark_action_execution_accounting_complete(session_doc, "re_hedge_50")


def record_execution_ws_fill_exchange_confirmation(
    session_doc: dict[str, Any],
    *,
    action: str,
    order_id: str | None = None,
    order_link_id: str | None = None,
    live_line_ref: str | None = None,
    cum_exec_qty: str | None = None,
    order_status: str | None = None,
) -> dict[str, Any]:
    """Execution (trade) WS fill → same exchange_lifecycle_confirmations store as order WS."""
    key = _ACTION_CONFIRMATION_KEY.get(str(action or ""))

    if action == HEDGE_CLOSE_25:
        key = _partial_tp_confirmation_key(
            session_doc,
            order_id=order_id,
        )

    if not key:
        return {"ok": False, "skipped": "no_lifecycle_mapping", "action": action}
    ownership = {"ownership": "owned", "action": action, "live_line_ref": live_line_ref}
    status = str(order_status or "Filled")
    terminal_filled = status == "Filled"
    observation: dict[str, Any] = {
        "order_id": order_id,
        "order_link_id": order_link_id,
        "order_status": status,
        "is_filled": terminal_filled,
        "source": "execution_ws",
    }
    if cum_exec_qty is not None:
        observation["cum_exec_qty"] = cum_exec_qty
    lc = {**observation_lifecycle_evidence(observation), "source": "execution_ws"}
    _record_exchange_confirmation(
        session_doc,
        confirmation_key=key,
        observation=observation,
        ownership=ownership,
        exchange_fill_confirmed=terminal_filled,
    )
    if not key.startswith("hedge_close_25:"):
        _apply_lifecycle_substates(
            session_doc=session_doc,
            action=action,
            lc=lc,
        )
    oid = str(order_id or lc.get("order_id") or "").strip()
    link = str(order_link_id or lc.get("order_link_id") or "").strip()
    omap = dict(session_doc.get("order_map") or {})
    hedge_action_row = {
        HEDGE_OPEN_50: "hedge_open_50",
        HEDGE_CLOSE_25: "hedge_close_25",
        HEDGE_CLOSE_REST: "hedge_close_rest",
        RE_HEDGE_50: "re_hedge_50",
    }.get(str(action or ""))
    for ref, mapped in list(omap.items()):
        if not isinstance(mapped, dict):
            continue
        if hedge_action_row and str(mapped.get("hedge_action") or "") != hedge_action_row:
            continue
        if oid and str(mapped.get("order_id") or "") != oid and (
            not link or str(mapped.get("order_link_id") or "") != link
        ):
            continue
        row = dict(mapped)
        row["exchange_status"] = status
        row["is_filled"] = terminal_filled
        if oid:
            row["order_id"] = oid
        if link:
            row["order_link_id"] = link
        omap[ref] = row
        break
    session_doc["order_map"] = omap
    return {"ok": True, "confirmation_key": key, "exchange_fill_confirmed": terminal_filled}


def _zero() -> Decimal:
    return Decimal("0")


def ledger_cum_exec_qty_for_order(
    fills: Iterable[Any],
    *,
    order_id: str,
    action: str,
) -> Decimal:
    oid = str(order_id or "").strip()
    if not oid:
        return _zero()
    total = _zero()
    for fill in fills or ():
        if str(getattr(fill, "action", "") or "") != str(action or ""):
            continue
        if str(getattr(fill, "order_id", "") or "") != oid:
            continue
        try:
            total += Decimal(str(getattr(fill, "qty", "") or "0"))
        except Exception:
            continue
    return total


def _partial_tp_confirmation_key(
    session_doc: dict[str, Any],
    *,
    order_id: str | None,
) -> str | None:
    """Keep the primary TP milestone while isolating secondary order evidence."""
    oid = str(order_id or "").strip()

    if not oid:
        return "hedge_close_25"

    for ref, row in (session_doc.get("order_map") or {}).items():
        if not isinstance(row, dict):
            continue

        if row.get("hedge_action") != "hedge_close_25":
            continue

        current_oid = str(row.get("order_id") or "")
        prior_oid = str(row.get("prior_order_id") or "")

        if oid not in (current_oid, prior_oid):
            continue

        if row.get("partial_tp_primary") is not False:
            continue

        if oid != current_oid:
            return None

        if not order_map_binding_matches_session(
            session_doc, ref, row
        ):
            return None

        return "hedge_close_25:" + oid

    return "hedge_close_25"


def partial_tp_target_qty(
    session_doc: dict[str, Any],
    *,
    order_id: str,
) -> Decimal | None:
    """Resolve target quantity by owned partial-TP order identity."""
    oid = str(order_id or "").strip()

    if not oid:
        return None

    omap = (
        session_doc.get("order_map")
        if isinstance(session_doc.get("order_map"), dict)
        else {}
    )

    lifecycle = dict(
        (session_doc or {}).get("hedge_lifecycle_p1hfg") or {}
    )

    for mapped in omap.values():
        if not isinstance(mapped, dict):
            continue

        if str(mapped.get("hedge_action") or "") != "hedge_close_25":
            continue

        mapped_oid = str(mapped.get("order_id") or "").strip()
        prior_oid = str(mapped.get("prior_order_id") or "").strip()

        if oid != mapped_oid and oid != prior_oid:
            continue

        for key in (
            "partial_tp_qty",
            "confirmed_partial_tp_qty",
            "tp_submitted_qty",
        ):
            raw = mapped.get(key)

            if raw not in (None, ""):
                try:
                    value = Decimal(str(raw))
                    if value.is_finite() and value > 0:
                        return value
                except Exception:
                    pass

    primary_oid = str(lifecycle.get("tp_order_id") or "").strip()

    if oid != primary_oid:
        return None

    raw = lifecycle.get("tp_submitted_qty")

    if raw not in (None, ""):
        try:
            value = Decimal(str(raw))
            if value.is_finite() and value > 0:
                return value
        except Exception:
            pass

    return None


def confirmed_partial_tp_fill_order_ids(
    session_doc: dict[str, Any],
    fills: Iterable[Any],
) -> list[str]:
    """Return individually proven full fills of currently owned partial TPs."""
    fill_rows = list(fills or ())
    omap = session_doc.get("order_map") or {}

    current_ids = {
        str(row.get("order_id") or "").strip()
        for ref, row in omap.items()
        if isinstance(row, dict)
        and row.get("hedge_action") == "hedge_close_25"
        and row.get("order_id")
        and order_map_binding_matches_session(
            session_doc, ref, row
        )
    }

    archived_ids = {
        str(row.get("order_id") or "").strip()
        for row in session_doc.get("partial_tp_fill_history") or []
        if isinstance(row, dict) and row.get("order_id")
    }

    proven = []

    for oid in sorted(current_ids - archived_ids):
        target = partial_tp_target_qty(
            session_doc, order_id=oid
        )

        if target is None or target <= 0:
            continue

        cum = ledger_cum_exec_qty_for_order(
            fill_rows,
            order_id=oid,
            action=HEDGE_CLOSE_25,
        )

        if cum >= target:
            proven.append(oid)

    return proven


def _live_line_ref_for_hedge_order(
    session_doc: dict[str, Any],
    *,
    order_id: str,
    hedge_action: str,
) -> str | None:
    oid = str(order_id or "").strip()
    omap = dict(session_doc.get("order_map") or {})
    for ref, mapped in omap.items():
        if not isinstance(mapped, dict):
            continue
        if str(mapped.get("hedge_action") or "") != hedge_action:
            continue
        if oid and str(mapped.get("order_id") or "") != oid:
            continue
        return str(ref)
    return None


def hedge_open_target_qty(session_doc: dict[str, Any], *, order_id: str) -> Decimal | None:
    oid = str(order_id or "").strip()
    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    lifecycle = dict((session_doc or {}).get("hedge_lifecycle_p1hfg") or {})
    for mapped in omap.values():
        if not isinstance(mapped, dict):
            continue
        if str(mapped.get("hedge_action") or "") != "hedge_open_50":
            continue
        if oid and str(mapped.get("order_id") or "") != oid:
            continue
        for key in ("hedge_qty", "submitted_qty", "qty", "confirmed_hedge_qty"):
            raw = mapped.get(key)
            if raw not in (None, ""):
                try:
                    return Decimal(str(raw))
                except Exception:
                    pass
    raw_lc = lifecycle.get("hedge_target_qty")
    if raw_lc not in (None, ""):
        try:
            return Decimal(str(raw_lc))
        except Exception:
            pass
    return None


def hedge_close_25_full_fill_proven(
    session_doc: dict[str, Any],
    fills: Iterable[Any],
) -> bool:
    """True only when each HEDGE_CLOSE_25 order with ledger fills reached a known target qty."""
    fill_rows = list(fills or ())
    order_ids = {
        str(getattr(f, "order_id", "") or "")
        for f in fill_rows
        if str(getattr(f, "action", "") or "") == HEDGE_CLOSE_25 and str(getattr(f, "order_id", "") or "")
    }
    if not order_ids:
        return False
    for oid in order_ids:
        target = partial_tp_target_qty(session_doc, order_id=oid)
        if target is None or target <= 0:
            return False
        cum = ledger_cum_exec_qty_for_order(fill_rows, order_id=oid, action=HEDGE_CLOSE_25)
        if cum < target:
            return False
    return True


def _mark_lifecycle_write_pending(session_doc: dict[str, Any], confirmation_key: str) -> None:
    if not confirmation_key:
        return
    pending = dict(session_doc.get("execution_accounting_pending") or {})
    pending[confirmation_key] = True
    session_doc["execution_accounting_pending"] = pending
    session_doc["execution_accounting_recovery_recommended"] = True


_LIFECYCLE_BOUND_ORDER_KEY: dict[str, str] = {
    HEDGE_CLOSE_25: "tp_order_id",
    RE_HEDGE_50: "rehedge_order_id",
    HEDGE_CLOSE_REST: "close_rest_order_id",
    HEDGE_OPEN_50: "hedge_order_id",
}


def order_binding_matches_session(
    session_doc: dict[str, Any], row: dict[str, Any], *,
    order_link_id: str = "", trade_generation: Any = None,
) -> bool | None:
    """True for proved current binding, False for a conflict, None for missing proof."""
    from .hlm_worker_ownership_v1 import parse_setup_link
    from .hlm_order_ownership_v1 import order_belongs_to_setup

    live = str(session_doc.get("live_setup_id") or "")
    tg = session_doc.get("trade_generation")
    setups = {live, live.removesuffix("-live")} - {""}
    declared_setup = str(row.get("live_setup_id") or row.get("setup_id") or "")
    link = order_link_id or str(row.get("order_link_id") or "")
    gen = row.get("trade_generation")
    if gen is None:
        gen = trade_generation if trade_generation is not None else row.get("generation")
    link_proves_setup = order_belongs_to_setup(link, live)
    if (
        (tg is not None and gen is not None and str(gen) != str(tg))
        or (declared_setup and declared_setup not in setups)
        or (parse_setup_link(link)[0] and not link_proves_setup)
    ):
        return False
    if tg is not None and gen is not None and (declared_setup in setups or link_proves_setup):
        return True
    return None


def order_map_binding_matches_session(
    session_doc: dict[str, Any], ref: str, row: dict[str, Any],
) -> bool | None:
    identity = (session_doc.get("logical_order_identities") or {}).get(ref) or {}
    link = str(row.get("order_link_id") or "")
    if link and link == str(identity.get("order_link_id") or ""):
        return order_binding_matches_session(
            session_doc, row, trade_generation=identity.get("trade_generation")
        )
    return order_binding_matches_session(session_doc, row)


def _authoritative_bound_order_id(
    session_doc: dict[str, Any], *, action: str, confirmation_key: str
) -> str | None:
    """Single authoritative bound order for an action, or None when ambiguous/absent."""
    lifecycle = dict((session_doc or {}).get("hedge_lifecycle_p1hfg") or {})
    bound_key = _LIFECYCLE_BOUND_ORDER_KEY.get(action)
    bound = str(lifecycle.get(bound_key) or "").strip()
    elc = dict(((session_doc or {}).get("exchange_lifecycle_confirmations") or {}).get(confirmation_key) or {})
    elc_oid = str(elc.get("order_id") or "").strip()
    elc_link = str(elc.get("order_link_id") or "").strip()
    lc_link = str(lifecycle.get((bound_key or "").replace("_order_id", "_order_link_id")) or "")
    tg = session_doc.get("trade_generation")
    if elc_oid and (
        (bound and bound != elc_oid)
        or (lc_link and elc_link and lc_link != elc_link)
        or (elc.get("trade_generation") is not None and str(elc["trade_generation"]) != str(tg))
    ):
        return None
    selected = bound or elc_oid
    lc_gen = lifecycle.get(
        "confirmed_hedge_entry_trade_generation" if action == HEDGE_OPEN_50
        else (bound_key or "").replace("_order_id", "_trade_generation")
    )
    if lc_gen is None:
        lc_gen = lifecycle.get("trade_generation", lifecycle.get("generation"))
    if bound:
        live = str(session_doc.get("live_setup_id") or "")
        lc_setup = lifecycle.get("live_setup_id") or lifecycle.get("setup_id")
        if (
            (lc_gen is not None and str(lc_gen) != str(tg))
            or (lc_setup and str(lc_setup) not in (live, live.removesuffix("-live")))
        ):
            return None
    candidates: set[str] = set()
    omap = (session_doc or {}).get("order_map") or {}
    from .hlm_worker_ownership_v1 import canonical_action_from_session_row

    for ref, mapped in omap.items():
        if not isinstance(mapped, dict):
            continue
        oid = str(mapped.get("order_id") or "").strip()
        link = str(mapped.get("order_link_id") or "")
        if selected and oid and oid != selected and (
            ref == elc.get("live_line_ref") or (link and link in (lc_link, elc_link))
        ):
            return None
        if not oid or (selected and oid != selected):
            continue
        if selected and link and any(evidence_link and evidence_link != link for evidence_link in (lc_link, elc_link)):
            return None
        mapped_action = canonical_action_from_session_row(
            live_line_ref=ref, row=mapped, session_doc=session_doc
        ) or mapped.get("action")
        if mapped_action != action:
            if selected and mapped_action:
                return None
            continue
        current = order_map_binding_matches_session(session_doc, ref, mapped)
        if current:
            candidates.add(oid)
        elif selected and current is False:
            return None
    if bound and order_binding_matches_session(
        session_doc, lifecycle, order_link_id=lc_link, trade_generation=lc_gen,
    ):
        candidates.add(bound)
    return next(iter(candidates)) if len(candidates) == 1 else None


def _ledger_recovery_pairs_for_pending(
    session_doc: dict[str, Any],
    fills: Iterable[Any],
) -> set[tuple[str, str]]:
    """Composite (execId, orderId) pairs for pending actions — bound order only."""
    pending = session_doc.get("execution_accounting_pending") or {}
    if not isinstance(pending, dict) or not any(pending.values()):
        return set()
    tg = session_doc.get("trade_generation")
    elc_root = session_doc.get("exchange_lifecycle_confirmations") or {}
    fill_rows = list(fills or ())
    out: set[tuple[str, str]] = set()
    for key, flag in pending.items():
        if not flag:
            continue
        secondary_key = str(key).startswith("hedge_close_25:")

        action = (
            HEDGE_CLOSE_25
            if secondary_key
            else _CONFIRMATION_KEY_ACTION.get(str(key))
        )

        if not action:
            continue
        elc_row = dict(elc_root.get(str(key)) or {}) if isinstance(elc_root, dict) else {}
        row_tg = elc_row.get("trade_generation")
        if row_tg is not None and tg is not None and str(row_tg) != str(tg):
            continue
        if secondary_key:
            bound_oid = str(key).split(":", 1)[1]

            if elc_row and str(elc_row.get("order_id") or "") != bound_oid:
                continue

            if _partial_tp_confirmation_key(
                session_doc,
                order_id=bound_oid,
            ) != str(key):
                continue

        else:
            bound_oid = _authoritative_bound_order_id(
                session_doc,
                action=action,
                confirmation_key=str(key),
            )

        if not bound_oid:
            continue
        _live = str(session_doc.get("live_setup_id") or "")
        _setup_ids = {_live, _live.replace("-live", "")} - {""}
        for fill in fill_rows:
            if str(getattr(fill, "action", "") or "") != action:
                continue
            if str(getattr(fill, "order_id", "") or "") != bound_oid:
                continue
            _fsetup = str(getattr(fill, "hedge_setup_id", "") or "")
            if _fsetup not in _setup_ids:
                continue
            fgen = getattr(fill, "trade_generation", None)
            if fgen is not None and str(fgen) != str(tg):
                continue
            eid = str(getattr(fill, "execution_id", "") or "")
            if eid:
                out.add((eid, bound_oid))
    return out


def _authoritative_order_evidence(
    session_doc: dict[str, Any], *, action: str, order_id: str
) -> tuple[str, Decimal | None]:
    """Authoritative (status, cum_exec_qty) for the bound order from prior observations."""
    oid = str(order_id or "").strip()
    key = _ACTION_CONFIRMATION_KEY.get(action) or ""
    if not oid or _authoritative_bound_order_id(session_doc, action=action, confirmation_key=key) != oid:
        return "", None
    elc = dict(((session_doc or {}).get("exchange_lifecycle_confirmations") or {}).get(key) or {})
    if (
        str(elc.get("order_id") or "") == oid
        and str(elc.get("trade_generation")) == str(session_doc.get("trade_generation"))
        and elc.get("source") != "execution_ws"
    ):
        raw_cum = elc.get("cum_exec_qty")
        try:
            cum = Decimal(str(raw_cum)) if raw_cum not in (None, "") else None
        except (ValueError, ArithmeticError):
            cum = None
        return str(elc.get("order_status") or ""), cum if cum is not None and cum.is_finite() else None
    return "", None


def apply_worker_applied_fill_exchange_lifecycle(
    session_doc: dict[str, Any],
    *,
    fills: Iterable[Any],
    applied_execution_ids: Iterable[str],
    applied_fill_orders: Iterable[tuple[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Mirror worker bridge after ledger apply: exchange lifecycle + accounting completion."""
    fill_rows = list(fills or ())
    applied_pairs = {
        (str(eid), str(oid))
        for eid, oid in (applied_fill_orders or ())
        if str(eid) and str(oid)
    }
    recovery_pairs = _ledger_recovery_pairs_for_pending(session_doc, fill_rows)
    if not applied_pairs and not recovery_pairs:
        return []
    effective_pairs = applied_pairs | recovery_pairs
    handled_order_actions: set[tuple[str, str]] = set()
    outcomes: list[dict[str, Any]] = []
    for fill in fill_rows:
        eid = str(getattr(fill, "execution_id", "") or "")
        oid = str(getattr(fill, "order_id", "") or "")
        if not oid or (eid, oid) not in effective_pairs:
            continue
        action = str(getattr(fill, "action", "") or "")
        if not action or not oid:
            continue
        dedupe_key = (action, oid)
        if dedupe_key in handled_order_actions:
            continue
        handled_order_actions.add(dedupe_key)
        link = str(getattr(fill, "order_link_id", "") or "") or None
        cum = ledger_cum_exec_qty_for_order(fill_rows, order_id=oid, action=action)
        cum_s = format(cum, "f")
        confirmation_key = _ACTION_CONFIRMATION_KEY.get(action) or ""
        try:
            if action == HEDGE_CLOSE_25:
                tp_key = _partial_tp_confirmation_key(
                    session_doc,
                    order_id=oid,
                )
                if not tp_key:
                    continue

                confirmation_key = tp_key

                secondary_tp = tp_key.startswith("hedge_close_25:")
                target = partial_tp_target_qty(session_doc, order_id=oid)
                order_status = "PartiallyFilled"
                if target is not None and target > 0 and cum >= target:
                    order_status = "Filled"
                ref = _live_line_ref_for_hedge_order(
                    session_doc, order_id=oid, hedge_action="hedge_close_25"
                )
                out = record_execution_ws_fill_exchange_confirmation(
                    session_doc,
                    action=HEDGE_CLOSE_25,
                    order_id=oid,
                    order_link_id=link,
                    live_line_ref=ref,
                    cum_exec_qty=cum_s,
                    order_status=order_status,
                )
                if order_status == "Filled" and not secondary_tp:
                    session_doc["hedge_close_25_fill_confirmed"] = True
                    if session_doc.get("trade_generation") is not None:
                        session_doc["hedge_close_25_fill_confirmed_generation"] = session_doc.get(
                            "trade_generation"
                        )
                if secondary_tp:
                    if order_status == "Filled":
                        mark_action_execution_accounting_complete(
                            session_doc,
                            tp_key,
                        )
                else:
                    mark_hedge_close_25_execution_accounting_complete(session_doc)

                outcomes.append({
                    **out,
                    "action": action,
                    "order_id": oid,
                    "order_status": order_status,
                })
            elif action == HEDGE_OPEN_50:
                target = hedge_open_target_qty(session_doc, order_id=oid)
                order_status = "PartiallyFilled"
                if target is not None and target > 0 and cum >= target:
                    order_status = "Filled"
                ref = _live_line_ref_for_hedge_order(
                    session_doc, order_id=oid, hedge_action="hedge_open_50"
                )
                out = record_execution_ws_fill_exchange_confirmation(
                    session_doc,
                    action=HEDGE_OPEN_50,
                    order_id=oid,
                    order_link_id=link,
                    live_line_ref=ref,
                    cum_exec_qty=cum_s,
                    order_status=order_status,
                )
                mark_action_execution_accounting_complete(session_doc, "hedge_open_50")
                outcomes.append({**out, "action": action, "order_id": oid, "order_status": order_status})
            elif action == RE_HEDGE_50:
                ref = _live_line_ref_for_hedge_order(session_doc, order_id=oid, hedge_action="re_hedge_50")
                auth_status, auth_cum = _authoritative_order_evidence(
                    session_doc, action=RE_HEDGE_50, order_id=oid
                )
                order_status = "PartiallyFilled"
                if auth_status == "Filled" and auth_cum is not None and auth_cum > 0 and cum >= auth_cum:
                    order_status = "Filled"
                out = record_execution_ws_fill_exchange_confirmation(
                    session_doc,
                    action=RE_HEDGE_50,
                    order_id=oid,
                    order_link_id=link,
                    live_line_ref=ref,
                    cum_exec_qty=cum_s,
                    order_status=order_status,
                )
                if order_status == "Filled":
                    mark_re_hedge_50_execution_accounting_complete(session_doc)
                else:
                    _mark_lifecycle_write_pending(session_doc, "re_hedge_50")
                outcomes.append({
                    **out, "action": action, "order_id": oid, "order_status": order_status,
                    "accounting_complete": order_status == "Filled",
                })
        except Exception as exc:
            _mark_lifecycle_write_pending(session_doc, confirmation_key)
            outcomes.append(
                {
                    "ok": False,
                    "action": action,
                    "order_id": oid,
                    "confirmation_key": confirmation_key,
                    "error": type(exc).__name__,
                    "message": str(exc),
                }
            )
    return outcomes


def _record_exchange_confirmation(
    session_doc: dict[str, Any],
    *,
    confirmation_key: str,
    observation: dict[str, Any],
    ownership: dict[str, Any],
    exchange_fill_confirmed: bool,
) -> None:
    lc = observation_lifecycle_evidence(observation)
    elc_root = dict(session_doc.get("exchange_lifecycle_confirmations") or {})
    prev = dict(elc_root.get(confirmation_key) or {})
    _new_oid0 = str(lc.get("order_id") or observation.get("order_id") or "").strip()
    _prev_oid0 = str(prev.get("order_id") or "").strip()
    _prev_tg0 = prev.get("trade_generation")
    _cur_tg0 = session_doc.get("trade_generation")
    _same_order_gen0 = (not _prev_oid0 or not _new_oid0 or _prev_oid0 == _new_oid0) and (
        _prev_tg0 is None or _cur_tg0 is None or str(_prev_tg0) == str(_cur_tg0)
    )
    accounting_done = _accounting_complete_for_key(session_doc, confirmation_key)
    if accounting_done:
        _new_oid = str(lc.get("order_id") or observation.get("order_id") or "").strip()
        _prev_oid = str(prev.get("order_id") or "").strip()
        if _prev_oid and _new_oid and _prev_oid != _new_oid:
            accounting_done = False
        _prev_tg = prev.get("trade_generation")
        _cur_tg = session_doc.get("trade_generation")
        if _prev_tg is not None and _cur_tg is not None and str(_prev_tg) != str(_cur_tg):
            accounting_done = False
        if confirmation_key == "hedge_close_25" and accounting_done:
            _flag_tg = session_doc.get("hedge_close_25_fill_confirmed_generation")
            if _flag_tg is not None and _cur_tg is not None and str(_flag_tg) != str(_cur_tg):
                accounting_done = False
    _effective_fill = exchange_fill_confirmed
    _stored_status = lc.get("order_status")
    _stored_cum = lc.get("cum_exec_qty")
    source = observation.get("source") or "order_ws"
    if (
        _same_order_gen0
        and str(prev.get("order_status") or "") == "Filled"
        and (confirmation_key == "re_hedge_50" or str(lc.get("order_status") or "") != "Filled")
        and source == "execution_ws"
    ):
        _stored_status = prev.get("order_status")
        _stored_cum = prev.get("cum_exec_qty")
        _effective_fill = bool(prev.get("exchange_fill_confirmed"))
        source = prev.get("source") or "order_ws"
    elc_root[confirmation_key] = {
        "schema": EXCHANGE_LIFECYCLE_SCHEMA,
        "confirmation_key": confirmation_key,
        "trade_generation": session_doc.get("trade_generation"),
        "action": ownership.get("action"),
        "live_line_ref": ownership.get("live_line_ref"),
        "order_id": lc.get("order_id") or observation.get("order_id"),
        "order_link_id": lc.get("order_link_id") or observation.get("order_link_id"),
        "order_status": _stored_status,
        "exchange_fill_confirmed": _effective_fill,
        "accounting_complete": accounting_done,
        "cum_exec_qty": _stored_cum,
        "leaves_qty": lc.get("leaves_qty"),
        "trigger_price": lc.get("trigger_price"),
        "updated_time_ms": lc.get("updated_time_ms") or observation.get("updated_time_ms"),
        "source": source,
    }
    session_doc["exchange_lifecycle_confirmations"] = elc_root
    if _effective_fill and not accounting_done:
        pending = dict(session_doc.get("execution_accounting_pending") or {})
        pending[confirmation_key] = True
        session_doc["execution_accounting_pending"] = pending
        session_doc["execution_accounting_recovery_recommended"] = True


def _apply_lifecycle_substates(
    session_doc: dict[str, Any],
    *,
    action: str | None,
    lc: dict[str, Any],
) -> bool:
    if not action:
        return False
    raw_lifecycle = dict((session_doc or {}).get("hedge_lifecycle_p1hfg") or {})
    lifecycle = merge_lifecycle(session_doc)
    changed = False
    status = str(lc.get("order_status") or "")
    filled = status == "Filled" or lc.get("is_filled") is True
    partial = status == "PartiallyFilled"

    if action == HEDGE_CLOSE_25:
        if filled:
            tp_oid = str(lc.get("order_id") or "")
            bound = str(raw_lifecycle.get("tp_order_id") or "")
            if bound and tp_oid and bound != tp_oid:
                pass
            else:
                if lifecycle.get("tp_state") != TP_FILLED:
                    lifecycle["tp_state"] = TP_FILLED
                    changed = True
                if not lifecycle.get("first_tp_done"):
                    lifecycle["first_tp_done"] = True
                    changed = True
                if tp_oid and lifecycle.get("tp_order_id") != tp_oid:
                    lifecycle["tp_order_id"] = tp_oid
                    changed = True
        elif partial and str(lifecycle.get("tp_state") or "") not in (TP_FILLED,):
            if lifecycle.get("tp_state") != TP_PARTIALLY_FILLED:
                lifecycle["tp_state"] = TP_PARTIALLY_FILLED
                changed = True
        elif status in _CANCELLED_ORDER_STATUSES:
            tp_oid = str(lc.get("order_id") or "")
            if tp_oid and str(raw_lifecycle.get("tp_order_id") or "") == tp_oid:
                if lifecycle.get("tp_state") != TP_REJECTED:
                    lifecycle["tp_state"] = TP_REJECTED
                    changed = True
    elif action == HEDGE_OPEN_50:
        if filled:
            if lifecycle.get("hedge_state") != HEDGE_FILLED:
                lifecycle["hedge_state"] = HEDGE_FILLED
                changed = True
        elif partial and str(lifecycle.get("hedge_state") or "") != HEDGE_FILLED:
            if lifecycle.get("hedge_state") != HEDGE_PARTIALLY_FILLED:
                lifecycle["hedge_state"] = HEDGE_PARTIALLY_FILLED
                changed = True
    elif action == RE_HEDGE_50:
        if filled and str(lc.get("source") or "") != "execution_ws":
            # Order-WS Filled alone records exchange evidence; the REHEDGE_FILLED
            # transition additionally requires booked-ledger coverage (execution_ws path).
            # Route through the existing pending/lifecycle path instead of transitioning here.
            filled = False
            _mark_lifecycle_write_pending(session_doc, "re_hedge_50")
        if filled:
            rh_oid = str(lc.get("order_id") or "")
            bound = str(raw_lifecycle.get("rehedge_order_id") or lifecycle.get("rehedge_order_id") or "")
            if bound and rh_oid and bound != rh_oid:
                pass
            elif lifecycle.get("rehedge_state") != REHEDGE_FILLED:
                lifecycle["rehedge_state"] = REHEDGE_FILLED
                changed = True
        elif partial and str(lifecycle.get("rehedge_state") or "") not in (REHEDGE_FILLED, REHEDGE_ACTIVE):
            if lifecycle.get("rehedge_state") != REHEDGE_ACTIVE:
                lifecycle["rehedge_state"] = REHEDGE_ACTIVE
                changed = True
        elif status in _CANCELLED_ORDER_STATUSES:
            rh_oid = str(lc.get("order_id") or "")
            if rh_oid and str(raw_lifecycle.get("rehedge_order_id") or lifecycle.get("rehedge_order_id") or "") == rh_oid:
                if lifecycle.get("rehedge_state") is not None:
                    lifecycle["rehedge_state"] = None
                    changed = True
                if lifecycle.get("rehedge_order_id"):
                    lifecycle.pop("rehedge_order_id", None)
                    changed = True
                if lifecycle.get("rehedge_order_link_id"):
                    lifecycle.pop("rehedge_order_link_id", None)
                    changed = True
    elif action == HEDGE_CLOSE_REST:
        if filled:
            if lifecycle.get("close_rest_state") != CLOSE_REST_FILLED:
                lifecycle["close_rest_state"] = CLOSE_REST_FILLED
                changed = True
            if not lifecycle.get("close_rest_done"):
                lifecycle["close_rest_done"] = True
                changed = True

    if changed:
        for key in ("tp_order_id", "tp_order_link_id"):
            if key in raw_lifecycle and key not in lifecycle:
                lifecycle[key] = raw_lifecycle[key]
        persist_lifecycle(session_doc, lifecycle)
    return changed


def _binding_ids_match_action(session_doc: dict[str, Any], *, action: str, lc: dict[str, Any]) -> bool:
    lifecycle = dict((session_doc or {}).get("hedge_lifecycle_p1hfg") or {})
    oid = str(lc.get("order_id") or "")
    if not oid:
        return False
    if action == HEDGE_CLOSE_25:
        bound = str(lifecycle.get("tp_order_id") or "")
        return not bound or bound == oid
    if action == RE_HEDGE_50:
        bound = str(lifecycle.get("rehedge_order_id") or "")
        return not bound or bound == oid
    return True


def _update_order_map_exchange_status(
    session_doc: dict[str, Any],
    *,
    ownership: dict[str, Any],
    lc: dict[str, Any],
    exchange_status: str,
) -> None:
    ref = str(ownership.get("live_line_ref") or "")
    oid = str(lc.get("order_id") or ownership.get("order_id") or "")
    omap = dict(session_doc.get("order_map") or {})
    if ref and isinstance(omap.get(ref), dict):
        row = dict(omap[ref])
        if oid and str(row.get("order_id") or "") not in ("", oid):
            return
        row["exchange_status"] = exchange_status
        omap[ref] = row
        session_doc["order_map"] = omap


def _maybe_retire_owned_exit_chart_binding(
    session_doc: dict[str, Any],
    *,
    ownership: dict[str, Any],
    lc: dict[str, Any],
    terminal: str,
    preview: dict[str, Any] | None = None,
    workspace: Any | None = None,
) -> dict[str, Any] | None:
    action = str(ownership.get("action") or "")
    if action not in _OWNED_CHART_EXIT_ACTIONS:
        return None
    from .hlm_live_real_chart_order_adapter_v1 import demote_terminal_owned_hedge_chart_binding

    return demote_terminal_owned_hedge_chart_binding(
        session_doc=session_doc,
        ownership=ownership,
        order_id=str(lc.get("order_id") or ownership.get("order_id") or ""),
        terminal=terminal,
        preview=preview,
        workspace=workspace,
    )


def sync_owned_binding_from_order_terminal_proof(
    session_doc: dict[str, Any],
    *,
    ownership: dict[str, Any],
    order_terminal: dict[str, Any],
    preview: dict[str, Any] | None = None,
    workspace: Any | None = None,
) -> dict[str, Any]:
    """Reuse WS lifecycle apply when readonly terminal proof already confirms exchange state."""
    if ownership.get("ownership") != "owned":
        return {"ok": False, "skipped": ownership.get("reason")}
    if not order_terminal.get("terminal_confirmed"):
        return {"ok": False, "skipped": "order_not_terminal_confirmed"}
    status = str(order_terminal.get("status") or order_terminal.get("normalized_status") or "")
    if not status:
        return {"ok": False, "skipped": "missing_terminal_status"}
    observation = {
        "order_id": order_terminal.get("order_id"),
        "order_link_id": order_terminal.get("order_link_id"),
        "order_status": status,
        "is_filled": status == "Filled",
        "source": "order_terminal_proof",
    }
    return apply_owned_order_exchange_lifecycle(
        session_doc,
        ownership=ownership,
        observation=observation,
        preview=preview,
        workspace=workspace,
    )


def apply_owned_order_exchange_lifecycle(
    session_doc: dict[str, Any],
    *,
    ownership: dict[str, Any],
    observation: dict[str, Any],
    duplicate_filled_message: bool = False,
    preview: dict[str, Any] | None = None,
    workspace: Any | None = None,
) -> dict[str, Any]:
    """
    Persist exchange order evidence on the session lifecycle without fabricating ledger fills.
    hedge_close_25_fill_confirmed remains ledger/accounting completion only.
    """
    if ownership.get("ownership") != "owned":
        return {"ok": False, "skipped": ownership.get("reason")}
    if duplicate_filled_message:
        return {"ok": True, "skipped": "duplicate_filled_message"}
    action = ownership.get("action")
    key = _ACTION_CONFIRMATION_KEY.get(str(action or ""))
    if not key:
        return {"ok": True, "skipped": "no_lifecycle_mapping", "action": action}
    lc = observation_lifecycle_evidence(observation)

    if action == HEDGE_CLOSE_25:
        key = _partial_tp_confirmation_key(
            session_doc,
            order_id=lc.get("order_id") or observation.get("order_id"),
        )

    if not key:
        return {
            "ok": True,
            "skipped": "partial_tp_binding_not_current",
        }

    secondary_tp = key.startswith("hedge_close_25:")
    status = str(lc.get("order_status") or "")
    if status in _ACTIVE_ORDER_STATUSES:
        exchange_fill = status == "Filled" or lc.get("is_filled") is True
        if exchange_fill or status == "PartiallyFilled":
            _record_exchange_confirmation(
                session_doc,
                confirmation_key=key,
                observation=observation,
                ownership=ownership,
                exchange_fill_confirmed=exchange_fill,
            )
        lifecycle_changed = False

        if not secondary_tp:
            lifecycle_changed = _apply_lifecycle_substates(
                session_doc,
                action=action,
                lc=lc,
            )
        chart_retire = None
        if not secondary_tp and exchange_fill and str(action or "") in _OWNED_CHART_EXIT_ACTIONS and _binding_ids_match_action(
            session_doc, action=str(action or ""), lc=lc
        ):
            chart_retire = _maybe_retire_owned_exit_chart_binding(
                session_doc,
                ownership=ownership,
                lc=lc,
                terminal="filled",
                preview=preview,
                workspace=workspace,
            )
            _update_order_map_exchange_status(session_doc, ownership=ownership, lc=lc, exchange_status="Filled")

        if secondary_tp:
            _update_order_map_exchange_status(
                session_doc,
                ownership=ownership,
                lc=lc,
                exchange_status=status,
            )

        return {
            "ok": True,
            "confirmation_key": key,
            "exchange_fill_confirmed": exchange_fill,
            "lifecycle_changed": lifecycle_changed,
            "order_status": status,
            "chart_retire": chart_retire,
        }

    if status in _CANCELLED_ORDER_STATUSES and status in TERMINAL_ORDER_STATUSES:
        _record_exchange_confirmation(
            session_doc,
            confirmation_key=key,
            observation=observation,
            ownership=ownership,
            exchange_fill_confirmed=False,
        )
        lifecycle_changed = False

        if not secondary_tp:
            lifecycle_changed = _apply_lifecycle_substates(
                session_doc,
                action=action,
                lc=lc,
            )
        chart_retire = None
        if not secondary_tp and str(action or "") in _OWNED_CHART_EXIT_ACTIONS and _binding_ids_match_action(
            session_doc, action=str(action or ""), lc=lc
        ):
            chart_retire = _maybe_retire_owned_exit_chart_binding(
                session_doc,
                ownership=ownership,
                lc=lc,
                terminal="cancelled",
                preview=preview,
                workspace=workspace,
            )
            _update_order_map_exchange_status(session_doc, ownership=ownership, lc=lc, exchange_status=status)

        if secondary_tp:
            _update_order_map_exchange_status(
                session_doc,
                ownership=ownership,
                lc=lc,
                exchange_status=status,
            )

        return {
            "ok": True,
            "confirmation_key": key,
            "exchange_fill_confirmed": False,
            "lifecycle_changed": lifecycle_changed,
            "order_status": status,
            "chart_retire": chart_retire,
        }

    if status in TERMINAL_ORDER_STATUSES:
        return {"ok": True, "skipped": "unhandled_terminal_status", "order_status": status}
    return {"ok": True, "skipped": "non_actionable_status", "order_status": status}