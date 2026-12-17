"""Execution accounting gate convergence in session (599d08ef parity)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Callable

AccountingDeficitsForSession = Callable[..., list[dict[str, Any]]]


def _pending_accounting_keys(session_doc: dict[str, Any]) -> list[str]:
    pending = session_doc.get("execution_accounting_pending") or {}
    if not isinstance(pending, dict):
        return []
    return [str(k) for k, v in pending.items() if v]


def _unaccounted_exchange_fills(session_doc: dict[str, Any]) -> list[str]:
    tg = session_doc.get("trade_generation")
    out: list[str] = []
    for key, row in (session_doc.get("exchange_lifecycle_confirmations") or {}).items():
        if not isinstance(row, dict):
            continue
        if not row.get("exchange_fill_confirmed"):
            continue
        if row.get("accounting_complete"):
            continue
        row_tg = row.get("trade_generation")
        if row_tg is not None and tg is not None and int(row_tg) != int(tg):
            continue
        out.append(str(key))
    return out


def session_owned_order_deficit_blockers(session_doc: dict[str, Any]) -> list[str]:
    """Owned-order deficits projected onto session (no worker_state required)."""
    blockers: list[str] = []
    arp = session_doc.get("accounting_recovery_pending")
    if isinstance(arp, dict):
        for row in arp.get("remaining_deficits") or []:
            if isinstance(row, dict) and row.get("needs_recovery"):
                blockers.append(f"owned_order_deficit:{row.get('order_id') or row.get('reason')}")
    return blockers


def canonical_accounting_economics_blocked(session_doc: dict[str, Any]) -> tuple[bool, str]:
    """Coordinator economics gate — session canonical accounting only (single authority)."""
    if session_doc.get("execution_accounting_recovery_recommended"):
        return True, "execution_accounting_recovery_recommended"
    pending = session_doc.get("execution_accounting_pending") or {}
    if isinstance(pending, dict) and any(pending.values()):
        keys = [k for k, v in pending.items() if v]
        return True, "execution_accounting_pending:" + ",".join(keys[:4])
    disc = session_doc.get("accounting_position_discrepancy") or {}
    if isinstance(disc, dict) and disc.get("conflicts"):
        return True, "accounting_position_discrepancy"
    for blocker in session_owned_order_deficit_blockers(session_doc):
        return True, blocker
    return False, ""


def accounting_gate_blockers(
    session_doc: dict[str, Any],
    *,
    worker_state: Any | None = None,
    symbol: str | None = None,
    accounting_deficits_for_session: AccountingDeficitsForSession | None = None,
) -> list[str]:
    blockers: list[str] = []
    if session_doc.get("accounting_position_discrepancy"):
        blockers.append("accounting_position_discrepancy")
    blockers.extend(f"execution_accounting_pending:{k}" for k in _pending_accounting_keys(session_doc))
    blockers.extend(f"exchange_fill_pending_accounting:{k}" for k in _unaccounted_exchange_fills(session_doc))
    if worker_state is not None and symbol:
        if accounting_deficits_for_session is None:
            blockers.append("owned_order_deficit:accounting_deficits_for_session_unavailable")
        else:
            try:
                for row in accounting_deficits_for_session(session_doc, worker_state, symbol=symbol):
                    if row.get("needs_recovery"):
                        blockers.append(f"owned_order_deficit:{row.get('order_id') or row.get('reason')}")
            except Exception as exc:
                blockers.append(f"owned_order_deficit:accounting_deficits_hook_error:{type(exc).__name__}")
    return blockers


def reconcile_execution_accounting_recovery_gate(
    session_doc: dict[str, Any],
    *,
    worker_state: Any | None = None,
    symbol: str | None = None,
    accounting_deficits_for_session: AccountingDeficitsForSession | None = None,
) -> dict[str, Any]:
    """Authoritative in-session clear when no genuine economics blockers remain."""
    blockers = accounting_gate_blockers(
        session_doc,
        worker_state=worker_state,
        symbol=symbol,
        accounting_deficits_for_session=accounting_deficits_for_session,
    )
    if blockers:
        return {"cleared": False, "blockers": blockers}
    had = bool(session_doc.pop("execution_accounting_recovery_recommended", None))
    return {"cleared": had, "blockers": []}


def transient_hint_accounting_mismatch(
    bundle: dict[str, Any],
    *,
    accounting: dict[str, Any] | None,
) -> bool:
    """Post-fill WS/REST lag: PA hint flat while accounting_observed matches ledger."""
    if str(bundle.get("freshness") or "") != "hint_only":
        return False
    acct_long = (accounting or {}).get("long_qty")
    acct_short = (accounting or {}).get("short_qty")
    if acct_long is None:
        acct_long = bundle.get("accounting_observed_long_qty")
    if acct_short is None:
        acct_short = bundle.get("accounting_observed_short_qty")
    conflicts = list(bundle.get("conflicts") or [])
    only_acct = all(c in ("accounting_long_mismatch", "accounting_short_mismatch") for c in conflicts) if conflicts else False
    if not only_acct:
        return False
    long_ok = True
    short_ok = True
    if "accounting_long_mismatch" in conflicts:
        obs = bundle.get("accounting_observed_long_qty")
        cur = bundle.get("current_long_qty")
        long_ok = (
            acct_long is not None
            and obs is not None
            and str(obs) == str(acct_long)
            and (cur is None or str(cur) in ("0", "0.0") or Decimal(str(cur)) == 0)
        )
    if "accounting_short_mismatch" in conflicts:
        obs = bundle.get("accounting_observed_short_qty")
        cur = bundle.get("current_short_qty")
        short_ok = (
            acct_short is not None
            and obs is not None
            and str(obs) == str(acct_short)
            and (cur is None or str(cur) in ("0", "0.0") or Decimal(str(cur)) == 0)
        )
    return long_ok and short_ok


def authoritative_flat_retired_accounting_conflicts(
    bundle: dict[str, Any],
    *,
    accounting: dict[str, Any] | None,
    exchange_long_qty: Decimal | int | float | None,
    exchange_short_qty: Decimal | int | float | None,
) -> bool:
    """REST-confirmed flat book; PA flat; worker ledger flat — stale accounting_* conflicts only."""
    if not bundle:
        return False
    try:
        ex_l = Decimal(str(exchange_long_qty if exchange_long_qty is not None else "0"))
        ex_s = Decimal(str(exchange_short_qty if exchange_short_qty is not None else "0"))
    except Exception:
        return False
    if ex_l > 0 or ex_s > 0:
        return False
    conflicts = list(bundle.get("conflicts") or [])
    if not conflicts:
        return False
    if not all(c in ("accounting_long_mismatch", "accounting_short_mismatch") for c in conflicts):
        return False
    long_state = str(bundle.get("long_state") or "")
    short_state = str(bundle.get("short_state") or "")
    cur_l = bundle.get("current_long_qty")
    cur_s = bundle.get("current_short_qty")
    long_flat = long_state == "CONFIRMED_FLAT" or (
        cur_l is not None and Decimal(str(cur_l)) <= 0
    )
    short_flat = short_state == "CONFIRMED_FLAT" or (
        cur_s is not None and Decimal(str(cur_s)) <= 0
    )
    if not (long_flat and short_flat):
        return False
    acct_l = (accounting or {}).get("long_qty")
    acct_s = (accounting or {}).get("short_qty")
    if acct_l is None or acct_s is None:
        return False
    try:
        return Decimal(str(acct_l)) <= 0 and Decimal(str(acct_s)) <= 0
    except Exception:
        return False


__all__ = [
    "accounting_gate_blockers",
    "canonical_accounting_economics_blocked",
    "reconcile_execution_accounting_recovery_gate",
    "session_owned_order_deficit_blockers",
    "authoritative_flat_retired_accounting_conflicts",
    "transient_hint_accounting_mismatch",
]