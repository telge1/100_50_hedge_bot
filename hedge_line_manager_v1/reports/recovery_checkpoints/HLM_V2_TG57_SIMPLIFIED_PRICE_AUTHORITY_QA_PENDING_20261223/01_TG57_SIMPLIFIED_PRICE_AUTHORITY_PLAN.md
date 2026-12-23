# TG57 — Simplified BE Exit Price Authority: Architecture & Minimal Correction Plan

- **Protocols confirmed:** Global Master Development Protocol **V1.0.2**, HLM
  Master_Prompt **V5**. Mode: CONTROLLED / DEV_ONLY / READ_ONLY /
  ARCHITECTURE_AND_MINIMAL_CORRECTION_PLANNING.
- **Baseline:** `5e6ac3d1` (TG56). **Blocked candidate:** TG57 minimal-session-persist
  worktree (+84/−3, verdict `TG57_VERIFICATION_BLOCKED` — see
  `01_TG57_INDEPENDENT_VERIFICATION.md` in candidate checkpoint).
- READ_ONLY planning + isolated harness only. No implementation. SHORT untouched.

## 1. Current price data flow (baseline `5e6ac3d1` + TG57 candidate)

Five price notions currently coexist, written by different paths:

| Notion | Storage | Written by | Consumed by |
|---|---|---|---|
| Calculated BE target | `combined_be` result → sync plan (`long_tp_price`/`short_sl_price` targets) | BE calculator (strategy) | BE sync placement instruction only |
| Requested price | `exit_legs[].requested_normalized_price` | `build_exit_leg_record` | reconcile comparison |
| **Exchange-confirmed price** | `exit_legs[].confirmed_price` + `.exchange_confirmed_price` (mirrored pair) | W1–W4 below | Trading Box/status (`confirmed_exit_price`), planner prev-reuse, chart (indirectly) |
| Operator override | `manual_exit_overrides[leg]` (+ meta) | `bind_manual_override_meta` (after exchange confirm) | planner target authority (TG56 fix 2), chart dynamic payload |
| Exit-state mirror | `hlm_exit_levels.json` (`state.long_tp_price/short_sl_price`) | `project_confirmed_be_exit_leg_to_exit_state` (operator path only) | chart payload when **not** dynamic-armed; initial-phase prices |

Chart overlay (`build_real_exit_levels` → `exit_levels_payload_for_sync`): in dynamic
phase the line price is the **override** (state ignored); pre-dynamic it falls back to
exit-state prices. Trading Box reads **confirmed_price**. Two display authorities that
must agree by construction — they diverge exactly when persistence desyncs
(TG59: override wiped ⇒ chart BE; TG55: confirmed stale ⇒ box BE while chart correct).

WS evidence (`ws_trigger_price`, `ws_updated_time_ms` in leg rows) is correctly
evidence-only: `patch_exit_leg_from_owned_native_order` never writes confirmed fields
and guards monotonic `updated_time_ms`.

## 2. Proposed simplified flow (operator-approved logic A–D)

**Single authoritative confirmed-price source: session `exit_legs[leg].confirmed_price`**
(with `exchange_confirmed_price` as its identical mirror, written by the same writers
in the same mutation). No new file. `hlm_exit_levels.json` remains strategy/initial-phase
state only — it stops being a dynamic-phase price source.

- **Fill (A):** new applied fill ids → `clear_manual_overrides_on_confirmed_fill`
  (existing, idempotent: empty `applied_execution_ids` = no reset — repeated events
  safe) → BE sync places/amends both legs at calculated BE → on exchange confirmation
  the sync writes `confirmed_price=BE` (W1/W7) → chart/box read confirmed.
- **Drag (B):** exchange amend → on confirmation `bind_manual_override_meta` writes
  override **and** confirmed/exchange_confirmed in one serialized mutate (existing) →
  chart/box read confirmed. Other leg untouched (existing per-leg mutator).
- **Normal cycles (C):** planner targets = override if present else BE target, but
  **no write** may occur without exchange confirmation; unchanged/revision-current
  syncs rebuild rows from prev/override authority (TG56) and never from a stale
  snapshot. Persist layer only writes field-scoped patches of keys the writer owns.
- **Next fill (D):** repeat A.

Chart change required (small): `build_real_exit_levels` dynamic branch takes prices
from `confirmed_exit_price(session, leg)` instead of overrides; overrides remain
planner input only. After a correct drag confirmed≡override (same mutate), after a
fill reset confirmed=BE placement — behaviour identical in all correct states,
single authority in all states.

## 3. Complete confirmed-price writer list (ownership)

Writers of `confirmed_price`/`exchange_confirmed_price` (must be the **only** ones):

| # | Writer | Function (file) | Trigger / authority |
|---|---|---|---|
| W1 | BE sync after exchange submit + REST reconcile | `build_exit_leg_record` rest branch (`hlm_live_real_exit_leg_v1.py`) | exchange-confirmed only |
| W2 | BE sync prev-reuse / unchanged | `build_exit_leg_record` elif-branch + `apply_sync_leg_result` (`hlm_live_real_exit_leg_v1.py`) | override==requested ⇒ override; else prev confirmed (TG56) — never BE target |
| W3 | Operator drag | `bind_manual_override_meta` (`hlm_live_real_exit_lifecycle_v1.py:98-107`) | after exchange success, same mutate as override |
| W4 | Mirror fallback | `merge_exit_leg_into_store` (`hlm_live_real_exit_leg_v1.py:232`) | confirmed←exchange_confirmed when missing (not independent) |
| — | WS native bind | `patch_exit_leg_from_owned_native_order` | **evidence only — verified never writes confirmed** |

Secondary-store writer: `project_confirmed_be_exit_leg_to_exit_state`
(`hlm_live_be_exit_operator_persist_v1.py`, single caller = operator drag path)
writes `hlm_exit_levels.json` dynamic prices. **Eliminable** once chart reads
confirmed_price (see §5).

Persist-layer reverters (not price writers, but able to revert confirmed prices —
the actual TG57/TG59 defect class):

| Site | Pattern | Status |
|---|---|---|
| Bridge early tick (`:511` baseline) | whole `sess_doc` patch | TG57 candidate: fresh-reload replay + field patch — **but `exit_legs` in owned keys reintroduces confirmed loss (QA-blocked)** |
| Bridge post-fill (`:979` candidate numbering) | `session_patch=dict(sess_doc)` (+UNSET overrides on fill-clear) | **open lost-update** (QA probe reproduced) |
| Bridge closure (`:1931`) | whole `sess_doc` patch after closure tick | **same defect class** (identical call shape; closure pops `exit_legs`/overrides/`applied_exit_revision`) |
| Worker engine accounting sync (`hlm_worker_engine_v1.py:663,702`) | load-fresh→whole save | minor residual (load immediately before save); same-pattern fix optional |
| Bridge post-P1HFG | TG56 field patch | ✔ correct (template for the fixes) |

## 4. Review of TG55 / TG56 / blocked TG57 candidate

- **TG55** (align confirmed on operator persist): **necessary, retain.** It is what
  makes confirmed≡override after a drag — the precondition for the single-source
  chart switch in §2.
- **TG56 fix 1** (post-P1HFG field-scoped persist): **necessary, retain** — proven
  correct in TG59 (lt override survived ~20 ticks).
- **TG56 fix 2** (rebuild override authority): **necessary, retain** — planner/rebuild
  must never rewrite confirmed to BE target in normal cycles (logic C).
- **TG57 candidate** (early-tick fresh-reload + WS replay + field patch):
  **retain mechanism, simplify ownership.** Replay is necessary (tick never applies
  ingest mutations to `sess_doc`; results are the only record — QA item 3 ✔).
  The defect is solely `exit_legs ∈ _WS_INGEST_SESSION_OWNED_KEYS`: replay bind
  writes evidence-only leg fields, so `exit_legs` enters the patch and wholesale
  replacement reverts concurrent operator confirmed prices. Removing `exit_legs`
  from the owned set eliminates the race completely (probe §6): bind evidence then
  persists via the tick's existing `_persist_exit_legs_and_applied_revision` path
  and/or next WS delivery — evidence is re-derivable, confirmed prices are not.
  No partial revert of the replay mechanism is warranted.
- **Redundant paths eliminable:** (a) dynamic-phase exit-state price mirror
  (`project_confirmed_be_exit_leg_to_exit_state` call in operator path) once chart
  reads confirmed; (b) override-as-chart-price in `build_real_exit_levels` dynamic
  branch. Both are removals, not new mechanisms. Initial-phase exit-state prices
  (`initial_long_tp_price`) are strategy state, not BE confirmed prices — untouched.

## 5. Smallest necessary correction plan (3 sites, 1 ownership change, 1 display change)

All changes reuse existing TG56 field-patch machinery; no new guards/locks/files.

1. **Bridge `_WS_INGEST_SESSION_OWNED_KEYS`: remove `"exit_legs"`.**
   (`hlm_live_real_worker_bridge_v1.py`) — kills the QA-proven race; candidate
   mechanism otherwise unchanged.
2. **Bridge post-fill persist (`:979`):** replace `session_patch=dict(sess_doc)` with
   owned-key diff: snapshot owned fields at tick load (existing
   `_snapshot_worker_owned_session_fields` over the WS-ingest owned set), patch =
   changed owned keys + `SESSION_PATCH_UNSET` for `manual_exit_overrides`/
   `manual_exit_override_meta` **only when** `manual_overrides_cleared_on_fill`.
   Fill-reset semantics unchanged; concurrent operator drags outside owned keys survive.
3. **Bridge closure persist (`:1931`):** same owned-diff pattern with closure key set
   = WS-owned ∪ {`manual_exit_overrides`, `manual_exit_override_meta`,
   `applied_exit_revision`}, removed keys → `SESSION_PATCH_UNSET` (closure pops them).
   Confirmed: **yes, same defect** — whole-doc write after a long closure processing
   window can wipe a concurrent drag; at closure the drag is economically moot but
   the wipe can also resurrect popped legs/overrides into the next generation's doc.
4. **`_session_owned_field_patch`: removed-key → `SESSION_PATCH_UNSET`** (currently
   writes `None`); needed by (3), harmless for (1)/(2) (no removals there).
5. **Chart single-source:** `build_real_exit_levels` (`hlm_live_real_exit_lifecycle_v1.py`)
   dynamic branch: prices from `confirmed_exit_price(session_doc, leg)`; remove the
   `project_confirmed_be_exit_leg_to_exit_state` call from the operator drag path
   (`hlm_live_real_session_v1.py:2255`) and delete the now-uncalled projector
   (single-caller verified). Trading Box already reads confirmed — no change there.
6. **Tests:** add QA race interleaving (amend between reload and patch) + §6 scenario
   as regression tests; re-run TG55/TG56/TG57 + bridge/ingest/accounting/lifecycle
   battery (baseline-identical pre-existing failures documented in QA report).

Explicitly **not** proposed: new persistence file, new locks/retries, leg-specific
logic, reload-before-patch heuristics, changes to planner/BE calculation/exchange paths.

## 6. Isolated reproduction / acceptance harness (executed)

`/tmp/tg57_scenario_probe.py` on candidate-tree code, isolated tmp store, real
`bind_manual_override_meta` / `clear_manual_overrides_on_confirmed_fill` /
`merge_exit_leg_into_store` / `patch_exit_leg_from_owned_native_order` / bridge delta;
exchange confirmations simulated at the write boundary (labelled in harness).
Under the **proposed** persistence (candidate delta minus `exit_legs`; owned-diff
+UNSET for post-fill/closure patterns):

- Fill A → BE 0.04941 both legs ✔; drags lt 0.04951 / ss 0.04955 ✔
- 100 normal cycles (stale WS rows, repeated deduped fill events, stale WS
  observations with older ms): prices intact, no resets ✔
- Rejected amendment (no bind): unchanged ✔
- QA race interleaving (amend after reload, before patch): override **and**
  confirmed survive ✔ (fails on current candidate — QA probe)
- Fill B → overrides cleared, both 0.04890 ✔; ss drag → 0.04910, lt stays ✔
  (reversed drag order vs cycle A ✔)
- Closure pops via UNSET: legs+overrides removed, no resurrection ✔
- Baseline whole-doc pattern control: ss lost exactly as TG59 ✔ (repro)

Result: **ALL PASS** under proposed rules; baseline pattern reproduces the defect.

## 7. Acceptance test plan for implementation assignment

- Unit: TG57 suite extended with race interleaving (probe cases A–D) + scenario
  (§6 steps 1–14 as one test) + reversed-order drags + rejected amend + stale WS obs.
- Regression: TG55, TG56, TG57, TG53-lifetime/diagnostics, WS-bridge, TG20-ingest,
  dynamic-BE lifecycle, P6F exit-sync, WS-accounting battery; 3 known
  baseline-identical failures must remain exactly those 3.
- LIVE acceptance (operator): TG59-shaped session — BE placement, both-leg drags,
  ≥5 min normal cycles, assert chart==box==exchange for both legs; partial fill;
  re-drag; flat/closure.

## 8. Disposition of blocked TG57 candidate

**Retain and simplify — do not revert.** The replay/fresh-reload mechanism is the
correct minimal shape; the single erroneous ownership entry (`exit_legs`) is removed
by plan item 1, and items 2–5 close the sibling sites the same way. Estimated diff
vs candidate: −1 key, ~30 lines changed across 3 bridge sites + patch helper,
1 display function, 1 call removal. No new mechanisms.

Final status:

`TG57_SIMPLIFIED_PRICE_AUTHORITY_PLAN_AWAITING_APPROVAL`

STOP — awaiting operator approval. No functional changes made.
