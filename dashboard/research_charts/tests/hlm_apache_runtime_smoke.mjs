/** HLM-P6C-RUNTIME: Apache /developer-charts smoke (prefix + HLM UI). */
import { chromium } from "playwright";
import fs from "fs";

const base = process.env.HLM_APACHE_BASE || "http://127.0.0.1:8080";
const prefix = "/developer-charts";
const sessionsPath =
  "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/logs/sessions.json";
const sid = Object.entries(JSON.parse(fs.readFileSync(sessionsPath, "utf8"))).find(
  ([, u]) => u?.role === "admin"
)?.[0];
if (!sid) throw new Error("no admin session");

const report = { base, prefix, checks: {}, errors: [], badRequests: [], prodHits: [] };

const chartUrl = `${base}${prefix}/live-charts/research?symbol=DOGEUSDT&timeframe=5m`;

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  viewport: { width: 1920, height: 1080 },
});
const useHost = base.includes("127.0.0.1") || base.includes("localhost");
if (useHost) {
  await context.setExtraHTTPHeaders({ Host: "dash.immotel.de" });
}
const cookieHost = new URL(base).hostname;
await context.addCookies([
  { name: "session_id", value: sid, domain: cookieHost, path: "/" },
]);
const page = await context.newPage();

context.route("**/*", (route) => {
  const u = route.request().url();
  if (u.includes(":3000/")) {
    report.prodHits.push(u);
    return route.abort("blockedbyclient");
  }
  return route.continue();
});

page.on("requestfinished", (req) => {
  const u = req.url();
  if (u.includes("dash.immotel.de") && (u.includes("/api/") || u.includes("/static/"))) {
    if (!u.includes("/developer-charts/")) report.badRequests.push(u);
  }
});

try {
  const r = await page.goto(chartUrl, { waitUntil: "domcontentloaded", timeout: 120000 });
  report.checks.page_load = { ok: r?.status() === 200, status: r?.status() };

  const dp = await page.evaluate(() => window.DASH_URL_PREFIX);
  report.checks.dash_prefix = { ok: dp === "/developer-charts", value: dp };

  await page.waitForTimeout(8000);
  await page.locator("#trpHlmManagerBtn").click({ timeout: 15000 });
  await page.waitForSelector("#hlmManagerPanel:not([hidden])", { timeout: 20000 });
  report.checks.hedge_panel = { ok: true };

  const iframe = page.frameLocator("iframe.trp-pane-frame").first();
  await iframe.locator("#chart").waitFor({ timeout: 60000 });
  const labels = await iframe.locator(".ov-hline-exit-label").allTextContents();
  report.checks.exit_labels = {
    ok: labels.some((t) => t.includes("BREAK-EVEN")) && labels.some((t) => t.includes("LONG TP")),
    labels,
  };

  await page
    .locator('.trp-tool-btn[data-tool="hline"]')
    .click({ timeout: 10000 })
    .catch(() => {});
  const box = await iframe.locator("#price-main").boundingBox();
  if (box) {
    await page.mouse.click(box.x + box.width * 0.5, box.y + box.height * 0.35, { button: "right" });
    const menu = iframe.locator("#chart-ctx-menu");
    await menu.waitFor({ state: "visible", timeout: 8000 }).catch(() => {});
    const html = (await menu.innerHTML().catch(() => "")) || "";
    report.checks.hedge_ctx = { ok: html.includes("hlm-assign"), snippet: html.slice(0, 200) };
  } else {
    report.checks.hedge_ctx = { ok: false, reason: "no bbox" };
  }

    const be = await page.locator("#hlmBreakEven").innerText().catch(() => "");
    report.checks.panel_be = { ok: /0\.06/.test(be), be: be.trim() };
    const expNet = await page.locator("#hlmExpNetPnl").innerText().catch(() => "");
    report.checks.expected_exit_pnl_ui = {
      ok: expNet.trim() !== "" && expNet !== "—",
      expNet: expNet.trim(),
    };
    await page.screenshot({ path: "/tmp/hlm_p6e_panel_screenshot.png", fullPage: false });
    report.screenshot = "/tmp/hlm_p6e_panel_screenshot.png";
} catch (e) {
  report.errors.push(String(e.message || e));
}

await browser.close();
report.status =
  Object.values(report.checks).every((c) => c.ok) && !report.errors.length && !report.badRequests.length
    ? "HLM_P6C_RUNTIME_APACHE_OK"
    : "HLM_P6C_RUNTIME_APACHE_PARTIAL";
console.log(JSON.stringify(report, null, 2));
process.exit(report.status.includes("OK") ? 0 : 1);