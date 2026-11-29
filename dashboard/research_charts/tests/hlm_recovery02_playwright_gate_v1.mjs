/**
 * HLM-RECOVERY-02 Gate A/C browser checks (Playwright).
 * Usage: node hlm_recovery02_playwright_gate_v1.mjs [--base=http://127.0.0.1:3002] [--prefix=]
 */
import { chromium } from "playwright";
import fs from "fs";

const args = Object.fromEntries(
  process.argv.slice(2).map((a) => {
    const m = a.match(/^--([^=]+)=(.*)$/);
    return m ? [m[1], m[2]] : [a.replace(/^--/, ""), true];
  })
);

const base = (args.base || "http://127.0.0.1:3002").replace(/\/$/, "");
const publicPrefix = args.prefix || args["public-prefix"] || "";
const sessionsPath =
  args.sessions ||
  "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/logs/sessions.json";

function sessionCookie() {
  const raw = JSON.parse(fs.readFileSync(sessionsPath, "utf8"));
  for (const [sid, user] of Object.entries(raw)) {
    if (user && user.role === "admin") return sid;
  }
  throw new Error("no admin session in " + sessionsPath);
}

const report = {
  gate: publicPrefix ? "C" : "A",
  base,
  publicPrefix,
  checks: {},
  errors: [],
  network: [],
};

function fail(name, err) {
  report.checks[name] = { ok: false, detail: String(err) };
  report.errors.push(name + ": " + err);
}

function pass(name, detail) {
  report.checks[name] = { ok: true, detail: detail || "" };
}

async function main() {
  const sid = sessionCookie();
  const url =
    base + publicPrefix + "/live-charts/research?view=1&symbol=DOGEUSDT&timeframe=5m";
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
  const host = new URL(base).hostname;
  await context.addCookies([
    { name: "session_id", value: sid, domain: host, path: "/" },
  ]);

  const page = await context.newPage();
  const badReqs = [];
  const prodStatic = [];
  page.on("request", (req) => {
    const u = req.url();
    if (publicPrefix && u.includes(":8080") && !u.includes(publicPrefix) && u.includes("/static/")) {
      prodStatic.push(u);
    }
    if (
      publicPrefix &&
      u.includes(publicPrefix + publicPrefix)
    ) {
      badReqs.push("double-prefix: " + u);
    }
  });
  page.on("pageerror", (e) => report.errors.push("pageerror: " + e.message));

  try {
    const resp = await page.goto(url, { waitUntil: "domcontentloaded", timeout: 120000 });
    if (!resp || resp.status() !== 200) fail("page_load", "status " + (resp && resp.status()));
    else pass("page_load", "200");

    await page.waitForSelector("iframe.trp-pane-frame", { timeout: 120000 });
    const iframe = page.frameLocator("iframe.trp-pane-frame").first();
    await iframe.locator("#chart").waitFor({ timeout: 120000 });
    const emptyHidden = await iframe
      .locator("#empty")
      .evaluate((el) => el.hidden || getComputedStyle(el).display === "none")
      .catch(() => false);
    if (emptyHidden) pass("candles_visible", "empty hidden");
    else fail("candles_visible", "#empty still visible");

    const symVis = await page.locator("#researchSymbol").isVisible();
    if (symVis) {
      await page.locator("#researchSymbol").selectOption("DOGEUSDT");
      pass("symbol_doge", "selected");
    } else pass("symbol_doge", "multi layout — use query symbol");
    await page.waitForTimeout(3000);

    await page.click("#trpHlmManagerBtn");
    await page.waitForSelector("#hlmManagerPanel:not([hidden])", { timeout: 15000 });
    pass("panel_open", "hlmManagerPanel visible");
    await page.click("#hlmPanelClose");
    await page.waitForTimeout(500);

    const apiPrefix = publicPrefix || "";
    const toolResp = await context.request.post(base + apiPrefix + "/api/research/drawings/tool", {
      data: { tool: "hline" },
      headers: { cookie: "session_id=" + sid },
    });
    if (!toolResp.ok()) fail("api_hline_tool", toolResp.status());
    else pass("api_hline_tool", toolResp.status());

    const pointResp = await context.request.post(
      base + apiPrefix + "/api/research/drawings/event",
      {
        data: {
          type: "point",
          pane_id: "pane-0",
          timeframe: "5m",
          symbol: "DOGEUSDT",
          price: 0.35,
        },
        headers: { cookie: "session_id=" + sid },
      }
    );
    if (!pointResp.ok()) fail("api_hline_point", pointResp.status());
    else pass("api_hline_point", pointResp.status());
    const pointBody = await pointResp.json();
    const drawingId = pointBody && pointBody.selected_id;
    await context.request.post(base + apiPrefix + "/api/research/drawings/event", {
      data: { type: "escape" },
      headers: { cookie: "session_id=" + sid },
    });
    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForSelector("iframe.trp-pane-frame", { timeout: 120000 });
    await page.waitForTimeout(5000);

    let ctxAssigned = false;
    try {
      await iframe.locator("#chart").click({
        position: { x: 220, y: 140 },
        button: "right",
        timeout: 8000,
      });
      const assignBtn = iframe.locator(
        'button[data-act="hlm-assign"][data-hlm-action="hedge_open_50"]'
      );
      await assignBtn.waitFor({ state: "visible", timeout: 5000 });
      await assignBtn.click();
      ctxAssigned = true;
      pass("hedge_assign_click", "context menu assign");
    } catch (e) {
      fail("hedge_assign_click", "context menu: " + e.message);
      if (drawingId) {
        const assignResp = await context.request.post(
          base + apiPrefix + "/api/research/hlm/hedge/assign",
          {
            data: { drawing_id: drawingId, hedge_action: "hedge_open_50" },
            headers: { cookie: "session_id=" + sid },
          }
        );
        if (assignResp.ok()) {
          pass("hedge_assign_api_fallback", String(assignResp.status()));
          await page.evaluate(() => {
            if (window.HlmHedgeManager && window.HlmHedgeManager.refresh) {
              return window.HlmHedgeManager.refresh("DOGEUSDT");
            }
          });
        } else fail("hedge_assign_api_fallback", assignResp.status());
      }
    }

    await page.reload({ waitUntil: "domcontentloaded" });
    await page.waitForTimeout(6000);
    await page.click("#trpHlmManagerBtn");
    await page.waitForSelector("#hlmManagerPanel:not([hidden])", { timeout: 15000 });
    const hedgeLabel = await iframe.locator(".ov-hline-hedge-label").count();
    const panelText = await page.locator("#hlmManagerPanel").innerText();
    if (hedgeLabel > 0) pass("hedge_label_dom", String(hedgeLabel));
    else if (/hedge open|50\s*%/i.test(panelText)) pass("hedge_label_dom", "panel action line");
    else fail("hedge_label_dom", "no chart label or panel action");

    const panelSym = await page.locator("#hlmManagerPanel .hlm-symbol-row, #hlmManagerPanel [data-hlm-symbol]")
      .first()
      .textContent()
      .catch(() => "");
    if (panelSym && /DOGE/i.test(panelSym)) pass("panel_symbol", panelSym.trim());
    else {
      const alt = await page.locator("#hlmManagerPanel").innerText();
      if (/DOGE/i.test(alt)) pass("panel_symbol", "text in panel");
      else fail("panel_symbol", alt.slice(0, 200));
    }

    const head = page.locator("#hlmPanelDragHandle");
    const hbox = await head.boundingBox();
    if (hbox) {
      await page.mouse.move(hbox.x + 40, hbox.y + 12);
      await page.mouse.down();
      await page.mouse.move(hbox.x + 140, hbox.y + 60);
      await page.mouse.up();
      pass("panel_drag", "moved head");
    }
    await page.click("#hlmPanelMinimize").catch(() => {});
    await page.click("#hlmPanelClose").catch(() => {});

    const reload = await page.reload({ waitUntil: "domcontentloaded" });
    if (reload && reload.ok()) pass("reload", "ok");
    else fail("reload", "failed");

    report.network = { prodStaticHits: prodStatic.slice(0, 10), badReqs: badReqs.slice(0, 10) };
  } catch (e) {
    report.errors.push("fatal: " + e.message);
  } finally {
    await browser.close();
  }

  const critical = ["page_load", "candles_visible", "hedge_label_dom", "panel_symbol"];
  const allOk =
    critical.every((k) => report.checks[k] && report.checks[k].ok) &&
    (report.checks.hedge_assign_click?.ok || report.checks.hedge_assign_api_fallback?.ok);
  report.status = allOk ? "PASS" : "FAIL";
  console.log(JSON.stringify(report, null, 2));
  process.exit(allOk ? 0 : 1);
}

main();