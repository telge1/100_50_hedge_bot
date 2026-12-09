/**
 * Passive fetch audit for REAL-start independence acceptance (no SIM / prepare harness calls).
 */
(function (g) {
  g.__HLM_E2E_NET_AUDIT = g.__HLM_E2E_NET_AUDIT || [];
  if (g.__HLM_E2E_NET_AUDIT_HOOKED) return;
  g.__HLM_E2E_NET_AUDIT_HOOKED = true;
  const orig = g.fetch;
  if (typeof orig !== "function") return;
  g.fetch = function (input, init) {
    try {
      const url = typeof input === "string" ? input : input && input.url;
      if (url && String(url).indexOf("/api/research/hlm/") >= 0) {
        let body = init && init.body;
        if (typeof body === "string") {
          try {
            body = JSON.parse(body);
          } catch (e) {
            /* keep string */
          }
        }
        g.__HLM_E2E_NET_AUDIT.push({
          url: String(url),
          method: (init && init.method) || "GET",
          body: body,
          t: Date.now(),
        });
      }
    } catch (e) {
      /* ignore audit errors */
    }
    return orig.apply(this, arguments);
  };
})(typeof window !== "undefined" ? window : globalThis);