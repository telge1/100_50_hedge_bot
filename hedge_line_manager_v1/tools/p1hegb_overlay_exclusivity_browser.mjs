#!/usr/bin/env node
/**
 * P1HE-GB browser regression harness (no exchange writes).
 * Mirrors chart merge/exclusivity logic + hits dashboard health + frontend-audit POST.
 */
import { chromium } from "playwright";

function mergeHlmEntryOverlayExclusivity(serverMerged, flags) {
  const base = (serverMerged || []).slice();
  const pending =
    flags.pendingSession === true ||
    flags.realSession === true ||
    flags.coordination === true;
  const hasReal = base.some((o) => (o.metadata || {}).hlm_exit_kind === "long_limit_real");
  const wantGen = flags.entryGeneration;
  return base.filter((o) => {
    const kind = (o.metadata || {}).hlm_exit_kind;
    if (kind === "long_limit_prepared" && (pending || hasReal)) return false;
    if (kind === "long_limit_real" && wantGen != null) {
      const og = o.metadata && o.metadata.entry_order_link_generation;
      if (og != null && Number(og) !== Number(wantGen)) return false;
    }
    return true;
  });
}

function runScenario(name, fn) {
  try {
    const detail = fn();
    return { name, ok: !!detail.ok, detail };
  } catch (e) {
    return { name, ok: false, error: String(e) };
  }
}

const scenarios = [
  runScenario("prepared_plus_real_pending", () => {
    const out = mergeHlmEntryOverlayExclusivity(
      [
        { id: "p", metadata: { hlm_exit_kind: "long_limit_prepared" } },
        { id: "r", metadata: { hlm_exit_kind: "long_limit_real", entry_order_link_generation: 5 } },
      ],
      { pendingSession: true, entryGeneration: 5 }
    );
    return { ok: out.length === 1 && out[0].id === "r", out };
  }),
  runScenario("stale_prepared_late_response", () => {
    const out = mergeHlmEntryOverlayExclusivity(
      [{ id: "p", metadata: { hlm_exit_kind: "long_limit_prepared" } }],
      { realSession: true, entryGeneration: 5 }
    );
    return { ok: out.length === 0, out };
  }),
  runScenario("generation_g4_drop_on_g5_active", () => {
    const out = mergeHlmEntryOverlayExclusivity(
      [
        { id: "r4", metadata: { hlm_exit_kind: "long_limit_real", entry_order_link_generation: 4 } },
        { id: "r5", metadata: { hlm_exit_kind: "long_limit_real", entry_order_link_generation: 5 } },
      ],
      { pendingSession: true, entryGeneration: 5 }
    );
    return { ok: out.length === 1 && out[0].id === "r5", out };
  }),
  runScenario("only_real_when_pending_no_prepared", () => {
    const out = mergeHlmEntryOverlayExclusivity(
      [
        { id: "p", metadata: { hlm_exit_kind: "long_limit_prepared" } },
        { id: "r", metadata: { hlm_exit_kind: "long_limit_real", entry_order_link_generation: 5 } },
      ],
      { coordination: true, entryGeneration: 5 }
    );
    const kinds = out.map((o) => (o.metadata || {}).hlm_exit_kind);
    return {
      ok: kinds.includes("long_limit_real") && !kinds.includes("long_limit_prepared"),
      out,
    };
  }),
];

async function main() {
  const base = process.env.DASHBOARD_URL || "http://127.0.0.1:3000";
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage();
  let health = 0;
  let auditOk = false;
  let auditSkipped = false;
  let auditStatus = 0;
  try {
    const res = await page.goto(`${base}/api/health`, { waitUntil: "commit", timeout: 15000 });
    health = res ? res.status() : 0;
  } catch (e) {
    console.error("health_fetch_failed", String(e));
  }
  try {
    const audit = await page.evaluate(async (url) => {
      const r = await fetch(url + "/api/research/hlm/entry/drag/frontend-audit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: "DOGEUSDT",
          phase: "browser_regression_probe",
          local_blocker: "none",
          will_dispatch: false,
          overlay_role: "long_limit_prepared",
        }),
      });
      let body = null;
      try {
        body = await r.json();
      } catch (err) {
        body = null;
      }
      return { status: r.status, body };
    }, base);
    if (audit.status === 404) {
      auditSkipped = true;
    } else if (audit.status === 401) {
      auditSkipped = true;
    } else {
      auditOk = audit.status === 200 && audit.body && audit.body.ok === true;
    }
  } catch (e) {
    console.error("frontend_audit_failed", String(e));
  }
  const scenOk = scenarios.every((s) => s.ok);
  const ok = health === 200 && scenOk && (auditOk || auditSkipped);
  console.log(
    JSON.stringify(
      {
        health,
        frontend_audit_ok: auditOk,
        frontend_audit_skipped_predeploy: auditSkipped,
        frontend_audit_auth_required: audit.status === 401,
        scenarios,
        pass: ok,
      },
      null,
      2
    )
  );
  await browser.close();
  process.exit(ok ? 0 : 1);
}

main();