#!/usr/bin/env node
"use strict";

/**
 * MC4H — contract: getExactOriginDensityDrawStats exposes skip counters (grep chart.js).
 * Does not execute drawEodDensity (iframe chart bootstrap required).
 */

const fs = require("fs");
const path = require("path");

const jsPath = path.join(__dirname, "..", "chart.js");
const code = fs.readFileSync(jsPath, "utf8");

function assert(cond, msg) {
  if (!cond) {
    console.error("FAIL:", msg);
    process.exit(1);
  }
}

const required = [
  "skipStrictCull",
  "skipCoordNull",
  "skipOffPlot",
  "skipCanvasNotReady",
  "skipNoPayload",
];

required.forEach(function (key) {
  assert(code.indexOf("eodDensityLastDraw." + key) >= 0, "missing counter " + key);
  assert(
    code.indexOf(key + ": eodDensityLastDraw." + key) >= 0 ||
      code.indexOf(key + ": eodDensityLastDraw." + key.replace("skip", "skip")) >= 0,
    "getExactOriginDensityDrawStats must expose " + key
  );
});

assert(code.indexOf("skipCoordNull: eodDensityLastDraw.skipCoordNull") >= 0, "stats export skipCoordNull");

console.log("OK test_eod_density_draw_skip_contract");
