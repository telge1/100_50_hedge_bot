# Known remaining issues (documented only — freeze task)

**Do not fix under the frozen baseline task.** Track for a future isolated correction.

## 1. Post-create chart drag vs immediate Bybit amend latency

**Operator report:** Immediately after order creation, chart order lines can be moved while the corresponding Bybit order is not amended right away; native amendments appear to become effective only after a delay.

**Read-only audit hint (tg15):** Multiple `real_hedge_stop_amend_drag` / `execution_timing` rows show large `serialized_setup_lock_wait_ms` (e.g. multi-second to ~2.8M ms recorded in one drag path) before amend completes — consistent with **delayed** exchange amend under load, not absent amend logic.

**Status:** OPEN — investigation/fix deferred.

## 2. Initial TP overlay visibility after dynamic BE ownership

**Design intent (code @ `0bc51292`, read-only):**

- `append_real_be_exit_overlays`: when `dynamic_exits_armed`, publishes combined BE + dynamic `long_tp` / `short_sl` overlays; replaces prior `long_tp`/`short_sl` overlay kinds.
- `build_initial_long_tp_chart_binding`: when `dynamic_exits_armed`, sets `suppress_canonical_long_tp_overlay: true`, `initial_tp_ownership_retired`, `blue_line_exchange_draggable: false`.

**Operator question:** Whether the **blue initial TP chart line** remains visible after dynamic BE transfer.

**Status:** OPEN — operator visual state may still show chart hline while canonical overlay defers to dynamic exits; **not re-tested or changed** in this freeze.

## 3. Prior validation caveats (still true, not operator-blockers)

- Backend mock lifecycle used simultaneous WS exits for terminal flat (not personal REAL proof of sequential DL007).
- Mock tests may log Bybit network-guard errors on unpatched `fetch_*_direct` (non-fatal in tests).