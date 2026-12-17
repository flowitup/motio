#!/usr/bin/env node
/**
 * Motio · core/render/render.mjs  (from explainer-video's render-video.mjs, MIT, see ../../LICENSE-explainer-video)
 * Deterministic frame-by-frame headless renderer: a scene page -> silent H.264 MP4 (+ optional JPEG poster).
 * Motio adds the sound itself (motio/studio_audio.py), so there is no audio, WebP or Python here.
 * Progress goes to stdout as JSON lines: {"progress": 0..1}; the last line is {"ok": true, ...}.
 */

import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { startStaticServer, REPO_ROOT, isDirectCliRun } from "./server.mjs";
import { launchHeadlessBrowser, resolveTargetUrl } from "./browser.mjs";

const FFMPEG = process.env.MOTIO_FFMPEG || "ffmpeg";

export async function renderScene({ target, aspect = "9:16", fps = 30, duration = null, outMp4, outPoster = null,
  posterTime = null, onProgress = () => {} } = {}) {
  const resolved = resolveTargetUrl(target, "", REPO_ROOT);
  const srv = await startStaticServer({ rootDir: REPO_ROOT, extraMount: resolved.extraMount });
  const browser = await launchHeadlessBrowser();
  const norm = aspect.replace("x", ":") === "16:9" ? "16:9" : "9:16";
  const w = norm === "9:16" ? 1080 : 1920;
  const h = norm === "9:16" ? 1920 : 1080;
  try {
    const context = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const extra = resolved.extraQuery ? `&${resolved.extraQuery}` : "";
    await page.goto(`${srv.baseUrl}${resolved.urlPath}?aspect=${encodeURIComponent(norm)}&capture=1${extra}`,
      { waitUntil: "networkidle", timeout: 40000 });
    await page.waitForFunction(() => window.READY === true && typeof window.seekTo === "function", null,
      { timeout: 20000 });
    const total = await page.evaluate(() => window.DUR || (window.EXPLAINER_META && window.EXPLAINER_META.duration) || 12);
    const seconds = duration !== null ? Number(duration) : Number(total);
    const events = await page.evaluate(() => (Array.isArray(window.EV) ? window.EV : []).map((e) => ({
      t: Number(e.t), sfx: String(e.sfx || e.type || ""), gain: e.gain === undefined ? undefined : Number(e.gain),
      pan: e.pan === undefined ? undefined : Number(e.pan) })));

    if (outPoster) {
      fs.mkdirSync(path.dirname(path.resolve(outPoster)), { recursive: true });
      const at = posterTime !== null ? Number(posterTime) : Math.min(total * 0.42, 4.2);
      await page.evaluate((t) => window.seekTo(t), at);
      fs.writeFileSync(path.resolve(outPoster), await page.screenshot({ type: "jpeg", quality: 90 }));
    }

    if (outMp4) {
      const absOut = path.resolve(outMp4);
      fs.mkdirSync(path.dirname(absOut), { recursive: true });
      const frames = Math.max(1, Math.round(seconds * fps));
      const args = ["-y", "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", String(fps), "-i", "-",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", absOut];
      await new Promise((resolve, reject) => {
        const ff = spawn(FFMPEG, args, { stdio: ["pipe", "ignore", "pipe"], windowsHide: true });
        let log = "";
        ff.stderr.on("data", (d) => (log += d.toString()));
        ff.on("error", reject);
        ff.on("close", (code) => (code === 0 ? resolve() : reject(new Error(`FFmpeg exited with code ${code}: ${log.slice(-500)}`))));
        (async () => {
          try {
            for (let f = 0; f < frames; f++) {
              await page.evaluate((t) => window.seekTo(t), f / fps);
              const buf = await page.screenshot({ type: "jpeg", quality: 92 });
              if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
              if (f % 15 === 0) onProgress((f + 1) / frames);
            }
            ff.stdin.end();
          } catch (e) {
            ff.kill("SIGKILL");
            reject(e);
          }
        })();
      });
    }
    await context.close();
    return { ok: true, aspect: norm, duration: seconds, events, pageErrors: errors.slice(0, 5) };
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
  if (!args.length || args.includes("--help")) {
    console.log("Usage: node render.mjs <scene.html|style-id> [--aspect 9:16|16:9] [--fps 30] [--duration s] " +
      "[--out silent.mp4] [--poster poster.jpg] [--poster-time s]");
    process.exit(args.length ? 0 : 1);
  }
  renderScene({
    target: args[0],
    aspect: opt("--aspect", "9:16"),
    fps: Number(opt("--fps", "30")),
    duration: opt("--duration") !== null ? Number(opt("--duration")) : null,
    outMp4: opt("--out"),
    outPoster: opt("--poster"),
    posterTime: opt("--poster-time") !== null ? Number(opt("--poster-time")) : null,
    onProgress: (p) => console.log(JSON.stringify({ progress: Number(p.toFixed(3)) })),
  })
    .then((r) => console.log(JSON.stringify(r)))
    .catch((e) => {
      console.log(JSON.stringify({ ok: false, error: String(e.message || e).slice(0, 600) }));
      process.exit(1);
    });
}
