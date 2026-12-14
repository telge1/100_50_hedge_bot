# Phase 3d.1 — Central State Machine Foundation

**Verdict:** `HLM_MODULAR_V2_PHASE3D1_CENTRAL_STATE_MACHINE_FOUNDATION_DEV_VERIFIED`

## Reused authoritative logic (no competing SM)

| Legacy module | Role in V2 |
|---------------|------------|
| `hlm_central_state_snapshot_v1` | `derive_hlm_main_state` / `build_central_state_snapshot` body (S0–S10, substates, flat evidence) |
| `hlm_hedge_lifecycle_v1` | `merge_lifecycle` parallel substates (TP, Close Rest, Re-Hedge) |
| `hlm_exit_phase_v1` | Consumed inside legacy snapshot derivation (unchanged) |
| `hlm_trade_coordinator_v1` | Not duplicated; coordinator facade remains separate (LEG-004) |

V2 entry: `CentralStateDerivationEvaluator` → `legacy_bridge.py` (single LEG-003 import surface).

## V2 additions (derivation-only)

- Typed `StateDerivationRequest` + PA / reconciliation / accounting overlays (`inputs.py`)
- Session overlay merge without mutating `TradingSessionView` (`session_merge.py`)
- Evidence blockers + `lifecycle_confirmation_eligible` (does **not** change legacy `main_state`; defers confirmed advancement when overlays are stale/incomplete)
- `CentralStateDerivationOutcome` preserves `trade_generation`, `state_revision`, correlation logging via `ComponentId.STATE_MACHINE`

## Direction

One shared derivation path; LONG vs SHORT primary is session `primary_side` + physical legs (mirrored in tests via `DirectionProfile` fixtures). **SHORT REAL remains blocked** at production gates (unchanged).

## Baseline parity (frozen `599d08ef`)

- Checkpoint TG21/TG23 JSON: `test_state_machine_equivalence.py` — `main_state` and snapshot facets match legacy `build_central_state_snapshot` on isolated copies.
- P3-style progression scenarios: `test_central_state_machine_foundation.py`.

### Intentional V2-only surface (not in legacy dict)

- `evidence_blockers`, `lifecycle_confirmation_eligible` on `CentralStateDerivationOutcome`.
- Overlay fields merged into derived session copy only for legacy call (not written to persistence in this phase).

### Unresolved SHORT behavior (documented)

- Legacy snapshot tests for SHORT primary are thinner than LONG in production suite; V2 mirrors setup → `S3_SHORT_CONFIRMED` and reuses legacy derive. Full SHORT REAL lifecycle parity remains gated by existing production blockers and legacy mock slices — no new SHORT rules added in 3d.1.

## Competing writers (unchanged)

Production still dual-writes `hlm_main_state` via `apply_central_state_snapshot_dual_write` in worker/store paths. V2 modular derivation is **not** wired to worker or `:3000` runtime.

| Writer | Status |
|--------|--------|
| `hlm_autonomous_worker_v1` / real worker tick | Authoritative runtime dual-write |
| `TradingStateMachineFacade` / `CentralStateDerivationEvaluator` | Dev/tests only |
| `hlm_trade_coordinator_v1` | Parallel policy evaluation (not state persistence) |

## Phase 3c.2 checkpoint

Post-implementation tag: `recovery-post-hlm-v2-phase3c2-accounting-persistence-recovery-20261214T*` on `f6250241` (verify at commit time).

## Tests

- `tests/hlm_v2/test_central_state_machine_foundation.py`
- `tests/hlm_v2/test_state_machine_equivalence.py`
- Full `tests/hlm_v2/` + mandatory legacy regression script at phase close.

## Out of scope (3d.1)

Trading Manager, chart line manager, production cutover, new persistent store, order execution, TG25/pool changes.