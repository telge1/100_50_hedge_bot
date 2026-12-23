# HLM_V2_TG57 — minimal WS early-tick session persist (QA_PENDING)

**Status:** `TG57_MINIMAL_CORRECTION_QA_PENDING`  
**Protocols:** Global V1.0.2 · HLM Master V5 · CONTROLLED · APPROVED_MINIMAL_CORRECTION  
**Baseline / pre-change recovery:** `5e6ac3d14cf3e72fe4bfb35483a21b645ec96339` · tag `HLM_V2_LONG_TG56_BE_EXIT_PRICE_AUTHORITY_DEV_VERIFIED_20261223`  
**RCA:** `TG57_SHORT_SL_ROOT_CAUSE_CONFIRMED` (stale whole-document persist @ WS ingest early tick ~511)  
**Worktree:** `/home/telgenbuescher/projects/hlm-v2-tg57-minimal-session-persist-wt-20261223`  
**Branch:** `dev/hlm-v2-tg57-minimal-session-persist-20261223`

## Runtime change (1 file)

| File | Δ | SHA256 (candidate) |
|------|---|---------------------|
| `dashboard/research_charts/hlm_live_real_worker_bridge_v1.py` | +84 / −3 | `85a8f68411d97e3b3470ebf39468506160713f3ebb319eb9a4643255fb06d2bb` |

**Mechanism:** Replace `persist_real_session_patch(..., sess_doc)` after WS ingest with `_persist_ws_ingest_session_delta`: load current disk → replay owned WS order rows → field patch over `_WS_INGEST_SESSION_OWNED_KEYS` (P1HFG worker keys + `order_authority` + `exit_legs`).

## Field ownership (WS early tick)

| Key group | Legitimate WS-ingest mutations |
|-----------|--------------------------------|
| P1HFG worker keys | lifecycle, accounting pending, order_map (fills), position authority, … (unchanged TG56 set) |
| `order_authority` | WS order lifecycle evidence (`by_order_id`, `last_ws_updated_ms`) |
| `exit_legs` | Native exit bind / owned native order price evidence |

Operator fields (`manual_exit_overrides`, `manual_exit_override_meta`, …) are **not** in the patch set; baseline is **fresh disk** at persist time.

## Tests (local)

- `test_hlm_tg57_minimal_correction_v1.py` — TG59 baseline repro, Short SL / Long TP, both amend sequences, order_map WS evidence, replay sanity
- `test_hlm_tg56_minimal_correction_v1.py` — PASS
- `test_hlm_ui2a_exit_legs_persistence_v1.py` — PASS
- `test_hlm_tg53_worker_startup_authority_lifetime_v1.py` — PASS
- `test_hlm_tg34_be_partial_tp_drag_monitor_v1.py` — PASS

**Batch:** 30 + TG34 (see pytest log in assignment evidence). No commit per assignment.

## Remaining whole-document persist audit (`hlm_live_real_worker_bridge_v1.py`)

| Site | Shape | TG57-style interleave repro | Action |
|------|--------|----------------------------|--------|
| **~511** (early WS) | ~~whole `sess_doc`~~ → field delta | **Confirmed** (Short SL / LT) | **Fixed TG57** |
| **~979** | `dict(sess_doc)` post-fill / applied exec | Not independently reproduced for operator override loss in this assignment | **Unchanged** — intentional override clear on fill when flag set |
| **~1931** | whole `sess_doc` on full-trade closure | Not reproduced in TG57 harness | **Unchanged** — separate approval |
| **~1506** | P1HFG field patch (TG56) | N/A | Preserved |
| **~944 / ~1138 / ~2016** | scoped patches | N/A | Preserved |

**Theoretical residual:** Post-fill whole-doc (~979) and closure whole-doc (~1931) may still race concurrent operator edits; not proven in TG57 RCA — report before any production deploy bundle.

## Restrictions observed

No production deploy · no commit · no frontend · no SHORT PRIMARY · no new guards/locks.