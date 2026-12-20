# Final verification closure — epoch check vs persistence boundary (305cccc2)

**UTC:** 2026-12-20  
**Protocols:** Global Master Development Protocol **V1.0.2** · HLM Master Operating Protocol **V5** · **CONTROLLED — FINAL_VERIFICATION_CLOSURE**  
**Candidate SHA:** `305cccc2de84165716975d4e7dc9da93603fc3dd`  
**Productive code changes:** none (this document only)

## Evidence preservation (immutable)

| Artifact | Role | SHA / binding |
|----------|------|----------------|
| `VERIFICATION_EVIDENCE.txt` | Original integrated battery capture | **Unchanged** — HEAD `7125b2ae` (pre-functional evidence run) |
| `VERIFICATION_EVIDENCE_SUPPLEMENT_305cccc2_integrated_battery.txt` | Independent re-run @ exact candidate | HEAD **`305cccc2`** — `INTEGRATED_GATE_FAIL_FLAG=0` |
| Tag `HLM_V2_WS2_VARIANT_A_ENSURE_RETENTION_DEV_VERIFIED_20261220` | Dev verified pointer | **`305cccc2`** on `origin` (do not retag) |
| Tag `recovery-pre-hlm-ws2-variant-a-ensure-retention-20261220T0833Z` | Pre-change recovery | **`7125b2ae`** (immutable) |
| WS-1 / TG22 tags | Frozen lineage | unchanged |

## Synchronization boundary finding — **DEFECT (TOCTOU)**

**Question:** Do epoch validation and persistence occur under the **same** synchronization boundary?

**Answer: No.** A file lock on `save_worker_status` alone does **not** make the preceding epoch check race-safe.

### Causal chain

1. `mark_exchange_sync_complete` reads live epoch via `readiness_from_status()` → `load_worker_status()` **without** holding `hlm_worker.lock`.

2. It compares `live_epoch` to the caller’s `connection_epoch` and may build a patch including `exchange_synced` and `connection_epoch`.

3. It calls `patch_readiness(patch)`, which again calls `readiness_from_status()` **outside** the lock, merges `{**cur, **patch}` (caller patch **wins** on key collision), then calls `save_worker_status`.

4. `save_worker_status` acquires `fcntl.LOCK_EX`, re-reads disk, and deep-merges the **precomputed** `private_ws_readiness` object. It does **not** re-validate `connection_epoch` against the sync caller inside the critical section.

### Failure mode (stale REST sync can still corrupt newer epoch)

| Step | Actor | State |
|------|--------|--------|
| T0 | Live WS | `connection_epoch=6`, `exchange_synced=false` |
| T1 | Stale REST sync worker (epoch 5) | `readiness_from_status()` sees epoch 6 → would ignore if checked now |
| T2 | Stale worker | Read at T1 was epoch 5 (hypothetical ordering) OR stale path passes check at 5 then reconnect bumps to 6 before patch |
| T3 | Stale worker | `patch_readiness({connection_epoch:5, exchange_synced: True, ...})` |
| T4 | `save_worker_status` under lock | Deep-merge applies stale patch keys onto disk epoch 6 → **epoch regression** and/or **false `exchange_synced`** |

The WS-2 guard prevents applying sync when the **initial** read shows `live_epoch != connection_epoch`, but it does **not** close the window between that read and the locked write. The same pattern applies to `_epoch_matches_live_readiness` + `patch_readiness` for heartbeat paths (pre-existing).

### What the lock actually protects

`fcntl` on `save_worker_status` serializes **read–merge–write of `status.json`**. It does **not** bind earlier logic in `mark_exchange_sync_complete` or `patch_readiness` to that critical section.

### Tests vs production concurrency

`test_stale_rest_sync_ignored_when_connection_epoch_advanced` is single-threaded; it does not prove safety under concurrent reconnect + lagged REST sync.

## Closure verdict

| Gate | Result |
|------|--------|
| Supplemental evidence bound to `305cccc2` | **PASS** (see supplement file) |
| Original evidence + tags preserved | **PASS** |
| Epoch check + persistence same boundary | **FAIL** — defect documented above |
| Documentation-only checkpoint finalize / commit / push | **Not authorized** until defect remediated under separate approved plan |

**FINAL_VERIFICATION_CLOSURE: BLOCKED** (epoch persistence race). No productive code change in this assignment.

## Remediation (WS-2B — implemented post-`305cccc2`)

`mark_exchange_sync_complete` now uses `save_worker_status_under_lock` so epoch comparison and `private_ws_readiness` persistence share the existing `hlm_worker.lock` critical section. Regression: `test_concurrent_stale_rest_sync_cannot_set_exchange_synced_on_newer_epoch`.