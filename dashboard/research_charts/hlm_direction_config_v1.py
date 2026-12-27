"""Immutable primary-direction profiles for HLM (S2 metadata foundation only)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .hlm_hedge_schema_v1 import DIRECTION_DOWN, DIRECTION_UP, HlmHedgeValidationError

SHORT_PRIMARY_NOT_IMPLEMENTED = "SHORT_PRIMARY_NOT_IMPLEMENTED"
SHORT_PRIMARY_UNSUPPORTED_PHASE = "SHORT_PRIMARY_UNSUPPORTED_PHASE"
PRIMARY_DIRECTION_CONFLICT = "PRIMARY_DIRECTION_CONFLICT"
PRIMARY_DIRECTION_INVALID = "PRIMARY_DIRECTION_INVALID"
PRIMARY_DIRECTION_IMMUTABLE = "PRIMARY_DIRECTION_IMMUTABLE"

DEFAULT_PRIMARY_SIDE = "long"
_VALID_SIDES = frozenset({"long", "short"})


@dataclass(frozen=True)
class DirectionProfile:
    name: str
    primary_position_side: str
    hedge_position_side: str
    primary_position_idx: int
    hedge_position_idx: int
    primary_open_side: str
    hedge_open_side: str


LONG_PRIMARY_DIRECTION = DirectionProfile(
    name="long_primary",
    primary_position_side="long",
    hedge_position_side="short",
    primary_position_idx=1,
    hedge_position_idx=2,
    primary_open_side="Buy",
    hedge_open_side="Sell",
)

SHORT_PRIMARY_DIRECTION = DirectionProfile(
    name="short_primary",
    primary_position_side="short",
    hedge_position_side="long",
    primary_position_idx=2,
    hedge_position_idx=1,
    primary_open_side="Sell",
    hedge_open_side="Buy",
)


def direction_profile_for_side(primary_side: str) -> DirectionProfile:
    side = normalize_primary_side(primary_side)
    if side == "long":
        return LONG_PRIMARY_DIRECTION
    if side == "short":
        return SHORT_PRIMARY_DIRECTION
    raise ValueError(f"unsupported primary_side: {primary_side!r}")


def normalize_primary_side(raw: Any) -> str:
    if raw is None or str(raw).strip() == "":
        return DEFAULT_PRIMARY_SIDE
    side = str(raw).strip().lower()
    if side in _VALID_SIDES:
        return side
    raise HlmHedgeValidationError(f"{PRIMARY_DIRECTION_INVALID}:{side!r}")


def bias_label_for_primary_side(primary_side: str) -> str:
    side = normalize_primary_side(primary_side)
    return "LONG" if side == "long" else "SHORT"


def _raw_side_candidates(body: dict[str, Any] | None, preview: dict[str, Any] | None) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if body:
        for key in ("primary_side", "primary_direction", "trade_direction"):
            if key in body and body.get(key) is not None and str(body.get(key)).strip() != "":
                out.append((key, str(body.get(key)).strip().lower()))
        strat = body.get("strategy") if isinstance(body.get("strategy"), dict) else {}
        if strat and strat.get("primary_side"):
            out.append(("strategy.primary_side", str(strat.get("primary_side")).strip().lower()))
    if preview:
        if preview.get("primary_side"):
            out.append(("preview.primary_side", str(preview.get("primary_side")).strip().lower()))
        strat = preview.get("strategy") or {}
        if strat.get("primary_side"):
            out.append(("strategy.primary_side", str(strat.get("primary_side")).strip().lower()))
        if preview.get("bias"):
            bias = str(preview.get("bias")).strip().upper()
            if bias in ("LONG", "SHORT"):
                out.append(("preview.bias", bias.lower()))
    return out


def parse_requested_primary_side(
    body: dict[str, Any] | None,
    *,
    existing: dict[str, Any] | None = None,
    allow_pre_start_change: bool = False,
) -> tuple[str, list[str]]:
    """Resolve effective primary side; collect validation error codes (never silent fallback to LONG)."""
    errors: list[str] = []
    if allow_pre_start_change and _raw_side_candidates(body, None):
        if existing:
            existing_errors = preview_direction_consistent(existing)
            if existing_errors:
                return DEFAULT_PRIMARY_SIDE, existing_errors
        candidates = _raw_side_candidates(body, None)
    else:
        candidates = _raw_side_candidates(body, existing)
    explicit: list[str] = []
    for _src, val in candidates:
        if val in _VALID_SIDES:
            explicit.append(val)
        else:
            errors.append(f"{PRIMARY_DIRECTION_INVALID}:{val!r}")
            return DEFAULT_PRIMARY_SIDE, errors
    if not explicit:
        if existing and (existing.get("primary_side") or (existing.get("strategy") or {}).get("primary_side")):
            try:
                return primary_side_from_preview(existing), errors
            except HlmHedgeValidationError as exc:
                errors.append(str(exc))
                return DEFAULT_PRIMARY_SIDE, errors
        return DEFAULT_PRIMARY_SIDE, errors
    unique = list(dict.fromkeys(explicit))
    if len(unique) > 1:
        errors.append(PRIMARY_DIRECTION_CONFLICT)
        return unique[0], errors
    return unique[0], errors


def primary_side_from_preview(preview: dict[str, Any] | None) -> str:
    if not preview:
        return DEFAULT_PRIMARY_SIDE
    raw = preview.get("primary_side")
    if raw is None or str(raw).strip() == "":
        raw = (preview.get("strategy") or {}).get("primary_side")
    if raw is None or str(raw).strip() == "":
        bias = str(preview.get("bias") or "").strip().upper()
        if bias == "LONG":
            return "long"
        if bias == "SHORT":
            return "short"
        return DEFAULT_PRIMARY_SIDE
    return normalize_primary_side(raw)


def preview_direction_consistent(preview: dict[str, Any]) -> list[str]:
    """Detect conflicting direction metadata already on a preview document."""
    errors: list[str] = []
    sides: list[str] = []
    if preview.get("primary_side"):
        try:
            sides.append(normalize_primary_side(preview.get("primary_side")))
        except HlmHedgeValidationError:
            errors.append(PRIMARY_DIRECTION_INVALID)
    strat = preview.get("strategy") or {}
    if strat.get("primary_side"):
        try:
            sides.append(normalize_primary_side(strat.get("primary_side")))
        except HlmHedgeValidationError:
            errors.append(PRIMARY_DIRECTION_INVALID)
    bias = str(preview.get("bias") or "").strip().upper()
    if bias == "LONG":
        sides.append("long")
    elif bias == "SHORT":
        sides.append("short")
    unique = list(dict.fromkeys(sides))
    if len(unique) > 1:
        errors.append(PRIMARY_DIRECTION_CONFLICT)
    return errors


def apply_direction_metadata_to_preview(preview: dict[str, Any], primary_side: str) -> None:
    side = normalize_primary_side(primary_side)
    profile = direction_profile_for_side(side)
    preview["primary_side"] = side
    preview["bias"] = bias_label_for_primary_side(side)
    strat = dict(preview.get("strategy") or {})
    strat["primary_side"] = side
    preview["strategy"] = strat
    canon = canonical_direction_profile(side)
    preview["direction_profile"] = {
        "name": profile.name,
        "primary_position_idx": profile.primary_position_idx,
        "hedge_position_idx": profile.hedge_position_idx,
        "primary_open_side": profile.primary_open_side,
        "hedge_open_side": profile.hedge_open_side,
        "initial_tp_hedge_action": canon.initial_tp_hedge_action,
        "initial_tp_strategy_price_key": canon.initial_tp_strategy_price_key,
        "initial_tp_exit_leg_key": canon.initial_tp_exit_leg_key,
        "initial_tp_position_idx": canon.primary_position_idx,
    }


def enrich_session_direction_metadata(session_doc: dict[str, Any]) -> None:
    """In-memory normalization for legacy persisted REAL sessions (no migration writes)."""
    side = primary_side_from_preview(session_doc)
    session_doc.setdefault("primary_side", side)
    strat = session_doc.get("strategy")
    if isinstance(strat, dict):
        strat.setdefault("primary_side", side)
    elif strat is None and session_doc.get("planned_long_qty") is not None:
        session_doc["strategy"] = {"planned_long_qty": session_doc.get("planned_long_qty"), "primary_side": side}
    bias = str(session_doc.get("bias") or "").strip().upper()
    if not bias:
        session_doc["bias"] = bias_label_for_primary_side(side)


def planned_primary_qty_from_strategy(strategy: dict[str, Any] | None) -> str | None:
    """Read-only accessor; LONG path continues to use planned_long_qty unchanged."""
    if not strategy:
        return None
    raw = strategy.get("planned_long_qty")
    if raw is None:
        return None
    return str(raw)


def direction_change_forbidden(
    preview: dict[str, Any],
    body: dict[str, Any],
    *,
    session_doc: dict[str, Any] | None = None,
) -> str | None:
    """Return blocker code if a prepare body attempts to change locked primary direction."""
    explicit_keys = ("primary_side", "primary_direction", "trade_direction")
    if not any(k in body and body.get(k) not in (None, "") for k in explicit_keys):
        strat = body.get("strategy") if isinstance(body.get("strategy"), dict) else {}
        if not (isinstance(strat, dict) and strat.get("primary_side")):
            return None
    current = primary_side_from_preview(preview)
    requested, errors = parse_requested_primary_side(body, existing=None)
    if errors:
        return errors[0]
    if requested == current:
        return None
    sess = session_doc or {}
    from .hlm_live_pending_entry_v1 import PENDING_ENTRY_STATUSES
    from .hlm_live_real_session_v1 import real_session_active

    sym = str(preview.get("symbol") or "").upper()
    sid = str(preview.get("live_setup_id") or "")
    if sym and sid and real_session_active(sym, sid):
        return PRIMARY_DIRECTION_IMMUTABLE
    if not sess.get("entry_cancelled") and (
        sess.get("entry_submit_status") in PENDING_ENTRY_STATUSES
        or sess.get("entry_submit_status") == "SUBMITTED"
    ):
        return PRIMARY_DIRECTION_IMMUTABLE
    lc = dict(sess.get("hedge_lifecycle_p1hfg") or {})
    st = str(lc.get("status") or sess.get("hedge_lifecycle_status") or "")
    if st and st not in ("", "idle", "IDLE"):
        return PRIMARY_DIRECTION_IMMUTABLE
    if int(preview.get("revision") or 0) >= 1 and preview.get("primary_side"):
        if (
            preview.get("status") != "PREVIEW"
            or preview.get("live_armed")
            or preview.get("execution_locked") is not True
        ):
            return PRIMARY_DIRECTION_IMMUTABLE
    return None


def short_primary_start_blockers(preview: dict[str, Any] | None) -> list[str]:
    return []


def is_short_primary_doc(doc: dict[str, Any] | None) -> bool:
    if not doc:
        return False
    return primary_side_from_preview(doc) == "short"


# REAL/deferred SHORT phases only. S4 mock hedge trigger/qty amends are not in this
# set; they still require evaluate_trade_coordinator when enforcement is on.
_SHORT_PRIMARY_BLOCKED_COORDINATOR_ACTIONS = frozenset(
    {
        "ENTRY_LIMIT_AMEND",
    }
)


def short_primary_unsupported_coordinator_action(action: str) -> bool:
    return str(action or "") in _SHORT_PRIMARY_BLOCKED_COORDINATOR_ACTIONS


def short_primary_allowed_coordinator_action(action: str) -> bool:
    """SHORT mock scope through S4 hedge lifecycle (S5/S6 still blocked separately)."""
    return str(action or "") in frozenset(
        {
            "MAIN_SHORT_OPEN",
            "HEDGE_OPEN_50",
            "HEDGE_CLOSE_25",
            "RE_HEDGE_50",
            "HEDGE_CLOSE_REST",
            "CLOSE_REST_CANCEL",
            "REHEDGE_QTY_AMEND",
            "CLOSE_REST_QTY_AMEND",
            "ORDER_TRIGGER_AMEND",
            "WAIT",
        }
    )


def explicit_session_primary_side(session_doc: dict[str, Any] | None) -> str | None:
    """Session primary_side only when persisted on the REAL session doc (not legacy inference)."""
    if not session_doc:
        return None
    raw = session_doc.get("primary_side")
    if raw is None or str(raw).strip() == "":
        return None
    return normalize_primary_side(raw)


def established_session_primary_side(session_doc: dict[str, Any] | None) -> str:
    """Lifecycle authority: explicit session field, else S2 legacy LONG default."""
    explicit = explicit_session_primary_side(session_doc)
    if explicit is not None:
        return explicit
    return DEFAULT_PRIMARY_SIDE


def explicit_preview_primary_side(preview_doc: dict[str, Any] | None) -> str | None:
    """Preview direction only when primary_side is explicit on preview/strategy (not bias-only)."""
    if not preview_doc:
        return None
    raw = preview_doc.get("primary_side")
    if raw is not None and str(raw).strip() != "":
        return normalize_primary_side(raw)
    strat = preview_doc.get("strategy")
    if isinstance(strat, dict) and strat.get("primary_side"):
        return normalize_primary_side(strat.get("primary_side"))
    return None


def worker_primary_direction_fill_gate(
    *,
    action: str,
    session_doc: dict[str, Any] | None,
    preview_doc: dict[str, Any] | None,
) -> dict[str, Any]:
    """
    Fail-closed gate before ledger apply / session direction writes.
    MAIN_SHORT_OPEN requires explicit session primary_side=short (authoritative init).
    """
    from .hlm_setup_actions_v1 import MAIN_LONG_OPEN, MAIN_SHORT_OPEN

    act = str(action or "")
    sess_explicit = explicit_session_primary_side(session_doc)
    established = established_session_primary_side(session_doc)
    preview_explicit = explicit_preview_primary_side(preview_doc)

    if (
        sess_explicit is not None
        and preview_explicit is not None
        and sess_explicit != preview_explicit
    ):
        return {
            "allowed": False,
            "status": "direction_conflict",
            "reason": PRIMARY_DIRECTION_CONFLICT,
            "detail": "session_preview_primary_mismatch",
            "session_primary": sess_explicit,
            "preview_primary": preview_explicit,
        }

    if act == MAIN_SHORT_OPEN:
        if sess_explicit != "short":
            return {
                "allowed": False,
                "status": "direction_conflict",
                "reason": PRIMARY_DIRECTION_CONFLICT,
                "detail": "main_short_open_requires_authoritative_short_session",
                "session_primary": sess_explicit,
                "established_primary": established,
            }
        return {"allowed": True, "status": "ok", "session_primary": "short"}

    if act == MAIN_LONG_OPEN:
        if established != "long":
            return {
                "allowed": False,
                "status": "direction_conflict",
                "reason": PRIMARY_DIRECTION_CONFLICT,
                "detail": "main_long_open_incompatible_session_primary",
                "established_primary": established,
            }
        return {"allowed": True, "status": "ok", "session_primary": "long"}

    return {"allowed": True, "status": "ok", "session_primary": established}


def session_allows_short_primary_accounting_sync(session_doc: dict[str, Any] | None) -> bool:
    """Numeric session accounting sync for SHORT-primary paths (no preview inference)."""
    return explicit_session_primary_side(session_doc) == "short"


# --- Trigger semantics (preparation contracts only; not wired to execution in S2) ---


def planned_initial_hedge_open_trigger_direction(profile: DirectionProfile) -> str:
    """LONG-primary opens hedge on falling price; SHORT-primary mirrors (rising trigger)."""
    if profile.primary_position_side == "long":
        return DIRECTION_DOWN
    return DIRECTION_UP


def planned_rehedge_trigger_direction(profile: DirectionProfile) -> str:
    if profile.primary_position_side == "long":
        return DIRECTION_DOWN
    return DIRECTION_UP


def planned_partial_hedge_tp_trigger_direction(profile: DirectionProfile) -> str:
    if profile.primary_position_side == "long":
        return DIRECTION_DOWN
    return DIRECTION_UP


def planned_close_rest_trigger_direction(profile: DirectionProfile, *, explicit: str | None = None) -> str:
    if explicit in (DIRECTION_UP, DIRECTION_DOWN):
        return explicit
    if profile.primary_position_side == "long":
        return DIRECTION_UP
    return DIRECTION_DOWN


def canonical_direction_profile(primary_side: str):
    """Dashboard entry to src/hlm DirectionProfile (initial TP mapping authoritative)."""
    from hlm.core.direction.profile import profile_for_side

    return profile_for_side(normalize_primary_side(primary_side))


def initial_tp_mapping_for_primary_side(primary_side: str) -> dict[str, str | int]:
    prof = canonical_direction_profile(primary_side)
    return {
        "hedge_action": prof.initial_tp_hedge_action,
        "strategy_price_key": prof.initial_tp_strategy_price_key,
        "exit_leg_key": prof.initial_tp_exit_leg_key,
        "position_idx": prof.primary_position_idx,
    }


def initial_tp_mapping_for_preview(preview: dict[str, Any] | None) -> dict[str, str | int]:
    return initial_tp_mapping_for_primary_side(primary_side_from_preview(preview))


def dynamic_be_exit_mapping_for_primary_side(primary_side: str) -> dict[str, str]:
    prof = canonical_direction_profile(primary_side)
    return {
        "primary_tp_exit_leg": prof.dynamic_primary_tp_exit_leg_key,
        "hedge_sl_exit_leg": prof.dynamic_hedge_sl_exit_leg_key,
        "primary_tp_price_key": prof.dynamic_exit_price_key_for_leg(prof.dynamic_primary_tp_exit_leg_key),
        "hedge_sl_price_key": prof.dynamic_exit_price_key_for_leg(prof.dynamic_hedge_sl_exit_leg_key),
    }


def dynamic_be_exit_mapping_for_preview(preview: dict[str, Any] | None) -> dict[str, str]:
    return dynamic_be_exit_mapping_for_primary_side(primary_side_from_preview(preview))