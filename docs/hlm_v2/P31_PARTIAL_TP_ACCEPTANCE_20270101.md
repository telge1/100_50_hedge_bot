## P31.9A — Partial TP functional acceptance

- Date UTC: 2027-01-01T14:19:18Z.
- GLOBAL protocol: V1.0.7.
- HLM protocol: V5.9.
- Mode: CONTROLLED / MANUAL_CLI / DOCUMENTATION_ONLY.
- Operator functional acceptance: granted.
- Scope: independent partial TP order binding and amendment.
- Acceptance status: PARTIAL_TP_OPERATOR_ACCEPTED.
- REAL test symbol: DOGEUSDT.
- REAL test generation: 161.
- Primary strategy direction: SHORT.
- Primary SHORT quantity: 400 DOGE.
- LONG hedge quantity: 200 DOGE.
- Both partial TP orders: Sell / positionIdx=1.
- Both partial TP quantities: 100 DOGE.
- Primary order ID: 5b105fb8-fae0-4563-b06e-7a9c87250496.
- Secondary order ID: c0f457a9-a440-4e0a-8a37-0a75070c6611.
- Independent confirmed amendments: 6/6.
- Final primary trigger: 0.04670.
- Final secondary trigger: 0.04685.
- Both partial TP orders ended Deactivated.
- Neither partial TP order executed.
- Operator reported one incorrectly placed manual TP line.
- Exact attribution of that line remains unverified.
- Final exchange position quantities: LONG 0 / SHORT 0.
- Session retirement: confirmed by supplied audit.
- Following trade generation: 162.
- Following state: S0_IDLE.
- Following pending intent: none.
- Following order map: empty.
- Following active symbol registry: empty.

### Technical verification

- Technical QA: 116 targeted checks passed.
- Existing regression suite: 18/20.
- Two baseline failures unchanged.
- No additional application source changes.
- Independent external verification remains pending.
- Post-correction LONG REAL acceptance not newly established.
- Complete pending intent history not independently established.

### Accounting limitation

- Historical accounting incomplete: true.
- Exchange flat ledger residual archived: true.
- Terminal outcome: position_flat_externally.
- Historical LONG ledger residual: 200 DOGE.
- Historical SHORT ledger residual: 400 DOGE.
- Separate matching TG161 archive JSON not found.
- Historical residual evidence retained in session state.
- Complete accounting reconciliation not established.
- Root cause of missing accounting entries remains open.
- No accounting correction authorized in this checkpoint.

### Additional observations

- Slow dashboard requests and rate limits observed.
- Hedge trigger amendment rollback observed.
- No performance optimization performed.
- No claim of unrestricted trading-system acceptance.

### Source and recovery authority

- Canonical branch: hlm-v2.
- Canonical HEAD: 46825f1f9b30b2e0727204eea9c79bc0ff81683f.
- Installed source: dashboard/research_charts/hlm_live_partial_tp_bind_v1.py.
- Installed SHA256: b2a90459ac923d2dc4364af6f4ea8afafeacc0d78826c38d721023d714468c9d.
- Original SHA256: e5777ca2bede190135f7a6ab6009e8474df9654f890ea0fa540828850d74a82a.
- Recovery commit: f8a60dd68ff3876bdbaaa9d3e3a85c743f1b3f49.
- Recovery branch: dev/hlm-partial-tp-diagnostics-20270101.
- Existing recovery tag: HLM_PARTIAL_TP_DIRECTION_QA_PENDING_20270101.
- Previous recovery publication: verified.
- Previous remote register synchronization: verified.
- Previous register commit: 8abb525865faadfd64661e2b3f34c917af8a37dd.
- Reactivation recovery: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/real-reactivation-9DmbmHat.
- Deployment recovery: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/protected-deployment-HgsR0zng.
- Original source retained in deployment recovery.
- Final acceptance recovery: /home/telgenbuescher/backups/hlm-p31-direction-06MLfGDj/final-acceptance-jHkLKGDG.
- Restoration requires separate operator authorization.
- Final acceptance publication: pending.

### Runtime

- REAL mode remains active.
- Coordinator enforcement remains active.
- Dashboard health: PASS.
- Dashboard PID: 2957934.
- Collector continuity: PASS.
- Service restart: none.
- Exchange write requests from this task: none.
- Trading state changes from this task: none.
- Further REAL operation remains under operator control.
