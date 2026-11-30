/** Prefix-aware paths when served under /developer-charts (Apache has no sub_filter). */
(function () {
  "use strict";
  var p = typeof window.DASH_URL_PREFIX === "string" ? window.DASH_URL_PREFIX : "";
  if (!p) return;

  function fixHttp(u) {
    if (typeof u !== "string") return u;
    if (u.charAt(0) === "/" && u.indexOf(p) !== 0) return p + u;
    return u;
  }

  function fixWs(u) {
    if (typeof u !== "string") return u;
    if (u.indexOf(p + "/") === 0 || u.indexOf(p + "?") === 0) return u;
    try {
      var abs = new URL(u, window.location.href);
      if (abs.origin === window.location.origin && abs.pathname.charAt(0) === "/") {
        if (abs.pathname.indexOf(p) !== 0) {
          abs.pathname = p + abs.pathname;
          return abs.toString();
        }
      }
    } catch (e) {
      /* ignore */
    }
    if (u.charAt(0) === "/" && u.indexOf(p) !== 0) {
      var proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      return proto + "//" + window.location.host + p + u;
    }
    return u;
  }

  var f = window.fetch;
  if (f) {
    window.fetch = function (input, init) {
      if (typeof input === "string") return f.call(this, fixHttp(input), init);
      if (input && typeof input === "object" && typeof input.url === "string") {
        try {
          input = new Request(fixHttp(input.url), input);
        } catch (e2) {
          /* keep original */
        }
      }
      return f.call(this, input, init);
    };
  }

  var beacon = navigator.sendBeacon;
  if (beacon) {
    navigator.sendBeacon = function (url, data) {
      return beacon.call(this, fixHttp(url), data);
    };
  }

  var xhrOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    var args = Array.prototype.slice.call(arguments);
    args[1] = fixHttp(url);
    return xhrOpen.apply(this, args);
  };

  var NativeWS = window.WebSocket;
  if (NativeWS) {
    window.WebSocket = function (url, protocols) {
      return protocols === undefined
        ? new NativeWS(fixWs(url))
        : new NativeWS(fixWs(url), protocols);
    };
    window.WebSocket.prototype = NativeWS.prototype;
    window.WebSocket.CONNECTING = NativeWS.CONNECTING;
    window.WebSocket.OPEN = NativeWS.OPEN;
    window.WebSocket.CLOSING = NativeWS.CLOSING;
    window.WebSocket.CLOSED = NativeWS.CLOSED;
  }
})();