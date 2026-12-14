# State machine interface ownership (V2)

## Owner

`src/hlm/core/state_machine/` — central **derivation** only (S0–S10, lifecycle substates, flat evidence, S10 eligibility helpers).

## Public API

| Symbol | Purpose |
|--------|---------|
| `TradingStateMachineFacade` | Back-compat thin wrapper |
| `CentralStateDerivationEvaluator` | Preferred V2 entry with evidence overlays |
| `StateDerivationRequest` | Session view + optional PA / reconciliation / accounting inputs |
| `CentralStateDerivationOutcome` | Snapshot + evidence gates + generation/revision metadata |
| `legacy_bridge.py` | Sole allowlisted import of `hlm_central_state_snapshot_v1` / `hlm_hedge_lifecycle_v1` (LEG-003) |

## Legacy body (authoritative until cutover)

`dashboard/research_charts/hlm_central_state_snapshot_v1.py` — do not fork transition priorities or S0–S10 semantics in V2.

## Consumers (today)

- `IsolatedPrivateWsRestWorkerHarness` + `IntegratedCentralStateComposer` (3d.2, opt-in)
- V2 unit/integration tests
- Future trading manager wiring (not in 3d.2)

## Non-goals

- No exchange writes
- No session filesystem persistence from this package
- No duplicate lifecycle merge implementation