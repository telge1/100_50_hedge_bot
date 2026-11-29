/** Prefix-aware API paths when served under /developer-charts (fallback if nginx sub_filter misses). */
(function () {
  "use strict";
  var p = typeof window.DASH_URL_PREFIX === "string" ? window.DASH_URL_PREFIX : "";
  if (!p) return;
  function fix(u) {
    if (typeof u !== "string") return u;
    if (u.charAt(0) === "/" && u.indexOf(p) !== 0) return p + u;
    return u;
  }
  var f = window.fetch;
  if (f) {
    window.fetch = function (input, init) {
      if (typeof input === "string") return f.call(this, fix(input), init);
      return f.call(this, input, init);
    };
  }
})();