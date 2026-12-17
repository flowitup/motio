#!/usr/bin/env node
/**
 * Motio · core/render/readcheck.mjs  (from explainer-video's readcheck.mjs, MIT, see ../../LICENSE-explainer-video)
 * The layout check, before a render:
 *  1. text boxes stay at least 14 px inside the frame (no clipped edges), in each aspect asked for;
 *  2. no two text boxes overlap by more than 32 % of the smaller one (angled "stamp" overlays excluded);
 *  3. the page raises no script error.
 * The pixel checks (blank or frozen output) are done by Motio's own code on the screenshots saved with --shots <dir>
 * (motio/studio.py `pixel_stats`), so no Python is needed here.
 * Prints one JSON report on the last line.
 */

import fs from "node:fs";
import path from "node:path";
import { startStaticServer, REPO_ROOT, isDirectCliRun } from "./server.mjs";
import { launchHeadlessBrowser, resolveTargetUrl } from "./browser.mjs";

const EDGE = 14;
const OVERLAP = 0.32;

function overlap(a, b) {
  const iw = Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0));
  const ih = Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));
  const inter = iw * ih;
  if (inter <= 0) return 0;
  const areaA = Math.max(1, (a.x1 - a.x0) * (a.y1 - a.y0));
  const areaB = Math.max(1, (b.x1 - b.x0) * (b.y1 - b.y0));
  return inter / Math.min(areaA, areaB);
}

export async function runReadcheck({ target, aspects = ["9:16"], samples = 8, shotsDir = null } = {}) {
  const resolved = resolveTargetUrl(target, "", REPO_ROOT);
  const srv = await startStaticServer({ rootDir: REPO_ROOT, extraMount: resolved.extraMount });
  const browser = await launchHeadlessBrowser();
  const report = { target, passed: true, aspects: {} };
  try {
    for (const aspect of aspects) {
      const w = aspect === "9:16" ? 1080 : 1920;
      const h = aspect === "9:16" ? 1920 : 1080;
      const context = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 0.5 });
      const page = await context.newPage();
      const issues = [];
      page.on("pageerror", (e) => issues.push(`JS error: ${e.message}`));
      const extra = resolved.extraQuery ? `&${resolved.extraQuery}` : "";
      await page.goto(`${srv.baseUrl}${resolved.urlPath}?aspect=${encodeURIComponent(aspect)}&capture=1${extra}`,
        { waitUntil: "networkidle", timeout: 30000 });
      await page.waitForFunction(() => window.READY === true && typeof window.__EXPLAINER_READCHECK__ === "function",
        null, { timeout: 15000 });
      const dur = await page.evaluate(() => window.DUR || 12);
      const shots = [];
      for (let i = 0; i < samples; i++) {
        const t = Number((((i + 0.45) / samples) * dur).toFixed(2));
        const snap = await page.evaluate((sec) => window.__EXPLAINER_READCHECK__(sec), t);
        for (const box of snap.texts) {
          if (box.alpha < 0.45) continue;
          if (box.x0 < EDGE || box.x1 > snap.width - EDGE || box.y0 < EDGE || box.y1 > snap.height - EDGE) {
            issues.push(`[t=${t}s ${aspect}] Text out of frame bounds: "${box.text.slice(0, 32)}" ` +
              `(${box.x0},${box.y0})-(${box.x1},${box.y1}) in ${snap.width}x${snap.height}`);
          }
        }
        for (let a = 0; a < snap.texts.length; a++) {
          for (let b = a + 1; b < snap.texts.length; b++) {
            const ta = snap.texts[a];
            const tb = snap.texts[b];
            if (ta.alpha < 0.55 || tb.alpha < 0.55 || ta.role === "stamp" || tb.role === "stamp") continue;
            const ratio = overlap(ta, tb);
            if (ratio > OVERLAP) {
              issues.push(`[t=${t}s ${aspect}] Text collision (${Math.round(ratio * 100)}%): ` +
                `"${ta.text.slice(0, 24)}" overlaps "${tb.text.slice(0, 24)}"`);
            }
          }
        }
        if (shotsDir) {
          fs.mkdirSync(shotsDir, { recursive: true });
          const p = path.join(shotsDir, `${aspect.replace(":", "x")}_${String(i).padStart(2, "0")}.jpg`);
          fs.writeFileSync(p, await page.screenshot({ type: "jpeg", quality: 75 }));
          shots.push(p);
        }
      }
      if (issues.length) report.passed = false;
      report.aspects[aspect] = { passed: issues.length === 0, duration: dur, issues: issues.slice(0, 40), shots };
      await context.close();
    }
    return report;
  } finally {
    await browser.close();
    await srv.close();
  }
}

if (isDirectCliRun(import.meta.url)) {
  const args = process.argv.slice(2);
  const opt = (name, fallback = null) => {
    const i = args.indexOf(name);
    return i >= 0 && i + 1 < args.length ? args[i + 1] : fallback;
  };
  if (!args.length) {
    console.error("Usage: node readcheck.mjs <scene.html|style-id> [--aspect 9:16|16:9|both] [--samples 8] [--shots dir]");
    process.exit(1);
  }
  const aspect = opt("--aspect", "9:16");
  runReadcheck({
    target: args[0],
    aspects: aspect === "both" ? ["16:9", "9:16"] : [aspect],
    samples: Number(opt("--samples", "8")),
    shotsDir: opt("--shots"),
  })
    .then((r) => {
      console.log(JSON.stringify(r));
      process.exit(r.passed ? 0 : 2);
    })
    .catch((e) => {
      console.log(JSON.stringify({ passed: false, error: String(e.message || e).slice(0, 600) }));
      process.exit(1);
    });
}
