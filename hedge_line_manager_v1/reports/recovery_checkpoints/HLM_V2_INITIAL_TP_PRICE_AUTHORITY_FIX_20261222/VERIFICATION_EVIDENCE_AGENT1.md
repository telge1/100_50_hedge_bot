# Agent 1 verification — INITIAL_TP_PRICE_AUTHORITY_FIX (final rejected-amend / exit-state correction)

**Status:** `INITIAL_TP_PRICE_AUTHORITY_FIX_FINAL_CORRECTION_QA_PENDING` (no commit · no DEV_VERIFIED tag)  
**UTC:** 2026-12-22 · **CONTROLLED** · **ROOT CAUSE VERIFIED** · **Baseline:** `1ad59428` · **Branch:** `hlm-v2` @ canonical root

## Protocol

Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5**

## Agent 3 correction (addressed)

| Deviation | Correction |
|-----------|------------|
| **A** W4 from authority path | **Removed** — no `persist_confirmed_initial_long_tp_to_preview_and_chart` in exchange authority |
| **B** Chart/drawing coupling | Exchange path updates **preview.strategy** + **exit-state** only; **no** chart sync, revision bump, or `save_preview` |
| **C** Persist on equal price | **`already_aligned`** — zero preview saves, exit persists, revisions, chart writes when prices match |

Additional (Agent 3 point 5 — **final**):

- `_apply_exchange_leg_authority_to_preview`: `already_aligned` only when **preview** and **exit-state** both match confirmed exchange price.
- Preview aligned but exit drift → **exit-state-only** persist (`exit_state_only_alignment`); zero preview saves, revisions, chart writes.

- Generation binding matches `hlm_live_preview_drag_v1` stale-trade-generation rule (strict; not fail-open when both set).
- In-flight uses productive `build_exit_leg_record` + `rest_confirmed_trigger_price` (incl. `api_ack_only` retain) / `leg_is_exchange_confirmed` (no custom parallel guard API).
- Missing drawing: exchange path **ok=True** (no `no_drawing_id` / SYNC_STALE from authority).

## Pre-change recovery

`recovery-pre-initial-tp-price-authority-fix-1ad59428-20261222T0905Z` → `1ad59428` (origin verified).

## Implementation

Single file: `dashboard/research_charts/hlm_live_initial_long_tp_authority_v1.py`

Tests: `dashboard/research_charts/tests/test_hlm_initial_tp_price_authority_fix_v1.py` (lifecycle fixtures + `build_exit_leg_record`).

## Test evidence

```bash
export PYTHONPATH="src:$PWD/dashboard:$PWD" HLM_FORBID_LIVE_EXCHANGE_WRITES=1 HLM_TEST_ALLOW_EXCHANGE_MOCK=1
python3 -m pytest dashboard/research_charts/tests/test_hlm_initial_tp_price_authority_fix_v1.py -q
# 13 passed (incl. exit-state-only alignment TG42-class drift)
```

Mandatory LONG regression section 1 (+ TG22):

```text
127 passed, 2 failed (unchanged baseline — BE overlay integration)
```

See `BASELINE_REGRESSION_NOTES.md`.

## Production

No deploy · no commit · no exchange writes.

## Agent 3 rest defect (rejected amend) — already implemented

**Repro state:** exchange/preview `0.04732`, exit-state `0.04760` (stale rejected amend).

| Phase | `_apply_exchange_leg_authority_to_preview` |
|-------|------------------------------------------|
| **Before fix** | `already_aligned` when preview matched exchange only → exit `0.04760` retained |
| **After fix** | `exit_state_only_alignment`: one `persist_initial_long_tp` to `0.04732`; `preview_updated=False`; repeat poll `already_aligned`; 0 preview saves |

**Regression:** `test_exit_state_only_corrected_when_preview_matches_exchange_leg` (lines 149–178).

No additional code change in this assignment pass (verified present).

## Scoped uncommitted diff

- `dashboard/research_charts/hlm_live_initial_long_tp_authority_v1.py` (+186 lines vs `1ad59428`)
- `dashboard/research_charts/tests/test_hlm_initial_tp_price_authority_fix_v1.py` (new, 13 tests)

**PERFORMANCE_P1:** separate branch; not part of this candidate.

## Agent 3 independent reverification

Confirm exit-state gate + A/B/C; 13/13 authority tests; LONG battery 127 pass / 2 documented baseline fails (BE overlay).