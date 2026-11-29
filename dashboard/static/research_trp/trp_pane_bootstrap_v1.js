/** Load pane assets from parent DASH_URL_PREFIX (Apache /developer-charts). */
(function () {
  "use strict";
  var p = "";
  try {
    if (window.parent && window.parent !== window && window.parent.DASH_URL_PREFIX) {
      p = window.parent.DASH_URL_PREFIX;
    }
  } catch (e) {
    p = "";
  }
  window.DASH_URL_PREFIX = p;
  window.__TRP_DASH_PREFIX = p;

  function url(path) {
    if (typeof path !== "string") return path;
    return path.charAt(0) === "/" && p ? p + path : path;
  }

  var v = "hlm-p2h5-pane-v1";
  var link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = url("/static/research_trp/style.css?v=" + v);
  document.head.appendChild(link);

  var scripts = [
    "/static/research_trp/vendor/lightweight-charts.min.js",
    "/static/research_trp/chart_time_utc.js?v=crosshair-hm-v1",
    "/static/research_trp/opi_pane.js?v=research-mc-opi-p3u-v1",
    "/static/research_trp/opi_e2e_record.js?v=research-mc-opi-p3u-v1",
    "/static/research_trp/chart.js?v=hlm-p2h5-chart-v1",
    "/static/js/research/mc_load_diag_bridge_v1.js?v=mc-load-p1b-v1",
  ];

  function loadNext(i) {
    if (i >= scripts.length) return;
    var s = document.createElement("script");
    s.src = url(scripts[i]);
    s.onload = function () {
      loadNext(i + 1);
    };
    s.onerror = function () {
      loadNext(i + 1);
    };
    document.body.appendChild(s);
  }

  loadNext(0);
})();