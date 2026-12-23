# TG58 — BE lifecycle session field ownership audit

Read-only audit vs TG57 owned-key tuples (`_P1HFG_WORKER_OWNED_SESSION_KEYS`, `_WS_INGEST_SESSION_OWNED_KEYS`, `_CLOSURE_SESSION_OWNED_KEYS`). **No additional runtime changes recommended.**

## Fields written by REAL BE exit lifecycle (`hlm_live_real_exit_lifecycle_v1.py`)

| Field | Writer | In P1HFG / WS / closure owned sets (post-TG58) | Persist path today |
|-------|--------|-----------------------------------------------|-------------------|
| `dynamic_exits_armed` | `arm_dynamic_exits_on_session` | **Yes** (TG58) | Post-fill / WS-ingest / closure owned-diff |
| `manual_exit_overrides` | `bind_manual_override_meta`, `clear_manual_overrides_on_confirmed_fill` | **No** (intentional) | Operator/session API persist; post-fill `SESSION_PATCH_UNSET`; closure owned-diff UNSET |
| `manual_exit_override_meta` | same | **No** | same |
| `exit_legs` | `bind_manual_override_meta` (drag mirror), planner/sync via bridge | **Closure only** (+ dedicated `_persist_exit_legs_and_applied_revision`) | Exit-leg persist helper each BE sync tick; closure diff |
| `applied_exit_revision` | exit sync completion | **Closure only** (+ dedicated helper) | `_persist_exit_legs_and_applied_revision` |

## Related bridge persistence (not lifecycle direct)

| Field | Notes |
|-------|--------|
| `exit_legs` | Not in P1HFG tuple by design (TG57); persisted via `_persist_exit_legs_and_applied_revision` — **not an omission** for phase flag RCA. |
| `applied_exit_revision` | Same dedicated helper — **not an omission**. |

## Exit state file (`hlm_exit_state_v1`)

`arm_dynamic_exits` updates on-disk exit state when present — orthogonal to session `dynamic_exits_armed`; overlay gate uses **session** flag per RCA.

## Omissions found

| Field | Status |
|-------|--------|
| `dynamic_exits_armed` | **Was omitted** — TG58 correction |
| Others in BE lifecycle table | **Accounted** via non-P1HFG paths by design |

## Fields not mutated by BE lifecycle (no action)

`position_authority`, `order_map`, `confirmed_position_snapshot`, `hedge_lifecycle_p1hfg`, etc. already listed in P1HFG where worker-owned.