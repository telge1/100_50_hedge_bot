# TG44 Pending-Intent + Recovery-Status R2 — Independent QA (read-only)

Baseline `2446370a` · Scope: only D1/D2 re-verification.

## D1 — fail-closed evidence gate: FIXED
`dynamic_be_exit_sync_confirm_evidence_complete`: `confirmed_at > 0` required,
`requested_normalized_price` required without confirmed-price fallback,
non-empty `applied_exit_revision` per leg required and equal across both legs.
Probes on candidate: FULL valid → True; missing `confirmed_at` → False;
missing requested price → False; empty revisions → False; stale `confirmed_at`
→ False. Productive writer verified: `build_exit_leg_record`
(`hlm_live_real_exit_leg_v1.py`: requested=:161, revision=:168, confirmed_at
on exchange_confirmed=:169) sets all gate fields on the real path.

## D2 — headline status split: FIXED
Headline `RECOVERY_PENDING` only from accounting conflicts
(`accounting_recovery_pending` / `execution_accounting_pending` /
`accounting_residual_deficits`); `unresolved_pending_intent` stays in
`readiness_conflicts` informationally. Probes: normal acked intent →
accounting conflicts `[]` (status OK), all conflicts
`[unresolved_pending_intent]`; accounting residual →
`[accounting_recovery_pending]` (visible). FAULT skip unchanged.

## Regression
Isolated archive (baseline + candidate patch + untracked files): **79 passed,
5 skipped** (84 collected; skips pre-existing env-gated in unchanged modules —
Agent claim "84 passed" corrected to 79+5). No failures.

## Scope
Diff vs `2446370a` confined to the 4 candidate files + new readiness module +
test module. No pool/orderbook/delta/market/SHORT/chart/ownership changes,
no new regressions. No code changes by QA; no commit/push/deploy.

Verdict: **TG44_PENDING_INTENT_AND_RECOVERY_STATUS_FIX_DEV_VERIFIED**
