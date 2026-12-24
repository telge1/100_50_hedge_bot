# Gate E waiver — Phase3 two-cycle harness (operator-approved)

**Date:** 2026-12-24  
**Mode:** CONTROLLED / APPROVED_FUNCTIONAL_FINALIZATION / DEV_ONLY  
**Operator approval:** Explicit waiver of Phase3 `test_hlm_phase3_shared_rehedge_two_cycle_parity_v1.py` as **prerequisite** for QA_PENDING functional candidate on this branch.

## Waived (for this candidate only)

- Full LONG+SHORT **Phase3** five-test two-cycle parity suite (not run; not claimed passed).
- Full **R25 273** groupwise regression as Gate-E blocker for **this** commit (per operator assignment `SHORT_FUNCTIONAL_CANDIDATE_FINALIZATION`).

## Retained (minimal verification)

- Focused binder / safety / R26 close-rest tests (documented command list in `QA_PENDING_CHECKPOINT_20261224.md`).
- Existing committed Shared Re-Hedge coordination tests on HEAD where included in minimal run.
- **Decisive acceptance** deferred to controlled isolated testnet/REAL with existing logs (not this commit).

## Not waived

- HLM stability, recovery tag + push, assignment scope, pre-commit hooks, LONG TG60 protection, no production :3000 deploy, no `DEV_VERIFIED` claim.

## Preservation

- Unfinished Phase3 harness preserved only in worktree / `recovery_worktree_snapshot_20261224T2107Z.tar.gz` — **excluded** from functional commit.