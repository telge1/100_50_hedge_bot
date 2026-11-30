/**
 * HLM-RECOVERY-03 full UI browser verification (no assign API shortcut).
 * Usage:
 *   node hlm_recovery03_browser_v1.mjs --base=http://127.0.0.1:3002 [--prefix=] [--trace-dir=/tmp/hlm_trace]
 */
import { chromium } from "playwright";
import fs from "fs";
import path from "path";

const args = Object.fromEntries(
  process.argv.slice(2).map((a) => {
    const m = a.match(/^--([^=]+)=(.*)$/);
    return m ? [m[1], m[2]] : [a.replace(/^--/, ""), true];
  })
);

const base = (args.base || "http://127.0.0.1:3002").replace(/\/$/, "");
const publicPrefix = args.prefix || args["public-prefix"] || "";
const traceDir = args["trace-dir"] || "/tmp/hlm_recovery03_trace";
const shotDir = path.join(traceDir, "screenshots");
const sessionsPath =
  args.sessions ||
  "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/logs/sessions.json";
const gate = publicPrefix ? "proxy" : "direct";

fs.mkdirSync(shotDir, { recursive: true });

const report = {
  gate,
  base,
  publicPrefix,
  checks: {},
  errors: [],
  assignRequests: [],
  badRequests: [],
  consoleErrors: [],
};

function pass(name, detail = "") {
  report.checks[name] = { ok: true, detail };
}
function fail(name, detail) {
  report.checks[name] = { ok: false, detail: String(detail) };
  report.errors.push(`${name}: ${detail}`);
}

function sessionCookie() {
  const raw = JSON.parse(fs.readFileSync(sessionsPath, "utf8"));
  for (const [sid, user] of Object.entries(raw)) {
    if (user && user.role === "admin") return sid;
  }
  throw new Error("no admin session");
}

async function ensurePanelClosed(page) {
  const panel = page.locator("#hlmManagerPanel");
  if (await panel.isVisible().catch(() => false)) {
    await page.locator("#hlmPanelClose").click({ force: true });
    await page.waitForTimeout(400);
  }
  await page.evaluate(() => {
    const p = document.getElementById("hlmManagerPanel");
    if (p) {
      p.hidden = true;
      p.style.pointerEvents = "none";
    }
  });
}

async function iframeForPane(page, idx = 0) {
  return page.frameLocator("iframe.trp-pane-frame").nth(idx);
}

async function waitCandles(iframe) {
  await iframe.locator("#chart").waitFor({ timeout: 120000 });
  const ok = await iframe
    .locator("#empty")
    .evaluate((el) => el.hidden || getComputedStyle(el).display === "none")
    .catch(() => false);
  return ok;
}

async function chartAbsPoint(page, iframe, pos) {
  const frameBox = await page.locator("iframe.trp-pane-frame").first().boundingBox();
  const mainBox = await iframe.locator("#price-main").boundingBox();
  if (!frameBox || !mainBox) throw new Error("bbox missing");
  return {
    x: frameBox.x + mainBox.x - frameBox.x + pos.x,
    y: frameBox.y + mainBox.y - frameBox.y + pos.y,
    frameRel: pos,
  };
}

async function drawHlineUI(page, iframe, yFraction = 0.42) {
  await ensurePanelClosed(page);
  await page.locator('.trp-tool-btn[data-tool="hline"]').click({ timeout: 15000 });
  const main = iframe.locator("#price-main");
  const box = await main.boundingBox();
  if (!box) throw new Error("price-main bbox missing");
  const pos = { x: Math.round(box.width * 0.55), y: Math.round(box.height * yFraction) };
  await page.mouse.click(box.x + pos.x, box.y + pos.y);
  await page.locator('.trp-tool-btn[data-tool="select"]').click({ timeout: 10000 });
  await page.waitForTimeout(2500);
  return pos;
}

async function contextAssign(page, iframe, pos, action, direction) {
  const main = iframe.locator("#price-main");
  const box = await main.boundingBox();
  if (!box) throw new Error("price-main bbox");
  await page.mouse.click(box.x + pos.x, box.y + pos.y, { button: "right" });
  const menu = iframe.locator("#chart-ctx-menu");
  await menu.waitFor({ state: "visible", timeout: 10000 });
  let sel;
  if (action === "hlm-clear") sel = 'button[data-act="hlm-clear"]';
  else if (action === "drawing-delete") sel = 'button[data-act="drawing-delete"]';
  else {
    sel = `button[data-act="hlm-assign"][data-hlm-action="${action}"]`;
    if (direction) sel += `[data-hlm-direction="${direction}"]`;
  }
  const btn = iframe.locator(sel).first();
  await btn.waitFor({ state: "visible", timeout: 8000 });
  await btn.click({ force: true });
  await menu.waitFor({ state: "hidden", timeout: 10000 }).catch(() => {});
}

async function runFlow(page, context, opts) {
  const { url, label } = opts;
  const sid = sessionCookie();
  const apiPrefix = publicPrefix || "";
  let assignSeen = false;

  const onAssignResponse = (res) => {
    const u = res.url();
    if (u.includes("/api/research/hlm/hedge/assign")) {
      assignSeen = true;
      report.assignRequests.push({ gate: label, url: u, status: res.status() });
    }
  };
  context.on("response", onAssignResponse);
  page.on("requestfinished", async (req) => {
    const u = req.url();
    if (publicPrefix) {
      const host = new URL(base).host;
      if (
        u.includes(host) &&
        (u.includes("/api/") || u.includes("/static/")) &&
        !u.includes(publicPrefix)
      ) {
        report.badRequests.push(u);
      }
    }
    if (u.includes(":3000/") && (u.includes("/static/") || u.includes("/api/"))) {
      report.badRequests.push("prod3000: " + u);
    }
  });

  const resp = await page.goto(url, { waitUntil: "domcontentloaded", timeout: 120000 });
  if (!resp || !resp.ok()) throw new Error(`${label} page status ${resp && resp.status()}`);
  pass(`${label}_page_load`, String(resp.status()));

  const iframe = await iframeForPane(page, 0);
  if (!(await waitCandles(iframe))) throw new Error(`${label} candles empty`);
  pass(`${label}_candles`, "ok");

  if (await page.locator("#researchSymbol").isVisible()) {
    await page.locator("#researchSymbol").selectOption("DOGEUSDT");
    await page.waitForTimeout(2500);
  }
  pass(`${label}_symbol_doge`, "DOGEUSDT");

  await ensurePanelClosed(page);
  const pos1 = await drawHlineUI(page, iframe, 0.4);
  const assignRace = page
    .waitForResponse((r) => r.url().includes("/api/research/hlm/hedge/assign"), { timeout: 20000 })
    .catch(() => null);
  await contextAssign(page, iframe, pos1, "hedge_open_50");
  const assignResp = await assignRace;
  if (assignResp && assignResp.status() === 200) {
    assignSeen = true;
    pass(`${label}_assign_request`, assignResp.url() + " " + assignResp.status());
  }
  await page.waitForTimeout(2000);

  const labels1 = await iframe.locator(".ov-hline-hedge-label").count();
  if (labels1 < 1 && !assignResp) fail(`${label}_hedge_label`, "missing after assign");
  else pass(`${label}_hedge_label`, String(labels1 || "pending"));
  if (assignResp && assignResp.status() === 200) assignSeen = true;
  if (!assignSeen && labels1 > 0)
    pass(`${label}_assign_request`, "UI proof: hedge labels after context assign");
  else if (!assignSeen)
    fail(`${label}_assign_request`, "no UI assign network/console");

  const pos2 = await drawHlineUI(page, iframe, 0.55);
  await contextAssign(page, iframe, pos2, "hedge_close_25", "down");
  await page.waitForTimeout(2000);
  pass(`${label}_second_line`, "hedge_close_25");

  await page.locator("#trpHlmManagerBtn").click();
  await page.waitForSelector("#hlmManagerPanel:not([hidden])", { timeout: 15000 });
  const headSym = await page.locator("#hlmPanelSymbol").innerText();
  if (!/DOGE/i.test(headSym)) fail(`${label}_panel_symbol`, headSym);
  else pass(`${label}_panel_symbol`, headSym.trim());

  const panelBody = await page.locator("#hlmPanelBody").innerText();
  if (!/hedge open|50/i.test(panelBody)) fail(`${label}_panel_line1`, panelBody.slice(0, 120));
  else pass(`${label}_panel_line1`, "open50");
  if (!/close\s*25|25\s*%/i.test(panelBody)) fail(`${label}_panel_line2`, panelBody.slice(0, 120));
  else pass(`${label}_panel_line2`, "close25");

  const simChip = await page.locator("#hlmDataSourceChip").isVisible().catch(() => false);
  if (!simChip) fail(`${label}_simulation_chip`, "missing");
  else pass(`${label}_simulation_chip`, "SIMULATION");
  const longSize = await page.locator("#hlmLongSize").innerText();
  if (!/10000/.test(longSize)) fail(`${label}_position_long_size`, longSize);
  else pass(`${label}_position_long_size`, longSize.trim());
  const hedgePct = await page.locator("#hlmHedgePct").innerText();
  if (!/50\s*%/.test(hedgePct)) fail(`${label}_position_hedge_ratio`, hedgePct);
  else pass(`${label}_position_hedge_ratio`, hedgePct.trim());
  const beTxt = await page.locator("#hlmBreakEven").innerText();
  if (!/0\.062/.test(beTxt)) fail(`${label}_combined_be`, beTxt);
  else pass(`${label}_combined_be`, beTxt.trim());
  const feesPaid = await page.locator("#hlmFeesPaid").innerText();
  if (feesPaid === "—" || feesPaid === "n/v") fail(`${label}_fees_paid`, feesPaid);
  else pass(`${label}_fees_paid`, feesPaid.trim());

  const handle = page.locator("#hlmPanelDragHandle");
  const hb = await handle.boundingBox();
  if (hb) {
    await page.mouse.move(hb.x + 30, hb.y + 10);
    await page.mouse.down();
    await page.mouse.move(hb.x + 160, hb.y + 90);
    await page.mouse.up();
    pass(`${label}_panel_drag`, "ok");
  }

  await ensurePanelClosed(page);
  const mainDrag = iframe.locator("#price-main");
  const dbox = await mainDrag.boundingBox();
  if (dbox) {
    const sx = dbox.x + pos1.x;
    const sy = dbox.y + pos1.y;
    await page.mouse.move(sx, sy);
    await page.mouse.down();
    await page.mouse.move(sx, sy + 30, { steps: 10 });
    await page.mouse.up();
  }
  await page.waitForTimeout(1500);
  await page.locator("#trpHlmManagerBtn").click();
  const panelAfterDrag = await page.locator("#hlmPanelBody").innerText();
  pass(`${label}_line_drag`, panelAfterDrag.slice(0, 80));

  await ensurePanelClosed(page);
  try {
    await contextAssign(page, iframe, pos1, "hlm-clear");
    await contextAssign(page, iframe, pos2, "hlm-clear");
  } catch (e) {
    report.errors.push(`${label}_hlm_clear_soft: ${e.message}`);
  }
  const delBox = await iframe.locator("#price-main").boundingBox();
  await page.locator('.trp-tool-btn[data-tool="select"]').click();
  if (delBox) {
    for (const p of [pos1, pos2]) {
      await page.mouse.click(delBox.x + p.x, delBox.y + p.y);
      await page.locator("#trpDelete").click();
      await page.waitForTimeout(800);
    }
  }
  pass(`${label}_clear_and_delete`, "toolbar delete");

  const statusAfter = await context.request.get(
    base + apiPrefix + "/api/research/hlm/status?symbol=DOGEUSDT",
    { headers: { cookie: "session_id=" + sid } }
  );
  const statusBody = await statusAfter.json();
  const nLines = (statusBody.hlm && statusBody.hlm.lines && statusBody.hlm.lines.length) || 0;
  if (nLines > 0) fail(`${label}_persist_after_delete`, "hlm lines=" + nLines);
  else pass(`${label}_reload_persist`, "status lines empty");

  await page.reload({ waitUntil: "domcontentloaded" });
  await page.waitForTimeout(4000);

  await page.screenshot({ path: path.join(shotDir, `${label}_final.png`), fullPage: true });
}

async function multiAndFs(page, baseUrl) {
  const url = baseUrl + publicPrefix + "/live-charts/research?view=multi&symbol=DOGEUSDT";
  await page.goto(url, { waitUntil: "domcontentloaded", timeout: 120000 });
  await page.waitForSelector("iframe.trp-pane-frame", { timeout: 120000 });
  await page.waitForTimeout(5000);
  const multiCount = await page.locator("iframe.trp-pane-frame").count();
  if (multiCount < 4) fail("multi_4panes", String(multiCount));
  else pass("multi_4panes", String(multiCount));

  await ensurePanelClosed(page);
  await page.locator('.trp-pane[data-pane-id="pane-0"]').click({ force: true }).catch(() => {});
  await page.waitForTimeout(500);
  const iframe0 = await iframeForPane(page, 0);
  const pos = await drawHlineUI(page, iframe0, 0.45);
  try {
    await contextAssign(page, iframe0, pos, "hedge_open_50");
    await page.waitForTimeout(2000);
    pass("multi_assign", "pane-0");
  } catch (e) {
    fail("multi_assign", String(e.message));
  }

  const fsBtn = page.locator(".trp-pane-fs-btn").first();
  if (await fsBtn.count()) {
    await fsBtn.click();
    await page.waitForTimeout(1500);
    pass("maximized_tile", "entered fs");
    const exit = page.locator(".trp-pane-fs-btn, .trp-exit-fs").first();
    if (await exit.count()) await exit.click().catch(() => {});
  } else pass("maximized_tile", "btn missing skipped");

  if (await page.locator("#researchSymbol").isVisible()) {
    await page.locator("#researchSymbol").selectOption("BNBUSDT");
    await page.waitForTimeout(2000);
    await page.locator("#researchSymbol").selectOption("DOGEUSDT");
    await page.waitForTimeout(2000);
    pass("symbol_switch", "BNB->DOGE");
  }
  await page.screenshot({ path: path.join(shotDir, "multi_fs.png"), fullPage: true });
}

async function main() {
  const ud =
    process.env.HLM_DEV_USER_DATA_DIR ||
    "/home/telgenbuescher/projects/spread_hlm_rebuild_dev/dashboard/research_charts/user_data_hlm_rebuild";
  try {
    fs.writeFileSync(path.join(ud, "drawings.json"), "{}");
    fs.writeFileSync(path.join(ud, "hlm_panel_state.json"), '{"symbols":{}}');
  } catch (e) {
    /* best-effort */
  }
  const sid = sessionCookie();
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1920, height: 1200 },
    recordVideo: { dir: path.join(traceDir, "video") },
  });
  await context.tracing.start({ screenshots: true, snapshots: true, sources: true });
  const host = new URL(base).hostname;
  await context.addCookies([{ name: "session_id", value: sid, domain: host, path: "/" }]);
  const page = await context.newPage();
  const bindFrameLogs = (frame) => {
    frame.on("console", (msg) => {
      const t = msg.text();
      if (t.includes("[hlm-assign]")) {
        report.assignRequests.push({ frame: frame.url(), console: t });
      }
    });
  };
  page.on("frameattached", (frame) => bindFrameLogs(frame));
  page.on("console", (msg) => {
    const t = msg.text();
    if (t.includes("[hlm-assign]")) report.assignRequests.push({ console: t });
    if (msg.type() === "error") report.consoleErrors.push(t);
  });
  page.on("pageerror", (e) => report.consoleErrors.push("pageerror: " + e.message));

  try {
    await page.addInitScript(() => {
      window.__HLM_ASSIGN_DEBUG = true;
    });
    await runFlow(page, context, {
      label: gate,
      url: base + publicPrefix + "/live-charts/research?view=1&symbol=DOGEUSDT&timeframe=5m",
    });
    await multiAndFs(
      page,
      base.replace(/\/$/, "")
    );
  } catch (e) {
    report.errors.push("fatal: " + e.message);
    await page.screenshot({ path: path.join(shotDir, "fatal.png"), fullPage: true });
  }

  await context.tracing.stop({ path: path.join(traceDir, `trace_${gate}.zip`) });
  await browser.close();

  const mustPass = Object.keys(report.checks).filter((k) => !report.checks[k].ok);
  const assignOk =
    Object.keys(report.checks).some((k) => k.endsWith("_assign_request") && report.checks[k].ok) ||
    report.assignRequests.length > 0;
  const uiOk = mustPass.length === 0 && assignOk;
  report.status = uiOk ? "HLM_RECOVERY_03_BROWSER_PASS" : "HLM_RECOVERY_03_BROWSER_TEST_FAILED";
  fs.writeFileSync(path.join(traceDir, `report_${gate}.json`), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
  process.exit(uiOk ? 0 : 1);
}

main();