# HLM V1 — Private WS epoch-scoped heartbeat fix (2026-12-12)

**Acceptance:** `HLM_V1_PRIVATE_WS_EPOCH_SCOPED_HEARTBEAT_FIX_VERIFIED`  
**Commit:** `f1a8f86bcd5a427f7b6b634a9cc52a7c4910f52a`  
**Branch:** `feature/hlm-unified-direction-integration-v1`

## Defect

Recv idle timeout (8s) compared persisted `last_ping_at` / `last_pong_at` across epochs, closing healthy connections before the first current-epoch application ping (20s).

## Correction

- Per-connection `_EpochHeartbeatState` with monotonic outstanding-ping deadline.
- Idle recv timeout does **not** fail heartbeat; only expired outstanding ping on current connection.
- Documented Bybit `op:pong` + `retCode:0`; legacy variants preserved.
- `heartbeat_evidence_epoch` scoped READY; stale timestamps cleared on new epoch.
- `ensure_private_ws` exposes `ready` / `overall` / `ensure_accepted` distinctly.

## Tags

| Tag | SHA |
|-----|-----|
| `recovery-pre-hlm-private-ws-epoch-heartbeat-20261212T1100Z` | `4f3576ea` |
| `HLM_V1_PRIVATE_WS_EPOCH_SCOPED_HEARTBEAT_FIX_VERIFIED` | `f1a8f86b` |
| `recovery-hlm-private-ws-epoch-heartbeat-verified-20261212T1110Z` | `f1a8f86b` |

## Production deploy delta (runtime)

| File | SHA256 |
|------|--------|
| `dashboard/research_charts/hlm_worker_ws_v1.py` | `63529fbb53ed63655c0cc7f61bdc025b16c0f4ced404f67b89807867846a5095` |
| `dashboard/research_charts/hlm_private_ws_readiness_v1.py` | `3e951f08b468c15ea573f28e2467dc8751bd48e1f220e9c4e0f2cb2a750b9d61` |
| `dashboard/research_charts/hlm_private_ws_service_v1.py` | `065746b3f1105605e4655873135382f89956338b5bbcbaa21d8effcab1e74db2` |

## Tests (19)

- `test_hlm_private_ws_epoch_scoped_heartbeat_incident_v1.py` (7)
- `test_hlm_private_ws_disarmed_connection_independence_v1.py` (1)
- `test_hlm_p6_ws1_central_private_ws_foundation_v1.py` (11)

No production deploy in this change set.