/**
 * HLM execution trace client (passive). Mode via HLM_EXECUTION_TRACE_MODE on server.
 */
(function (global) {
  "use strict";

  const MODE = { OFF: "OFF", STANDARD: "STANDARD", NORMAL: "NORMAL", DEBUG: "DEBUG", FULL: "FULL" };
  let traceMode = MODE.OFF;
  let traceId = "";
  let flushTimer = null;
  const pending = [];
  const dragBuffers = {};
  const MAX_PENDING = 400;
  let dropped = 0;
  const _dedupFp = {};
  const _busyOps = {};

  function dashUrl(path) {
    const p = typeof global.DASH_URL_PREFIX === "string" ? global.DASH_URL_PREFIX : "";
    return path.charAt(0) === "/" && p ? p + path : path;
  }

  function wallClockMs() {
    return Date.now();
  }

  function monotonicMs() {
    return typeof performance !== "undefined" && performance.now ? performance.now() : Date.now();
  }

  /** @deprecated historical alias: was Date.now() mislabeled as mono. Prefer wallClockMs. */
  function monoMs() {
    return wallClockMs();
  }

  function nowMs() {
    return monotonicMs();
  }

  function ensureTraceId() {
    if (traceId) return traceId;
    try {
      const k = "hlm_execution_trace_id";
      const existing = sessionStorage.getItem(k);
      if (existing) {
        traceId = existing;
        return traceId;
      }
      traceId = "hlm-tr-" + Math.random().toString(16).slice(2) + Date.now().toString(16);
      sessionStorage.setItem(k, traceId);
    } catch (e) {
      traceId = "hlm-tr-" + Date.now();
    }
    return traceId;
  }

  function isActive() {
    return traceMode !== MODE.OFF;
  }

  function isFull() {
    return traceMode === MODE.FULL;
  }

  function focusSymbol() {
    if (typeof global.__researchHlmFocusSymbol === "function") {
      return String(global.__researchHlmFocusSymbol() || "").toUpperCase();
    }
    const el = document.getElementById("researchSymbol");
    return el && el.value ? String(el.value).toUpperCase() : "";
  }

  function focusSetupId() {
    const prev = global.__HLM_LIVE_LAST_PREVIEW || global.__HLM_LIVE_LAST_VALIDATION;
    if (prev && prev.live_setup_id) return String(prev.live_setup_id);
    return "";
  }

  function enqueue(ev) {
    if (!isActive()) return;
    if (pending.length >= MAX_PENDING) {
      dropped += 1;
      return;
    }
    pending.push(ev);
    scheduleFlush();
  }

  function scheduleFlush() {
    if (flushTimer) return;
    flushTimer = setTimeout(flush, 400);
  }

  async function flush() {
    flushTimer = null;
    if (!pending.length || !isActive()) return;
    const batch = pending.splice(0, 120);
    const body = {
      trace_id: ensureTraceId(),
      symbol: focusSymbol(),
      live_setup_id: focusSetupId(),
      dropped_client_overflow: dropped,
      events: batch,
    };
    try {
      await fetch(dashUrl("/api/research/hlm/execution-trace/ingest"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        keepalive: true,
      });
    } catch (e) {
      /* best-effort */
    }
  }

  function emit(stage, eventType, payload, parentEventId) {
    enqueue({
      stage: stage,
      event_type: eventType,
      parent_event_id: parentEventId || null,
      trace_id: ensureTraceId(),
      symbol: focusSymbol(),
      live_setup_id: focusSetupId(),
      client_wall_ms: wallClockMs(),
      client_monotonic_ms: monotonicMs(),
      client_mono_ms: wallClockMs(),
      client_perf_ms: monotonicMs(),
      client_clock_domains: {
        client_wall_ms: "Date.now wall-clock UTC ms",
        client_monotonic_ms: "performance.now local monotonic ms",
        client_mono_ms: "compat: Date.now wall-clock, not monotonic",
        client_perf_ms: "compat: performance.now monotonic",
      },
      payload: payload || {},
    });
  }

  function emitDedup(dedupKey, stage, eventType, payload, fingerprint) {
    if (!isActive()) return;
    const key = String(dedupKey || eventType);
    const fp =
      fingerprint != null
        ? String(fingerprint)
        : JSON.stringify(payload || {}).slice(0, 512);
    if (_dedupFp[key] === fp) return;
    _dedupFp[key] = fp;
    emit(stage, eventType, payload || {});
  }

  function busyTransition(phase, op, detail) {
    if (!isActive()) return;
    const name = String(op || "sync");
    const t = monotonicMs();
    if (phase === "set") {
      _busyOps[name] = Object.assign({ started_ms: t, started_clock: "performance.now" }, detail || {});
      emit("sync", "hlm_busy_set", Object.assign({ operation: name, started_ms: t, clock_domain: "performance.now" }, detail || {}));
      return;
    }
    const started = _busyOps[name];
    const elapsed = started && started.started_ms != null ? t - started.started_ms : null;
    emit(
      "sync",
      phase === "timeout" ? "hlm_busy_timeout" : "hlm_busy_cleared",
      Object.assign(
        {
          operation: name,
          cleared_ms: t,
          elapsed_ms: elapsed,
          pending_operations: Object.keys(_busyOps).filter(function (k) {
            return k !== name;
          }),
        },
        detail || {}
      )
    );
    delete _busyOps[name];
  }

  function operatorAction(action, detail) {
    emit("chart", "operator_action", { action: action, detail: detail || {} });
  }

  function apiRequest(url, method, payload) {
    const ev = emit("frontend_api", "api_request", {
      url: url,
      method: method,
      payload: payload,
    });
    return ev;
  }

  function apiResponse(parentHint, url, status, body, wallMs) {
    emit("frontend_api", "api_response", {
      url: url,
      http_status: status,
      body: body,
      client_duration_ms: wallMs,
      wall_ms: wallMs,
      clock_domain: "performance.now",
      note: "client_duration_ms is local processing plus network; not exchange matching latency",
      optimistic_vs_confirmed: body && body.confirmed_price != null ? {
        requested: body.requested_price,
        confirmed: body.confirmed_price,
      } : undefined,
    }, parentHint);
  }

  function dragStart(key, meta) {
    dragBuffers[key] = {
      started_ms: monotonicMs(),
      moves: [],
      meta: meta || {},
    };
    if (isActive()) {
      emit("chart", "drag_start", Object.assign({ requested_local_price: (meta || {}).price }, meta || {}));
    }
  }

  function dragMove(key, price) {
    const buf = dragBuffers[key];
    if (!buf) return;
    const t = monotonicMs();
    if (buf.moves.length && t - buf.moves[buf.moves.length - 1].t < 50) return;
    buf.moves.push({ t: t, price: price, clock_domain: "performance.now" });
    if (buf.moves.length > 80) buf.moves.shift();
  }

  function dragRelease(key, detail) {
    const buf = dragBuffers[key] || { moves: [], meta: {} };
  const payload = Object.assign({}, buf.meta, detail || {}, {
      move_samples: buf.moves,
      requested_local_price: (detail || {}).price != null ? (detail || {}).price : (buf.meta || {}).price,
      duration_ms: buf.started_ms ? monotonicMs() - buf.started_ms : null,
      duration_clock_domain: "performance.now",
    });
    emit("chart", "drag_release", payload);
    emit("chart", "drag_payload_sent", payload);
    delete dragBuffers[key];
    flush();
  }

  async function loadConfig() {
    try {
      const res = await fetch(dashUrl("/api/research/hlm/execution-trace/config"), {
        credentials: "same-origin",
      });
      const body = await res.json();
      traceMode = String(body.mode || MODE.OFF).toUpperCase();
      if (body.trace_id) traceId = body.trace_id;
      else ensureTraceId();
    } catch (e) {
      traceMode = MODE.OFF;
    }
  }

  function wrapSendJson(original) {
    return async function tracedSendJson(url, method, payload) {
      if (!isActive()) return original(url, method, payload);
      const t0 = monotonicMs();
      apiRequest(url, method, payload);
      const out = await original(url, method, payload);
      const status = out && out.http_status != null ? out.http_status : 200;
      apiResponse(null, url, status, out, monotonicMs() - t0);
      if (isFull() && url.indexOf("/hlm/") !== -1) flush();
      return out;
    };
  }

  const api = {
    loadConfig: loadConfig,
    isActive: isActive,
    isFull: isFull,
    ensureTraceId: ensureTraceId,
    operatorAction: operatorAction,
    emit: emit,
    emitDedup: emitDedup,
    busyTransition: busyTransition,
    dragStart: dragStart,
    dragMove: dragMove,
    dragRelease: dragRelease,
    wrapSendJson: wrapSendJson,
    flush: flush,
    metrics: function () {
      return { pending: pending.length, dropped: dropped, mode: traceMode };
    },
  };

  global.HlmExecutionTrace = api;
  void loadConfig();
})(typeof window !== "undefined" ? window : globalThis);