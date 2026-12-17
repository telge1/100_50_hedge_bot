# HLM Modular V2 — architecture index

**Canonical entry:** [CANONICAL_SOURCE_AUTHORITY.md](CANONICAL_SOURCE_AUTHORITY.md) (repository, branch, consolidated checkpoint, verification status, navigation).

## Package layout (Phase 1a foundation)

| Path | Role |
|------|------|
| `src/hlm/core/models/` | Immutable session views, snapshot dataclasses |
| `src/hlm/core/commands/` | Typed commands + exchange-write classification |
| `src/hlm/core/events/` | Normalized event TypedDicts |
| `src/hlm/core/state_machine/` | Facades → legacy S0–S10 + coordinator evaluation |
| `src/hlm/architecture/` | Ownership, dependency rules, baselines, component map |
| `src/hlm/strategy/break_even/` | Combined dynamic BE calculator (Phase 1b.1) |
| `src/hlm/strategy/hedge/` | Hedge Open F1 quantity calculator (Phase 1b.2) |
| `src/hlm/strategy/partial_tp/` | Partial TP F2 quantity calculator (Phase 1b.3) |
| `src/hlm/strategy/*/` (other) | Placeholders (Phase 1b+ calculator extraction) |
| `src/hlm/exchange/`, `execution/`, `persistence/` | Placeholders (explicit migration phases) |
| `src/hlm/observability/` | Central structured logging (Phase 1c) |
| `tests/hlm_v2/` | Architecture + equivalence contract tests |

## Component docs

- [State Machine](components/state_machine.md)
- [Trading Manager](TRADING_MANAGER_INTERFACE_OWNERSHIP.md) — `src/hlm/core/trading_manager/README.md`
- [Execution](EXECUTION_INTERFACE_OWNERSHIP.md) — `src/hlm/execution/README.md`
- [Persistence](PERSISTENCE_INTERFACE_OWNERSHIP.md) — `src/hlm/persistence/README.md`

## Binding policies

- Cursor: `.cursor/rules/hlm-modular-v2-architecture.mdc`, `.cursor/rules/hlm-v2-code-hygiene.mdc` (additive; does not weaken canonical guards)
- Code hygiene and legacy retirement: [CODE_HYGIENE.md](CODE_HYGIENE.md), [LEGACY_RETIREMENT_POLICY.md](LEGACY_RETIREMENT_POLICY.md), [LEGACY_RETIREMENT_INVENTORY.md](LEGACY_RETIREMENT_INVENTORY.md)
- Observability: [OBSERVABILITY.md](OBSERVABILITY.md); legacy test baseline: [KNOWN_LEGACY_REGRESSION_BASELINE.md](KNOWN_LEGACY_REGRESSION_BASELINE.md)
- Legacy integration policy: `AGENTS.md`, `hlm-canonical-development-worktree.mdc`

## Workspace

Open `hlm-modular-v2.code-workspace` (multi-root). Prominent roots: `src/hlm`, `dashboard`, `tests`, `config`, Tools (`hedge_line_manager_v1/tools`), `docs`, `reports`, `.cursor/rules`. Historical trees stay on disk under **Historical & unrelated**. Full map: [WORKSPACE_ORGANIZATION.md](WORKSPACE_ORGANIZATION.md). Layout contract: `tests/hlm_v2/test_workspace_layout.py`.