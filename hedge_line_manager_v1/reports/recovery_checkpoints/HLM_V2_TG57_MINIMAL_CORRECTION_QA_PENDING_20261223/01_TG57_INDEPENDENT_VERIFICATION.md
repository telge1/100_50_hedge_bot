# TG57 — Independent Dev Verification (READ_ONLY)

- **Protocols confirmed:** Global Master Development Protocol **V1.0.2**,
  HLM Master_Prompt **V5**. Mode: CONTROLLED / DEV_ONLY / INDEPENDENT_VERIFICATION / READ_ONLY.
- **Baseline:** `5e6ac3d1` (TG56). **Candidate:**
  `/home/telgenbuescher/projects/hlm-v2-tg57-minimal-session-persist-wt-20261223`
  (HEAD `5e6ac3d1`, uncommitted diff: `hlm_live_real_worker_bridge_v1.py` **+84/−3**,
  new test file `test_hlm_tg57_minimal_correction_v1.py`, checkpoint dir).
- No functional modifications, commits, deploys, restarts or exchange writes by verifier.
  Probes ran in isolated tmp stores (`apply_hlm_test_isolation`).

## Mechanism under review

Baseline `bridge:511` persisted the whole tick-loaded `sess_doc`
(`persist_real_session_patch(sym, live_setup_id, sess_doc)`) → TG59 lost update.
Candidate replaces it (`bridge:589` in candidate numbering) with
`_persist_ws_ingest_session_delta`: reload disk doc fresh → snapshot owned keys →
replay WS-ingest results (`maybe_bind_native_exit_order_observation` +
`apply_owned_order_to_session`) onto the copy → field patch over
`_WS_INGEST_SESSION_OWNED_KEYS` (= TG56 P1HFG 15 keys + `order_authority` + `exit_legs`)
→ persist patch only.

## Findings per mandatory item

1. **Baseline reproduction:** ✔ Independent probe (`/tmp/tg57_probe.py`, TG56 code)
   reproduced the TG59 lost update exactly (stale whole-doc persist wiped ss override,
   lt kept). Candidate's own baseline-repro tests also pass (both legs).
2. **Diff necessity:** All additions are used by the new persist path
   (`_session_owned_field_patch` generalization, `_WS_INGEST_SESSION_OWNED_KEYS`,
   `_snapshot_ws_ingest_owned_fields`, `_ws_ingest_result_row_owned`,
   `_replay_ws_ingest_results_onto_session`, `_persist_ws_ingest_session_delta`).
   No dead code found. Necessity of `exit_legs` in owned keys: **disputed** — see (5)/(6).
3. **Why replay instead of simple field patch:** ✔ Justified. In the tick,
   `engine.ingest_ws_message` mutates engine state and returns result rows carrying
   `observation`/`session_patch` descriptors; the baseline tick never applied them to
   `sess_doc` (it persisted the untouched loaded doc). A loaded→sess_doc field diff
   would therefore be empty — the intended mutations exist only as result rows, so
   replay onto a fresh disk copy is the mechanism that materializes the delta without
   a stale whole-doc write.
4. **No duplicate processing:** ✔ By code inspection, replay calls only
   `maybe_bind_native_exit_order_observation` and `apply_owned_order_to_session`
   (documented "no synthetic fills"): pure session-doc evidence mutation
   (order_map/order_authority/exit-leg rows). No engine ingest, executor, accounting,
   lifecycle or exchange calls are reachable from the replay path.
5. **`_WS_INGEST_SESSION_OWNED_KEYS` audit:** Keys = TG56-owned 15 +
   `order_authority` + `exit_legs`. `manual_exit_overrides`/`manual_exit_override_meta`
   correctly excluded → overrides cannot be wiped by this site (probe-confirmed).
   **`exit_legs` inclusion is the defect in (6):** replay's native-bind mutates leg
   rows (evidence fields), so `exit_legs` enters the patch whenever bind touches any
   leg; `merge_session_doc_patch` (`src/hlm/persistence/session_patch.py:23`) replaces
   top-level keys wholesale (only `order_map` deep-merges) → the patch's `exit_legs`
   is a snapshot from reload time.
6. **Amend after reload, before patch persist — FAILED.** Independent probe
   (`/tmp/tg57_verify_probe.py`) monkeypatches the bridge persist to inject a real
   operator amendment (`bind_manual_override_meta` via `mutate_real_session`) after
   the candidate's reload+replay but before the patch merge. All four cases
   (ss-op+ss-row, ss-op+lt-row, lt-op+ss-row, ss-op+ss-row trigger=new):
   patch keys include `exit_legs`; result: **override intact (0.04951) but
   `confirmed_price` reverted to BE (0.04941)** — `LOST` for confirmed price in every case.
7. **Proof obligation (neither override nor confirmed losable): NOT MET.**
   Overrides: proven safe. Confirmed prices: **can be lost** in the
   reload→persist interleaving via wholesale `exit_legs` replacement.
   Mitigation (code-based, not full-tick probed): TG56 fix-2 rebuild restores
   confirmed from the intact override on the next BE sync (`build_exit_leg_record`
   prev-reuse: override==requested → keep override as confirmed), so production
   impact would be a transient (<1 tick) chart/status flicker, not the persistent
   TG59 override loss. The mandatory proof as stated nevertheless fails, and the
   candidate's tests do not cover this interleaving (they amend **before** calling
   `_persist_ws_ingest_session_delta`, i.e. before its reload).
8. **Multiple consecutive amendments:** Candidate sequence tests (both orders,
   amend→persist→amend→persist) pass — 9/9 TG57 tests. Under the (6) interleaving,
   each cycle carries the same transient confirmed-price race.
9. **Legitimate paths:** Fill resets (UNSET patch at post-fill site), BE
   recalculation, closure and order-authority evidence are untouched by the diff;
   replay explicitly covers `order_authority`/`order_map` evidence. ✔
10. **Remaining whole-doc sites:** Reproduced lost update at the :979-pattern
    (`session_patch = dict(sess_doc)` post-fill persist): stale copy persist after
    operator amend → override `None`, ss confirmed reverted to BE. The :1931
    closure persist (`persist_real_session_patch(..., sess_doc)` whole doc) is the
    identical call shape → same lost-update class by construction. Both are
    **pre-existing** (unchanged by candidate; :979 UNSET semantics for fill-reset
    are legitimate, but a concurrent operator drag can still be wiped).
    Missing production reproduction does **not** establish safety — both sites
    remain open lost-update windows outside TG57 scope.
11. **Regression suites (candidate tree, PYTHONPATH=src:dashboard):**
    - TG57 candidate tests: **9 passed**.
    - TG55 + TG56 + TG53-lifetime + startup-diagnostics + WS-rest-bridge + TG20-ingest: **32 passed**.
    - WS-accounting/dynamic-BE/P6F-exit-sync/P6-WS5B-accounting battery: 25 passed,
      **3 failed — verified baseline-identical** on pristine `5e6ac3d1` archive
      (`test_fast_then_full_null_position_idx_applies_once`,
      `test_full_then_fast_null_position_idx`,
      `test_delayed_execution_stale_trade_generation_not_applied`). Pre-existing, not candidate-caused.
12. **Scope isolation:** Candidate diff = 1 runtime file (worker bridge) + 1 test file
    + checkpoint. No frontend, no SHORT PRIMARY paths. Prod checkout untouched by
    this verification (no writes outside candidate checkpoint dir + /tmp probes). ✔

## Remaining risks

- **(Blocking)** Reload→persist interleaving loses `confirmed_price` via `exit_legs`
  wholesale replacement whenever replay bind touches any leg row. Window is
  microseconds (in-memory replay) vs seconds in baseline, and TG56 rebuild repairs
  confirmed from override next tick — but the stated proof obligation fails and the
  exact TG57 chart symptom can recur transiently.
- Pre-existing whole-doc sites :979 (post-fill) and :1931 (closure) retain the
  lost-update class for concurrent operator amends.
- `session_saved` trace projections omit override/leg keys (from TG57 RCA) — disk
  state in such races remains inferable only by triangulation.

## Suggested minimal remedy (for operator decision — not implemented)

Remove `exit_legs` from `_WS_INGEST_SESSION_OWNED_KEYS` (native-bind leg evidence
already persists via `_persist_exit_legs_and_applied_revision` later in the tick),
or otherwise exclude operator-owned leg fields from the replay patch; add the
reload→persist interleaving test (probe case A–D) to the TG57 suite. This is a
one-line ownership correction, no new guards.

## Verdict

`TG57_VERIFICATION_BLOCKED`

Core TG59 defect (override loss at :511) is fixed and regression-clean, but mandatory
item 6/7 proof fails: confirmed prices **can** be lost when an operator amendment
lands between the candidate's fresh reload and its patch persist (`exit_legs`
wholesale replacement). STOP — no changes made, awaiting operator decision.
