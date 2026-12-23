# TG59 — Independent Re-Hedge Dev Verification (READ_ONLY)

- **Protocols confirmed:** Global Master Development Protocol **V1.0.2**, HLM
  Master_Prompt **V5**. Mode: CONTROLLED / DEV_ONLY / INDEPENDENT_VERIFICATION / READ_ONLY.
- **Baseline:** `38f19a3d` (TG58 deployed). **Candidate:** TG59 rehedge-id worktree.
- Verifier probes: `/tmp/tg59_rehedge_probe.py` (baseline bytes),
  `/tmp/tg59_candidate_probe.py` (production-accurate candidate replay).
  No functional changes/commits/deploys/exchange writes by verifier.

## Runtime diff & hashes (Item 1)

Exactly **2 files, +17/−1** vs `38f19a3d`:

- `hlm_live_rehedge_prepare_v1.py`: required `generation` param;
  `hedge_line_order_link_id(..., generation=gen)`; idempotency key now includes
  `generation=gen`. SHA256 baseline `0e1ebc5a…` → candidate
  `78bcf459c084c5558243c69f67926b20cdb4cda4cf6672c38413e544ccb25faf`.
- `hlm_live_rehedge_execution_v1.py` (+8): resolves generation via existing
  `resolve_order_link_generation(session_doc, hedge_action="re_hedge_50", ref)`
  and passes it. SHA256 baseline `48138088…` → candidate
  `02ba7fc4901dd85095e6b58627a9b08e015f7f82f76bfd458fcd28c761541a23`.

No other runtime changes. Frontend untouched; SHORT PRIMARY untouched (Item 11 ✔).

## Findings per item

2. **Baseline repro:** ✔ On TG58-identical prepare bytes: TG61/TG63 production
   refs both yield `h:bb600d70:830a6c6c`; simulated Bybit registry:
   TG61 OK → TG63 `(110072, 'OrderLinkedID is duplicate')` — exact production outcome.
3. **Uniqueness across trades & cycles:** ✔ Resolver for `re_hedge_50` =
   identity-row generation → order_map generation →
   `entry_order_link_generation + rehedge_cycle_gen`. Production values extracted
   from trace: TG61 entry_gen **31**, TG63 **32** (monotonic per setup) → distinct
   links `:g31` vs `:g32` (probe). Within-trade new cycle: coordination increments
   `rehedge_cycle_gen` (`hlm_live_rehedge_coordination_v1.py:387`) → new generation.
4. **Deterministic identity reuse:** ✔ Identity row (`order_link_generation`)
   and order_map `generation` pin the retry identity; probe: second call on same
   logical order → `rehedge_already_handled`, zero new submits. Worker setup-lock
   serializes concurrent processing; restart reconciles via persisted
   order_map/identity generation (candidate tests:
   `test_deterministic_identity_reuse_same_intent`,
   `test_restart_reconcile_uses_order_map_generation` — pass).
5. **Pending-intent/order-matching preserved:** ✔ Only the link generation and
   idempotency-key generation inputs change; pending-intent reserve/finalize flow,
   coordinator gate, and order matching (by link/order_id) unchanged — TG44
   pending-intent suite passes; TG63-shape probe shows intent ack path via
   `finalize_pending_intent_from_submit_out` unmodified.
6. **All callers supply generation:** ✔ Repo-wide grep: sole production caller is
   `process_automatic_rehedge_v1` (now passes resolved generation); sole test
   caller updated. New required kwarg makes omission a loud TypeError, not silent.
7. **TG63 replay through real entry point:** ✔ Independent probe (production-accurate
   shapes: entry_gen 31/32, TG63 refs/triggers/qty, registry pre-seeded with TG61
   link): TG61 submit OK (ACTIVE), TG63 submit **OK** with distinct `:g32` link —
   no 110072.
8. **Ack/identity/overlay:** ✔ Lifecycle `REHEDGE_ACTIVE` with
   `rehedge_submitted_trigger=0.04805`, qty 125 persisted; order identity bound
   (order_id from confirm); after disk reload `build_real_rehedge_overlay` returns
   row kind `re_hedge_real` at price 0.04805 ✔ (genuine overlay path, not proxy).
9. **Failure classification:** Candidate battery failures —
   `test_rehedge_fill_cancels_close_rest_plan`, real_test_03 ×2,
   `test_panel_no_waiting_long_fill_when_confirmed_long_rejected_hedge`, plus
   `test_hlm_rehedge_after_tp_ack_staging_v1` collection ImportError — **all
   reproduced identically on clean `38f19a3d` archive** (baseline-identical,
   pre-existing; checkpoint's "3" subset understates by one panel test +
   collection error, both also baseline).
10. **Suites:** TG59 + TG58 + TG57 (minimal/simplified/planner) + TG55 + TG56 =
    **36 passed**. Re-Hedge/identity/pending battery (dynamic_rehedge,
    real_test_03, tg26b, tg40a, historical identity, order-identity panel, TG44):
    54 passed / 4 failed — all 4 baseline-identical (Item 9).
12. **TG63 session not auto-modified:** ✔ Diff contains no lifecycle-state reset,
    no REJECTED→retry semantics change, no recovery wiring; an already-REJECTED
    session remains exactly as-is until operator action. Production untouched.

## Remaining risks

- LIVE acceptance pending: next real partial-TP cycle must show RE-HEDGE_50
  acked on Bybit with a `:g<entry_gen>` link and visible `re_hedge_real` overlay.
- Generation uniqueness relies on `entry_order_link_generation` monotonicity per
  setup (observed 31→32 in production; clean-start increments it) plus
  `rehedge_cycle_gen` per cycle — deterministic and restart-safe via identity
  row/order_map pinning.
- Optional 110072-recovery hardening (existing
  `recover_duplicate_order_link_create`) remains unwired in the rehedge path by
  design of this minimal correction; not needed once generations are unique.

## Verdict

`TG59_INDEPENDENT_DEV_VERIFIED`

Duplicate-link defect reproduced on baseline and eliminated by generation
threading; deterministic retry identity, pending-intent behaviour, overlay
existence and TG63-sequence replay all proven at real entry points with
production-accurate values; all failures baseline-identical. STOP — no changes
made, awaiting operator decision on commit/deploy (separate approvals).
