# TG44 Replay Phase 0/1 — Independent Verification Evidence

**Verdict:** `TG44_REPLAY_PHASE_0_1_DEV_VERIFIED` (test infrastructure only; open TG44 trading defects are NOT fixed by this package)
**Verifier mode:** CONTROLLED / INDEPENDENT VERIFICATION / READ_ONLY
**Baseline:** `hlm-v2 @ 167b37c1920caaa5c37a4bfc4f8de23ff3ec20a8`
**Functional baseline of evidence:** `e6848ed0f75c83f2facbb52f82b38e4c22b80bb2`

## Scope / diff
- Tracked diff vs HEAD at verification time: empty. Package = new files only:
  `dashboard/research_charts/tests/test_hlm_tg44_milestone_replay_phase1_v1.py`,
  `dashboard/research_charts/tests/hlm_tg44_replay_fixtures_v1.py`,
  `hedge_line_manager_v1/tools/hlm_tg44_evidence_freeze_v1.py`, this checkpoint directory.
- Excluded: untracked `log_audit_TG44_20261222/` (prior audit evidence), production runtime files, unrelated working-tree changes.

## Evidence freeze — independently recounted
- `tg44_execution_trace_full.jsonl`: 6,595 lines = primary cutoff 5,005 (through 2026-12-22T11:22:30Z) + post-cutoff supplement 1,590.
- SHA256 of full trace matches manifest (`36866e398f…`).
- 6 unique WS execution ingress rows vs 3 booked worker-ledger fills (terminal fills absent from ledger).
- UNVERIFIED entries present: duplicate exec_id `58e3628f-*` conflicting order_id/side; missing partial `order_create_confirmed`; empty order_link on `e0f07eb2…`.
- Secret scan (api_key/secret/token/password/bearer/signature/X-BAPI-SIGN patterns) over all evidence JSON/JSONL: 0 hits. Freeze tool masks audit rows + masked manifest export.

## Independent test execution
Isolated `git archive 167b37c1` copy under /tmp + package files only; main venv python; env per Phase-0/1 report
(`HLM_COOPERATIVE_YIELD_ENABLED=0`, `HLM_WS_FAST_EXECUTION_ENABLED=0`, writes forbidden, mock allowed):
**12 passed in 0.44s.**

Per-test classification:
- Productive code paths executed: hedge-fill `engine.ingest_ws_message` apply; all-6-ingress terminal-defect reproduction (`fills < 6`); `partial_tp_drawing_retired` helper (True on milestone — live defect NOT reproduced, browser path open); `session_accounting_recovery_pending` predicate on terminal milestone.
- Pure fixture/evidence checks: manifest counts, IST-vs-ingress counts, UNVERIFIED documentation, accounting-apply oracle, amend-failed evidence, IST/SOLL separation, perf-reference meta.
- Historical live performance values are labelled live-only in manifest/test — not replay runtimes.

## Oracles
IST = observed defective live state (residual 500/125, retirement false, recovery pending true).
SOLL = independent target contract (residual 0/0, terminal fills booked, retirement true, intent finalized).
Separation asserted by test; SOLL is declarative in Phase 0/1 and becomes behavioural assertions in Phase 2.

## Limitations (documented in package)
Cooperative yield and fast execution disabled in this module — no production-parity wake/yield claim.
Full sequential worker-tick replay and browser overlay replay remain Phase 2+.

## Repository-hygiene exclusion (external archive)
The 7 large `.jsonl` evidence files (trace full/primary/supplement, structured events, dedupe, flat-accounting, real-audit) are forbidden by the repository hygiene hook (`.jsonl` suffix banned, >256 KiB staged-file limit; see `docs/hlm_v2/REPOSITORY_HYGIENE.md`). They are therefore NOT committed. No Phase-0/1 test opens them (fixtures load only `.json` evidence). They are preserved byte-identical in an external archive outside the repo: `~/tg44_replay_evidence_archive_20261222/tg44_phase0_1_jsonl_evidence.tar.gz` with `SHA256SUMS.txt`; counts/hashes remain recorded in `EVIDENCE_MANIFEST.json`. Phase 2 replay work must restore them from that archive if raw trace replay is required.

## Finalization
- Pre-change recovery tag: `recovery-pre-tg44-replay-phase0-1-167b37c1-20261222` → 167b37c1 (pushed, remote-verified).
- DEV_VERIFIED tag: `HLM_V2_TG44_REPLAY_PHASE_0_1_DEV_VERIFIED_20261222` → finalization commit (see git log).
- Post-change recovery tag: `recovery-post-tg44-replay-phase0-1-<commit-short>-20261222`.
- Scope: this directory's `assignment_scope.v1` (baseline 167b37c1).
