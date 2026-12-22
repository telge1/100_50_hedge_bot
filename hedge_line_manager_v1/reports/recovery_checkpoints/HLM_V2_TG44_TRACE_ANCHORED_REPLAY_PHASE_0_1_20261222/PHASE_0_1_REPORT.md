# TG44 Trace-Anchored Replay — Phase 0/1 Report

**Status:** `TG44_REPLAY_PHASE_0_1_QA_PENDING`  
**Protocols:** Global Master Development Protocol V1.0.2 · HLM Master Operating Protocol V5 · CONTROLLED  
**Assignment:** `HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_0_1`  
**Baseline functional SHA:** `e6848ed0f75c83f2facbb52f82b38e4c22b80bb2`  
**Git docs HEAD:** `167b37c1920caaa5c37a4bfc4f8de23ff3ec20a8`

## Phase 0 — Evidence freeze

**Tool:** `hedge_line_manager_v1/tools/hlm_tg44_evidence_freeze_v1.py`

**Refresh command (harvest from live logs — not used by pytest):**

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev
python3 hedge_line_manager_v1/tools/hlm_tg44_evidence_freeze_v1.py \
  --source-root "$(pwd)" \
  --out-dir hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_0_1_20261222
```

**Checkpoint:** `hedge_line_manager_v1/reports/recovery_checkpoints/HLM_V2_TG44_TRACE_ANCHORED_REPLAY_PHASE_0_1_20261222/evidence/`

| Artifact | Role |
|----------|------|
| `EVIDENCE_MANIFEST.json` | Sources, SHA256, gaps, UNVERIFIED, performance reference (live-only) |
| `tg44_execution_trace_full.jsonl` | Full TG44 trace (incl. post-cutoff supplement) |
| `tg44_execution_trace_primary_cutoff.jsonl` | Through `2026-12-22T11:22:30Z` |
| `tg44_execution_trace_post_cutoff_supplement.jsonl` | Accounting-recovery continuation |
| `tg44_ws_execution_ingress_sequence.json` | Ordered unique WS execution ingress (6 rows) |
| `tg44_ws_replay_messages.json` | fast/full WS payloads for replay driver |
| `tg44_accounting_apply_oracle.json` | Live trace `accounting_apply` (3 events) |
| `oracle_ist_observed_e6848ed0.json` | IST (reproduce defects) |
| `oracle_soll_regression_contract.json` | SOLL (post-fix targets) |
| Milestone snapshots | ledger, pre-flat session, terminal session, preview slim |

**Known EVIDENCE_GAP / UNVERIFIED (manifest):** partial create missing in trace; duplicate `exec_id` `58e3628f-*` with conflicting `order_id`/side.

## Phase 1 — Tests (isolated; checkpoint fixtures only)

**Module:** `dashboard/research_charts/tests/test_hlm_tg44_milestone_replay_phase1_v1.py`  
**Fixtures loader:** `dashboard/research_charts/tests/hlm_tg44_replay_fixtures_v1.py`

**Run:**

```bash
cd /home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard
PYTHONPATH=".:../src:.." pytest research_charts/tests/test_hlm_tg44_milestone_replay_phase1_v1.py -q
```

**Determinism flags (documented):** `HLM_COOPERATIVE_YIELD_ENABLED=0`, `HLM_WS_FAST_EXECUTION_ENABLED=0` — not production-parity wake/yield (Phase 2+ / separate variant).

## Test results (local execution)

12 passed (see pytest output at generation time).

## TG44 finding classification (Phase 0/1)

| Finding | Classification |
|---------|----------------|
| Ledger only 3 fills vs 6 WS ingress rows | **Reproduced** (evidence + terminal replay < ingress count; observed ledger manifest) |
| Duplicate exec_id conflicting order rows | **Reproduced** (manifest UNVERIFIED entry) |
| `order_amend_confirm_failed` partial | **Reproduced** (order lifecycle evidence) |
| Accounting recovery pending post-flat | **Reproduced** (terminal session milestone + IST oracle) |
| Partial overlay retirement live (TG44-05) | **Erst im Browser-Replay verifizierbar** (backend helper on milestone returns True; IST live false) |
| Stale BE projection | **Erst im Browser-Replay verifizierbar** |
| Queue/lock historical spikes (36s / 22.3s / …) | **Evidence captured** (`performance_reference_live_only`) — not replay performance |
| Full entry+hedge+partial sequential worker replay matching live oracle | **Nicht reproduziert** in MVP (minimal session seed; Phase 2 driver) |
| Status UI “OK” while recovery pending | **Erst im Browser-Replay verifizierbar** |

## Explicit non-goals (this assignment)

- No Phase 2–4 implementation
- No runtime / production changes
- No commit (QA_PENDING)
- No DEV_VERIFIED for unfixed functional defects