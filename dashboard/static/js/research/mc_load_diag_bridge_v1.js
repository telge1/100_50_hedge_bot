/**
 * MC-LOAD-P1B — expose host __MC_LOAD_DIAG__ inside chart iframe DevTools context.
 */
(function (root) {
  "use strict";

  function resolveHostDiag() {
    try {
      if (root.parent && root.parent.__MC_LOAD_DIAG__) return root.parent.__MC_LOAD_DIAG__;
    } catch (e) { /* cross-origin */ }
    try {
      if (root.top && root.top.__MC_LOAD_DIAG__) return root.top.__MC_LOAD_DIAG__;
    } catch (e2) { /* cross-origin */ }
    return null;
  }

  if (root.__MC_LOAD_DIAG__ && root.__MC_LOAD_DIAG__.SCHEMA === "mc_load_p1_v1" && root.__MC_LOAD_DIAG__.start) {
    return;
  }

  function fail(prop) {
    return function () {
      var hint =
        "MC-LOAD-P1B: __MC_LOAD_DIAG__ lives on the Research host page, not this iframe. "
        + "In DevTools Console, set execution context to the top frame "
        + "(research_charts.html), hard-reload with cache disabled, then retry.";
      try { root.console.warn(hint); } catch (e) { /* ignore */ }
      throw new ReferenceError(prop + " — host diag missing; " + hint);
    };
  }

  var host = resolveHostDiag();
  if (host) {
    root.__MC_LOAD_DIAG__ = host;
    return;
  }

  root.__MC_LOAD_DIAG__ = {
    SCHEMA: "mc_load_p1_v1",
    ASSET_V: "mc-load-p1b-bridge-v1",
    where: function () {
      return { host_page: false, in_iframe: true, bridge: "unresolved" };
    },
    help: fail("help"),
    start: fail("start"),
    stop: fail("stop"),
    exportJSON: fail("exportJSON"),
    isActive: function () { return false; },
  };
})(typeof window !== "undefined" ? window : globalThis);