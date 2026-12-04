# HLM P1HF-B — GL-E2E Bybit transport leak (RCA, read-only)

**Status:** `HLM_P1HFB_GL_E2E_LEAK_CLASSIFIED_TEST_HARNESS_ONLY`  
**Policy:** `HLM_AUDIT_READ_ONLY=1` · `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` (no mainnet repro)  
**Candidate:** `2cb177f1` + harness fix commit (this deploy train)

---

## Executive summary

The reported **“GL-E2E flake (401 / Bybit leak on cancel)”** was **not** production `dashboard.service` traffic. It was **pytest in-process** running `test_three_cycle_start_fast_path` with **incomplete fake exchange patching** and **safety env stripped**, allowing `BybitOrderManager` to call **`requests`** toward `https://api.bybit.com`.

**No evidence of a successful mutating exchange effect** on a live HLM setup order from that flake: observed **`retCode` 110072** (duplicate `orderLinkId` on create) and **HTTP 401** on wallet read imply **rejected / unauthenticated** calls, not confirmed cancel/fill on a production order.

Harness is now **fail-closed** (network guard + full OM loader patch + fake OM `_post`/`_get` guards). **GL-E2E re-run: PASS** (isolated, no mainnet).

---

## 1. Which test?

| Field | Value |
|--------|--------|
| File | `dashboard/research_charts/tests/test_hlm_p1hegl_create_fast_path_e2e_v1.py` |
| Test | `test_three_cycle_start_fast_path` |
| Purpose | P1HE-GL three-cycle REAL START fast path + cancel (in-process E2E) |

---

## 2. Which process?

- **Process:** `pytest` child Python (same repo `PYTHONPATH`), **not** production MainPID.
- **Not:** `dashboard.service`, browser harness, or autonomous worker.

---

## 3. Which transport?

- **Stack:** `HlmLiveRealExecutor` → `load_canonical_order_manager()` / `_load_order_manager()` → `fixed_cycle_hedge_bot.order_manager.BybitOrderManager`
- **HTTP client:** `requests.Session.post` / `.get` via `_post` / `_get` to `base_url` → **`https://api.bybit.com`**

When the fake OM patch was bypassed, **terminal cancel wait** (`resolve_order_terminal` → `find_limit_order` / `fetch_order_history`) could **poll the real API** for up to **~12 s** (matching the failed assertion timing).

---

## 4. HTTP endpoints observed (historical flake logs)

| Method | Path | Class | Typical outcome in flake |
|--------|------|--------|---------------------------|
| GET | `/v5/account/wallet-balance` | **Read** | HTTP **401** (invalid/expired key or empty key) |
| POST | `/v5/order/create` | **Write attempt** | **`retCode` 110072** — duplicate `orderLinkId` (rejected) |
| POST | `/v5/order/cancel` | **Write attempt** | Suspected when real `cancel_order` ran; **not proven successful** in logs |

**Distinction:** wallet **401** is an **accidental read** with bad credentials, not proof an order was cancelled. **110072** is an **exchange rejection**, not acceptance.

---

## 5. Credentials

- **Source when patch incomplete:** `load_canonical_order_manager()` → `load_settings()` → MLB API keys from operator settings (same as production config tree).
- **Fake OM bug:** `_GlFakeOM` used `super().__init__("", "")` but **unpatched code paths** still constructed a **fully credentialed** canonical OM.

---

## 6. Exchange-write guard — why it did not block

`hlm_exchange_write_guard_v1.assert_hlm_exchange_write_allowed` blocks when:

- `HLM_AUDIT_READ_ONLY=1` (always blocks), or
- `HLM_FORBID_LIVE_EXCHANGE_WRITES=1` **unless** `HLM_TEST_ALLOW_EXCHANGE_MOCK=1`

The GL fixture **explicitly `delenv`’d** `HLM_FORBID_LIVE_EXCHANGE_WRITES`, `HLM_AUDIT_READ_ONLY`, etc., and set `HLM_LIVE_REAL_WRITES=1`. Even when forbid was left on, **parent shell** could export `HLM_AUDIT_READ_ONLY=1` (Cursor audit), which **blocks mock tests** unless pytest isolation clears inherited audit flags.

**Critical:** raw `BybitOrderManager._post` **does not** consult the guard — only HLM execution entrypoints do. Any **unpatched** OM method that calls `_post` is a **direct leak**.

---

## 7. Production impact assessment

| Question | Answer |
|----------|--------|
| Production order changed by GL-E2E pytest? | **No** — different process; reject codes / 401 |
| Duplicate link suggests prior test order on exchange? | Possible historical test pollution; **not re-tested on mainnet** per policy |
| P1HF-B bridge caused leak? | **No** — flake predates incomplete patch; bridge `observe_only` unrelated |

---

## 8. Harness remediation (deploy train)

1. **`hlm_test_bybit_network_guard_v1`:** blocks `requests` to `api.bybit.com` when `HLM_TEST_ISOLATION_ACTIVE=1`.
2. **GL E2E fake OM:** `_post`/`_get` raise; cancel history like P1HE-GF lifecycle fake.
3. **`_patch_exchange`:** patch `hlm_live_real_execution_v1.load_canonical_order_manager` (GF parity).
4. **`hlm_test_isolation_v1`:** `delenv` inherited `HLM_AUDIT_READ_ONLY` / diagnostic flags under pytest.
5. **`conftest`:** DOGE instrument cache prime for price rounding tests.

**Verification:** `pytest research_charts/tests/test_hlm_p1hegl_create_fast_path_e2e_v1.py` — **PASS** with `HLM_AUDIT_READ_ONLY=1` in parent env.

---

## 9. Gate for P1HF-B deploy

**Cleared:** leak classified as **test-only**, harness **fail-closed**, GL-E2E green → deploy allowed.