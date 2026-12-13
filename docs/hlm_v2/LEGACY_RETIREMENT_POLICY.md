# HLM Modular V2 — legacy retirement policy (binding)

Controlled retirement of `dashboard/research_charts/hlm_*.py` and related bridges as modular components in `src/hlm/` become authoritative.

**Inventory:** [LEGACY_RETIREMENT_INVENTORY.md](LEGACY_RETIREMENT_INVENTORY.md)  
**Hygiene:** [CODE_HYGIENE.md](CODE_HYGIENE.md)  
**Route map:** [MIGRATION_MAP.md](MIGRATION_MAP.md)

## Goals

- One authoritative implementation per trading function.
- Short-lived, documented compatibility bridges only.
- Safe, incremental removal with regression evidence—never bulk deletion in active runtime during unrelated work.

## Mandatory component migration lifecycle

Every component migration must complete all steps in order. Skipping a step blocks “fully migrated” status.

1. **Dependency inventory** — List importers (static search + known dynamic paths). Record in inventory.
2. **Existing behavior verification** — Run legacy regressions against functional reference `599d08ef` and V2 candidate; capture results in checkpoint.
3. **Component isolation or extraction** — Move pure logic to `src/hlm/`; no I/O in strategy calculators.
4. **Independent contract and unit tests** — `tests/hlm_v2/` coverage for the modular surface; equivalence vs legacy where applicable.
5. **Controlled integration** — Optional thin bridge in legacy module; `PYTHONPATH` / path bootstrap only when required and documented.
6. **Legacy caller migration** — Switch importers to `hlm.*` APIs where phase permits (may trail extraction).
7. **Obsolete code identification** — Mark lines/modules in inventory as `duplicate_body` or `bridge_only`.
8. **Safe removal of retired implementations** — Delete legacy **body** only after zero callers and operator-approved phase; keep tests green.
9. **Full regression verification** — Mandatory gates + architecture tests; compare metrics before/after.
10. **Documentation and recovery checkpoint** — Update README, migration map, inventory retirement commit SHA; push recovery tag.

A component remains **in progress** until step 8 eliminates unnecessary duplicate bodies and step 10 is recorded.

## Compatibility wrappers

### Allowed (temporary)

- Legacy module that **only** adapts types and re-exports modular functions (no duplicate formulas).
- `sys.path` bootstrap limited to locating `src/hlm` when production `PYTHONPATH` has not yet been updated—must have a retirement row.

### Retirement criteria (all required)

| Criterion | Evidence |
|-----------|----------|
| Zero production and test imports of the legacy module path | `rg` / inventory caller column empty |
| Modular API stable and documented | Component `README.md` public interface |
| Regression parity | Listed tests pass on V2 worktree |
| Operator-approved phase in `MIGRATION_MAP.md` | Phase note or PR approval |
| Checkpoint + tag pushed | `hedge_line_manager_v1/reports/recovery_checkpoints/...` |

After retirement, remove the wrapper file or reduce it to a deprecated import shim for **one** release only if external tooling still references the path—then remove the shim in the following phase.

## What must not be deleted without explicit operator approval

- Files on the integration branch still serving production `:3000` until byte-deploy of V2 is authorized.
- Pool load path modules (frozen baseline tag).
- Recovery checkpoint archives under `hedge_line_manager_v1/reports/recovery_checkpoints/`.
- Tests (including regressions that fail—fix or quarantine with documented cause, do not delete to reduce count).
- Git worktrees and remote branches.

## Historical and diagnostic artifacts

| Location | Treatment |
|----------|-----------|
| `hedge_line_manager_v1/reports/recovery_checkpoints/` | Permanent archive; may copy, never require for runtime imports |
| `reports/hlm_v2/` | V2 metrics and verification summaries |
| Scratch scripts in `hedge_line_manager_v1/tools/` | Inventory row or move to checkpoint bundle |

## Phase 1b.1 note (dynamic break-even)

`hlm_combined_be_v1.py` is a **bridge** delegating to `src/hlm/strategy/break_even/`. Retirement is blocked until callers import `hlm.strategy.break_even` directly and production `PYTHONPATH` includes `src` (or equivalent packaging). See inventory row `LEG-001`.

## Metrics and honesty

See [CODE_HYGIENE.md#architecture-metrics-per-migration](CODE_HYGIENE.md#architecture-metrics-per-migration). Improving mutual-import counts is welcome; **lowering** test scope or baselines without documentation is not.