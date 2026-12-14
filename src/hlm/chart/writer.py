"""Central Chart Line Manager — sole preview/session line mutation path (harness)."""

from __future__ import annotations

from typing import Any

from hlm.observability import ComponentId, log_decision

from .close_rest_binding import close_rest_trigger_from_executed_hedge
from .commands import ChartLineWriteCommand, ChartLineWriteKind, ChartLineWriteOutcome
from .constants import CALCULATED_LINE_IDENTIFIERS, HEDGE_ACTION_HEDGE_CLOSE_REST
from .contracts import is_operator_editable_hedge_action
from .exchange_projection import project_trigger_to_exchange
from .identity import new_live_line_ref
from .models import ChartSessionScope
from .order_price_sync import apply_operator_prices_to_line, mark_pending_cancel
from .revision import check_preview_revision, collect_scope_alignment_blockers
from .revision_policy import external_revision_blocker

_OWNERSHIP_SIM = "HLM_LIVE_PREVIEW"
_LIFECYCLE_KEY = "hedge_lifecycle_p1hfg"


def _find_line(preview: dict[str, Any], live_line_ref: str) -> dict[str, Any] | None:
    ref = str(live_line_ref or "").strip()
    for row in preview.get("action_lines") or []:
        if str(row.get("live_line_ref") or "") == ref:
            return row
    return None


def _find_line_by_action(preview: dict[str, Any], hedge_action: str) -> dict[str, Any] | None:
    for row in preview.get("action_lines") or []:
        if str(row.get("hedge_action") or "") == hedge_action:
            return row
    return None


def _bump_preview_revision(preview: dict[str, Any]) -> int:
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = int(preview.get("exchange_writes") or 0)
    return int(preview["revision"])


def _primary_side_blocker(scope: ChartSessionScope, preview: dict[str, Any]) -> str | None:
    ps = str(preview.get("primary_side") or "").strip().lower()
    if ps and ps != str(scope.primary_side or "").strip().lower():
        return "preview_primary_side_mismatch"
    return None


def _apply_line_prices(
    row: dict[str, Any],
    *,
    trigger_raw: str,
    trigger_exchange: str,
) -> int:
    return apply_operator_prices_to_line(
        row, operator_raw=trigger_raw, exchange_requested=trigger_exchange
    )


class CentralChartLineManagerWriter:
    """Mutate injected preview/session documents — not production persistence paths."""

    def apply(
        self,
        command: ChartLineWriteCommand,
        *,
        preview: dict[str, Any],
        session_doc: dict[str, Any] | None = None,
    ) -> ChartLineWriteOutcome:
        if session_doc is None:
            session_doc = {}
        blockers = list(
            collect_scope_alignment_blockers(
                scope=command.scope,
                preview=preview,
                session_doc=session_doc,
            )
        )
        side_block = _primary_side_blocker(command.scope, preview)
        if side_block:
            blockers.append(side_block)
        if not command.internal_projection:
            ext_rev = external_revision_blocker(
                kind=command.kind,
                expected_preview_revision=command.expected_preview_revision,
                internal_projection=command.internal_projection,
            )
            if ext_rev:
                blockers.append(ext_rev)
            rev_ok, rev_reason = check_preview_revision(
                expected_revision=command.expected_preview_revision,
                preview=preview,
            )
            if not rev_ok and rev_reason:
                blockers.append(rev_reason)
        if blockers:
            outcome = ChartLineWriteOutcome(
                ok=False,
                blockers=tuple(blockers),
                preview_revision=int(preview.get("revision") or 0) or None,
                command_kind=command.kind,
            )
            self._log(command, outcome)
            return outcome

        try:
            outcome = self._dispatch(command, preview=preview, session_doc=session_doc)
        except ValueError as exc:
            outcome = ChartLineWriteOutcome(
                ok=False,
                blockers=(str(exc),),
                preview_revision=int(preview.get("revision") or 0) or None,
                command_kind=command.kind,
            )
        self._log(command, outcome)
        return outcome

    def _dispatch(
        self,
        command: ChartLineWriteCommand,
        *,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
    ) -> ChartLineWriteOutcome:
        kind = command.kind
        if kind == ChartLineWriteKind.CREATE_LINE:
            return self._create(command, preview=preview)
        if kind == ChartLineWriteKind.UPDATE_OPERATOR_PRICE:
            return self._update_operator(command, preview=preview)
        if kind == ChartLineWriteKind.UPDATE_CALCULATED_LINE:
            return self._update_calculated(command, preview=preview, session_doc=session_doc)
        if kind == ChartLineWriteKind.REMOVE_LINE:
            return self._remove(command, preview=preview, session_doc=session_doc)
        if kind == ChartLineWriteKind.BIND_CONFIRMED_ORDER:
            return self._bind_order(command, session_doc=session_doc)
        if kind == ChartLineWriteKind.UPDATE_LIFECYCLE_PROJECTION:
            return self._lifecycle_patch(command, session_doc=session_doc)
        return ChartLineWriteOutcome(ok=False, blockers=("unknown_chart_line_command",), command_kind=kind)

    def _create(self, command: ChartLineWriteCommand, *, preview: dict[str, Any]) -> ChartLineWriteOutcome:
        hedge_action = str(command.hedge_action or "").strip()
        if not hedge_action:
            return ChartLineWriteOutcome(ok=False, blockers=("hedge_action_required",), command_kind=command.kind)
        if hedge_action in CALCULATED_LINE_IDENTIFIERS:
            return ChartLineWriteOutcome(
                ok=False,
                blockers=("calculated_line_requires_update_calculated_command",),
                command_kind=command.kind,
            )
        if command.operator_trigger_raw is None or command.precision is None:
            return ChartLineWriteOutcome(ok=False, blockers=("operator_price_and_precision_required",), command_kind=command.kind)
        ref = command.live_line_ref or new_live_line_ref()
        if _find_line(preview, ref):
            return ChartLineWriteOutcome(
                ok=False,
                blockers=("live_line_ref_already_exists",),
                command_kind=command.kind,
                live_line_ref=ref,
            )
        raw = str(command.operator_trigger_raw).strip()
        ex = project_trigger_to_exchange(trigger_price_raw=raw, precision=command.precision)
        line = {
            "live_line_ref": ref,
            "hedge_action": hedge_action,
            "trigger_direction": str(command.trigger_direction or ""),
            "trigger_price_raw": raw,
            "trigger_price_exchange": ex,
            "hlm_repeat_pair": False,
            "ownership": command.ownership or _OWNERSHIP_SIM,
        }
        if command.sim_drawing_id:
            line["sim_drawing_id"] = command.sim_drawing_id
        preview.setdefault("action_lines", []).append(line)
        rev = _bump_preview_revision(preview)
        return ChartLineWriteOutcome(
            ok=True,
            preview_revision=rev,
            live_line_ref=ref,
            command_kind=command.kind,
            details={"line": dict(line)},
        )

    def _update_operator(
        self,
        command: ChartLineWriteCommand,
        *,
        preview: dict[str, Any],
    ) -> ChartLineWriteOutcome:
        ref = str(command.live_line_ref or "").strip()
        row = _find_line(preview, ref)
        if row is None:
            return ChartLineWriteOutcome(ok=False, blockers=("line_not_found",), command_kind=command.kind, live_line_ref=ref)
        hedge_action = str(row.get("hedge_action") or "")
        if not is_operator_editable_hedge_action(hedge_action):
            return ChartLineWriteOutcome(ok=False, blockers=("line_not_operator_editable",), command_kind=command.kind, live_line_ref=ref)
        if command.operator_trigger_raw is None or command.precision is None:
            return ChartLineWriteOutcome(ok=False, blockers=("operator_price_and_precision_required",), command_kind=command.kind)
        raw = str(command.operator_trigger_raw).strip()
        ex = project_trigger_to_exchange(trigger_price_raw=raw, precision=command.precision)
        edit_seq = _apply_line_prices(row, trigger_raw=raw, trigger_exchange=ex)
        rev = _bump_preview_revision(preview)
        return ChartLineWriteOutcome(
            ok=True,
            preview_revision=rev,
            live_line_ref=ref,
            command_kind=command.kind,
            details={"operator_edit_seq": edit_seq},
        )

    def _update_calculated(
        self,
        command: ChartLineWriteCommand,
        *,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
    ) -> ChartLineWriteOutcome:
        hedge_action = str(command.hedge_action or HEDGE_ACTION_HEDGE_CLOSE_REST).strip()
        if hedge_action == HEDGE_ACTION_HEDGE_CLOSE_REST:
            if command.precision is None or command.hedge_executed_price is None:
                return ChartLineWriteOutcome(ok=False, blockers=("close_rest_binding_inputs_required",), command_kind=command.kind)
            calc = close_rest_trigger_from_executed_hedge(
                hedge_executed_price=command.hedge_executed_price,
                signed_offset_pct=str(command.close_rest_signed_offset_pct or ""),
                precision=command.precision,
            )
            if not calc.get("ok"):
                return ChartLineWriteOutcome(
                    ok=False,
                    blockers=(str(calc.get("error") or "close_rest_calc_failed"),),
                    command_kind=command.kind,
                    details=calc,
                )
            raw = str(calc.get("trigger_price_raw") or calc["trigger_price_exchange"])
            ex = str(calc["trigger_price_exchange"])
            trig_dir = command.trigger_direction
        else:
            if command.calculated_trigger_raw is None or command.calculated_trigger_exchange is None:
                return ChartLineWriteOutcome(ok=False, blockers=("calculated_prices_required",), command_kind=command.kind)
            raw = str(command.calculated_trigger_raw)
            ex = str(command.calculated_trigger_exchange)
            trig_dir = command.trigger_direction

        ref = command.live_line_ref
        row = _find_line(preview, ref) if ref else _find_line_by_action(preview, hedge_action)
        if row is None:
            ref = ref or new_live_line_ref()
            row = {
                "live_line_ref": ref,
                "hedge_action": hedge_action,
                "trigger_direction": str(trig_dir or ""),
                "ownership": command.ownership or _OWNERSHIP_SIM,
                "hlm_repeat_pair": False,
                "price_authority": "calculator",
            }
            preview.setdefault("action_lines", []).append(row)
        row["exchange_requested_price"] = ex
        row["operator_requested_price"] = raw
        if hedge_action != HEDGE_ACTION_HEDGE_CLOSE_REST:
            _apply_line_prices(row, trigger_raw=raw, trigger_exchange=ex)
        else:
            row["trigger_price_raw"] = raw
            row["trigger_price_exchange"] = ex
        if hedge_action == HEDGE_ACTION_HEDGE_CLOSE_REST:
            lc = dict(session_doc.get(_LIFECYCLE_KEY) or {})
            lc["close_rest_submitted_trigger"] = ex
            lc.setdefault("close_rest_offset_pct_semantics", "signed_v2")
            if command.close_rest_signed_offset_pct:
                lc["close_rest_offset_pct"] = command.close_rest_signed_offset_pct
            session_doc[_LIFECYCLE_KEY] = lc
        rev = _bump_preview_revision(preview)
        return ChartLineWriteOutcome(
            ok=True,
            preview_revision=rev,
            live_line_ref=str(row.get("live_line_ref") or ref),
            command_kind=command.kind,
            details={"calculated_exchange": ex},
        )

    def _remove(
        self,
        command: ChartLineWriteCommand,
        *,
        preview: dict[str, Any],
        session_doc: dict[str, Any],
    ) -> ChartLineWriteOutcome:
        ref = str(command.live_line_ref or "").strip()
        row = _find_line(preview, ref)
        if row is None:
            return ChartLineWriteOutcome(ok=False, blockers=("line_not_found",), command_kind=command.kind, live_line_ref=ref)
        omap = dict(session_doc.get("order_map") or {})
        binding = dict(omap.get(ref) or {})
        order_id = str(binding.get("order_id") or "").strip()
        if order_id:
            mark_pending_cancel(binding, live_line_ref=ref)
            omap[ref] = binding
            session_doc["order_map"] = omap
            session_doc.setdefault("chart_line_pending_removals", {})[ref] = {
                "order_id": order_id,
                "hedge_action": str(row.get("hedge_action") or ""),
            }
            return ChartLineWriteOutcome(
                ok=True,
                live_line_ref=ref,
                command_kind=command.kind,
                requires_exchange_cancel=True,
                bound_order_id=order_id,
                details={"line_retained_until_cancel_terminal": True},
            )
        lines = [r for r in preview.get("action_lines") or [] if str(r.get("live_line_ref") or "") != ref]
        preview["action_lines"] = lines
        omap.pop(ref, None)
        session_doc["order_map"] = omap
        rev = _bump_preview_revision(preview)
        return ChartLineWriteOutcome(ok=True, preview_revision=rev, live_line_ref=ref, command_kind=command.kind)

    def _bind_order(self, command: ChartLineWriteCommand, *, session_doc: dict[str, Any]) -> ChartLineWriteOutcome:
        ref = str(command.live_line_ref or "").strip()
        oid = str(command.order_id or "").strip()
        if not ref or not oid:
            return ChartLineWriteOutcome(ok=False, blockers=("bind_ref_and_order_id_required",), command_kind=command.kind)
        omap = dict(session_doc.get("order_map") or {})
        omap[ref] = {
            "order_id": oid,
            "live_line_ref": ref,
            "hedge_action": command.hedge_action,
            "generation": command.generation,
        }
        if command.order_link_id:
            omap[ref]["order_link_id"] = command.order_link_id
        if command.metadata.get("confirmed_exchange_price"):
            omap[ref]["confirmed_exchange_price"] = command.metadata["confirmed_exchange_price"]
        pending_seq = command.metadata.get("pending_operator_edit_seq")
        if pending_seq is not None:
            omap[ref]["pending_operator_edit_seq"] = pending_seq
        session_doc["order_map"] = omap
        if command.hedge_action == HEDGE_ACTION_HEDGE_CLOSE_REST:
            lc = dict(session_doc.get(_LIFECYCLE_KEY) or {})
            lc["close_rest_order_id"] = oid
            if command.order_link_id:
                lc["close_rest_order_link_id"] = command.order_link_id
            session_doc[_LIFECYCLE_KEY] = lc
        return ChartLineWriteOutcome(ok=True, live_line_ref=ref, command_kind=command.kind, details={"order_id": oid})

    def _lifecycle_patch(self, command: ChartLineWriteCommand, *, session_doc: dict[str, Any]) -> ChartLineWriteOutcome:
        if not command.lifecycle_patch:
            return ChartLineWriteOutcome(ok=False, blockers=("lifecycle_patch_empty",), command_kind=command.kind)
        lc = dict(session_doc.get(_LIFECYCLE_KEY) or {})
        lc.update(dict(command.lifecycle_patch))
        session_doc[_LIFECYCLE_KEY] = lc
        return ChartLineWriteOutcome(ok=True, command_kind=command.kind)

    def _log(self, command: ChartLineWriteCommand, outcome: ChartLineWriteOutcome) -> None:
        log_decision(
            ComponentId.CHART,
            event_name="chart_line_write",
            message=f"Chart line write {command.kind.value}",
            decision="ok" if outcome.ok else "blocked",
            inputs={
                "symbol": command.scope.normalized_symbol(),
                "live_setup_id": command.scope.live_setup_id,
                "trade_generation": str(command.scope.trade_generation),
                "kind": command.kind.value,
                "live_line_ref": command.live_line_ref or outcome.live_line_ref or "",
            },
            result={"blockers": list(outcome.blockers), "revision": outcome.preview_revision},
        )