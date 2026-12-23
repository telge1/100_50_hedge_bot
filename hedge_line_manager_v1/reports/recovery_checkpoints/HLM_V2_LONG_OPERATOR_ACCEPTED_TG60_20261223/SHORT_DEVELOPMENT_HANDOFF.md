# SHORT development handoff — technical findings from LONG TG55–TG60

**Audience:** subsequent SHORT PRIMARY / SHORT integration work (separate authorization).  
**LONG runtime authority at handoff:** `4b670573` + eight-file manifest (TG60 JS atop TG59..TG55 backend).

## Do not regress (LONG production)

1. **Worker-owned session keys** include `dynamic_exits_armed` (TG58) — required for BE phase persistence to overlays.
2. **Session persist** must retain fields required for exit/BE overlays (TG57 scope); do not shrink owned-key sets without RCA.
3. **Re-Hedge prepare** must pass **trade generation** into `hedge_line_order_link_id` (TG59) — cross-generation duplicates → Bybit 110072.
4. **Chart client** must keep unified poll/SSE `state_revision` / TG gate (TG60) — prevents cross-producer stale overlay prices.
5. **Pool runtime** frozen baseline — isolate pool changes from HLM deploy paths unless explicitly tasked.

## Architecture lessons (LONG)

| Area | Finding |
|------|---------|
| Execution vs chart | Backend session `state_revision` bumps on persist; frontend must treat poll and SSE as competing producers without a shared revision watermark → alternation risk (TG59 B, TG60 fix). |
| Deploy discipline | In-place edits on production tree bypass hooks/recovery tags — use isolated worktrees + DISARM byte-deploy only. |
| Terminal lifecycle | `REHEDGE_REJECTED` blocks automatic retry by design — SHORT/long symmetry should preserve explicit recovery semantics. |
| Identity | Order link IDs are generation-scoped for hedge lines (TG59 pattern applies to analogous SHORT re-hedge paths when authorized). |

## Suggested SHORT worktree pattern

- Branch `dev/hlm-v2-tg*-…` from agreed baseline; never commit SHORT changes on LONG acceptance branch without scope file.
- Verify with `hlm_canonical_development_preflight_v1.py` on canonical rules unless operator override documented per assignment.
- Keep SHORT PRIMARY production flags **disarmed** until separate production approval.

## References (repo paths)

- TG59 RCA: `hedge_line_manager_v1/reports/log_audit_TG59_20261223/00_TG59_REHEDGE_AND_REFRESH_RCA.md`
- TG60 plan: `hedge_line_manager_v1/reports/log_audit_TG60_20261223/00_TG60_MINIMAL_CHART_STABILIZATION_PLAN.md`
- TG58 BE RCA: `hedge_line_manager_v1/reports/log_audit_TG58_20261223/00_TG58_BE_OVERLAY_REGRESSION_RCA.md`
- Operator acceptance index: `HLM_V2_LONG_OPERATOR_ACCEPTED_TG60_20261223/CHECKPOINT.md`