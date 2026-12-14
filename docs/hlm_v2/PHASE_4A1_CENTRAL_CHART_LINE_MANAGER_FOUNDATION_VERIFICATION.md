# Phase 4a.1 — Central Chart Line Manager Foundation

**Verdict:** `HLM_MODULAR_V2_PHASE4A1_CENTRAL_CHART_LINE_MANAGER_FOUNDATION_DEV_VERIFIED`

## Objective

One central typed Chart Line Manager foundation for LONG and SHORT primary: identity, lifecycle metadata, revision/scope gates, operator vs exchange price separation, and stable `order_map` bindings — without a new chart engine or competing store.

## Delivered (V2)

| Area | Location |
|------|----------|
| Line kinds + hedge_action parity | `src/hlm/chart/constants.py` |
| Typed records + scope | `src/hlm/chart/models.py` |
| Mirrored contracts | `src/hlm/chart/contracts.py` |
| Preview revision + scope blockers | `src/hlm/chart/revision.py` |
| Operator price authority | `src/hlm/chart/price_authority.py` |
| Preview/session projection | `src/hlm/chart/preview_projection.py` |
| Foundation compose + CHART logs | `src/hlm/chart/foundation.py` |
| Ownership doc | `CHART_LINE_MANAGER_INTERFACE_OWNERSHIP.md` |

Architecture: `chart` layer rank `49` in `src/hlm/architecture/policy.py`.

## Line ownership summary

- **Canonical identity:** `live_line_ref` + `hedge_action` + `ChartLineKind` + session scope (`symbol`, `live_setup_id`, `trade_generation`, `primary_side`).
- **Revision model:** monotonic preview `revision`; `expected_preview_revision` rejects stale (`preview_revision_stale`) and ahead (`preview_revision_ahead`) updates.
- **Operator vs calculated:** `OPERATOR_EDITABLE_HEDGE_ACTIONS` vs `CALCULATED_LINE_IDENTIFIERS` (Initial TP, Dynamic BE).
- **Order identity:** `order_map[live_line_ref]` binding preserved across operator price amendments on the same ref (foundation tests).

## Competing writers (unchanged — documented)

Legacy still mutates preview/session; V2 is read-only compose:

1. `hlm_live_preview_line_lifecycle_v1` — chart-driven line CRUD
2. `hlm_live_preview_strategy_editable_v1` — editable strategy lines
3. `hlm_live_preview_sync_v1` — session writes from preview path
4. `hlm_live_real_chart_sync_v1` — submit/cancel; may remove `action_lines` rows
5. `hlm_live_real_chart_order_adapter_v1` — `order_map` + pending identity
6. `order_plan` / coordinator plan rows — chart sync eligibility

## TG25 / baseline evidence

- Baseline fixture: `dashboard/research_charts/tests/fixtures/hlm_canonical_setup_isolation_v1/preview_deploy_rev216.json` (rev 216, three lines, raw/exchange price parity on hedge open).
- TG25-shaped test: `trade_generation=25` scope with empty `order_map` — verifies compose accepts aligned scope; **no** modification of TG25 runtime artifacts and **no** unproven RCA.

Compare frozen baseline `599d08ef` — chart line math/rounding remains in legacy prepare/sync; foundation preserves string prices from preview rows.

## Checkpoints

Verified on origin (pre-3e.4 implementation recovery):

- `recovery-pre-hlm-v2-phase3e4-trading-manager-safety-closure-20261214T1005Z` → `e8b6d830`

Pre-4a.1 implementation recovery (this phase):

- `recovery-pre-hlm-v2-phase4a1-central-chart-line-manager-foundation-20261214T0933Z` → `dbfa6e83`

## Tests

- `tests/hlm_v2/test_central_chart_line_manager_foundation.py` (mirrored LONG/SHORT contracts, revision, scope, order_map stability, fixture, TG25-shaped inspection)
- Full V2 suite: **511 passed**
- Mandatory legacy gates: **HLM_V2_MANDATORY_LEGACY_REGRESSION_GATES_PASS**

## Remaining migration requirements

1. Thin write port delegating to legacy lifecycle/sync (single mutation owner) — Phase 4a.2+.
2. Wire foundation compose into isolated harness / preview ingress (no production chart pools).
3. Retire duplicate price writes once chart sync routes through central manager (`LEG-030` / `LEG-008` in retirement inventory).
4. Trading manager + chart dispatch integration (explicit later phase; SHORT REAL still blocked).
5. Preserve DL006 full-close and BE cancel-replace as legacy-only until separately mapped.

**STOP** — Phase 4a.1 foundation complete; no browser integration or dispatch in this commit.