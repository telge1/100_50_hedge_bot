# Position authority interface ownership (Phase 3b.1)

## Production authority (unchanged)

| Responsibility | Authoritative module |
|----------------|---------------------|
| Confirmed REST ingest | `hlm_position_authority_v1.ingest_rest_reconcile` |
| Hint / WS merge (non-REST flat) | `hlm_position_authority_v1.ingest_position_hints` |
| Process-scoped confirmed store | `hlm_position_authority_v1._CONFIRMED_STORE` |
| Reconcile path wiring | `hlm_position_authority_integration_v1` |
| Hedge / tick probes | `hlm_position_authority_contract_v1` |
| Fail-closed positions parse (legacy import) | `hlm_reconcile_positions_normalize_v1` |
| Position decision JSONL | `hlm_execution_trace_v1.trace_position_authority_decision` |
| Worker engine position ledger | `hlm_worker_engine_v1` (accounting; not position authority) |

**Competing writers (remain until cutover):**

- `_CONFIRMED_STORE` updates only on successful REST ingest (legacy) and hint ingest.
- Worker / accounting quantities are hints only; never authoritative flat without REST.
- Session persistence does not replace confirmed store (TG25 / P5 isolation pattern).

## V2 modular authority (foundation)

| Responsibility | Path |
|----------------|------|
| Evidence scope binding | `src/hlm/positions/models.py` (`EvidenceScope`) |
| REST-only ingest core | `src/hlm/positions/rest_apply.py` |
| Central port + in-process store | `src/hlm/positions/authority.py` (`CentralPositionAuthority`) |
| Reconcile normalize (599d08ef parity) | `src/hlm/positions/reconcile_normalize.py` |
| V2 REST evidence adapter | `src/hlm/positions/v2_evidence.py` |
| Primary / hedge roles | `src/hlm/positions/roles.py` + `hlm.core.direction` |
| Defensive reads | `src/hlm/positions/defensive.py` |
| Component diagnostics | `ComponentId.POSITION_AUTHORITY` via `log_decision` |
| Legacy registry (reference) | `src/hlm/positions/legacy_responsibilities.py` |

No production worker cutover. Phase **3b.2** wires isolated harness only:

| Path | Role |
|------|------|
| `reconciliation/position_authority_bridge.py` | CONFIRMED `WsRestConfirmationEvidence` → authority ingest |
| `IsolatedPrivateWsRestWorkerHarness.position_authority` | Opt-in central store in fake WS/REST harness |
| `IsolatedPositionConsumerView` | Defensive snapshot for isolated consumers |
| `SnapshotComposeRestRecoveryPort.compose_snapshots` | Correlation-bound composed positions (no extra REST) |

## Intentional safety notes vs frozen baseline

| Topic | Behavior |
|-------|----------|
| Failed REST | Never writes confirmed flat; retains `last_confirmed_*` separately from `current_*` staleness |
| Store mutation | Matches legacy: only `freshness=fresh` successful REST updates persisted bundle |
| Account scope | V2 `EvidenceScope.account_scope` extends the store key for future multi-account harnesses; legacy key unchanged until adapter |
| Hint ingest | Not extracted in 3b.1 — legacy `ingest_position_hints` remains sole hint path |
| Execution trace | Modular path uses observability `log_decision`; does not duplicate `hlm_execution_trace_v1` |

## TG25 regression inspection (no root-cause claim)

Documented P5 / coordination regressions (`LEGACY_REGRESSION_READINESS_ANALYSIS.md`) stress **process-scoped store isolation** and **import-site patching** for position probes. V2 tests use `trade_generation=25` scope with failed REST after confirmed long — verifying stale view without flattening stored confirmation. This does not assert a historical TG25 root cause.

## Direction

Physical LONG/SHORT legs are authoritative. `DirectionProfile` maps primary versus hedge for tests and future consumers only.