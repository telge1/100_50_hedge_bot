# HLM V1 — Normal heartbeat READY flicker fix (2026-12-12)

**Parent functional:** `8f82131f` (cooperative yield compatibility)  
**Parent doc:** `34b93ce1`  
**Production:** MainPID `779586`, disarmed, not restarted

## Root cause

`record_epoch_heartbeat_ping_sent` set `heartbeat_ok: False` on every application ping. `_compute_overall` treated that flag as immediate heartbeat failure, so an otherwise healthy connection with current-epoch pong evidence (`heartbeat_evidence_epoch == connection_epoch`) flipped **READY → NOT_READY → READY** on each normal ping/pong cycle (`heartbeat_not_ok` blocker), including ~240 ms RTT production cases.

## Correction

- Separate **last successful current-epoch pong evidence** from **outstanding ping** + **monotonic pong deadline** (`heartbeat_pong_deadline_mono`).
- `record_epoch_heartbeat_ping_sent` records ping time and deadline only; does not clear epoch evidence.
- `heartbeat_is_valid` requires matching `heartbeat_evidence_epoch`, and allows an outstanding ping while `monotonic() < heartbeat_pong_deadline_mono`.
- Deadline expiry → invalid readiness (`record_epoch_heartbeat_pong_deadline_expired` from worker timeout paths).
- `_compute_overall` and `readiness_blockers` use `heartbeat_is_valid` (not a stale `heartbeat_ok` latch).
- Epoch / connection-instance guards on ping/pong record paths reject obsolete callbacks.
- Ping interval (20s), recv timeout (8s), and pong response deadline env unchanged.

## Runtime files

- `dashboard/research_charts/hlm_private_ws_readiness_v1.py`
- `dashboard/research_charts/hlm_worker_ws_v1.py`
- Tests: `test_hlm_private_ws_epoch_scoped_heartbeat_incident_v1.py`, `test_hlm_p6_ws1_central_private_ws_foundation_v1.py`

## Focused verification (24 tests)

| Case | Test |
|------|------|
| A — NOT_READY until first pong | `test_a_initial_connection_not_ready_until_first_valid_pong` |
| B — READY during pending pong | `test_b_established_ready_stays_ready_while_pong_pending` |
| C — pong maintains READY | `test_c_valid_pong_maintains_ready` |
| D — deadline → NOT_READY | `test_d_missing_pong_past_deadline_not_ready`, `test_f_missing_pong_triggers_not_ready` |
| E — obsolete epoch | `test_e_obsolete_epoch_ping_does_not_touch_readiness`, `test_c_stale_epoch_pong_*` |
| F — reconnect loop | `test_f_missing_pong_triggers_not_ready`, integration tests in p6 ws1 |

## Verdict

Ready for controlled production deploy when operator authorizes (not performed here).