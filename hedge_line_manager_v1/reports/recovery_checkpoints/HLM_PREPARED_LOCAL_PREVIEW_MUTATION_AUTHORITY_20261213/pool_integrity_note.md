# Pool integrity — PLMA candidate vs `bac86f2a`

- **Frozen baseline tag:** `stable-pool-runtime-browser-verified-20261202` (unchanged; no pool load path edits).
- **No diff** vs `bac86f2a` for `dashboard/static/js/research/mc_load_diag_v1.js` or `research/pool_recovery_p5e/**`.
- **`research_charts.js` hunks only** (line anchors): `ASSET_V` cache token (~478); remove `_hlmLivePreviewDragChainByKey` + PLMA drag dispatch (~4369–4564); prepared live drag bridge (~11801–11890); E2E minimal-host gate (~17304–17342). **No** edits to pool refresh, Exact Origin, historical pipelines, viewport, scanner-pools, live-micro-lld, mc_load phases, or server concurrency.