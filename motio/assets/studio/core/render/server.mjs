#!/usr/bin/env node
/**
 * explainer-video · core/render/server.mjs
 * Zero-dependency static HTTP server for deterministic headless rendering.
 * Motio copy: the page may only load files from this server (Content-Security-Policy), GET only.
 */

import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = path.resolve(__dirname, "../..");

export function isDirectCliRun(importMetaUrl) {
  if (!process.argv[1]) return false;
  const selfAbs = path.resolve(fileURLToPath(importMetaUrl));
  const argAbs = path.resolve(process.argv[1]);
  try {
    return fs.realpathSync(selfAbs) === fs.realpathSync(argAbs);
  } catch {
    return process.platform === "win32"
      ? selfAbs.toLowerCase() === argAbs.toLowerCase()
      : selfAbs === argAbs;
  }
}

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".gif": "image/gif",
  ".mp4": "video/mp4",
  ".wav": "audio/wav",
  ".mp3": "audio/mpeg",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
  ".ttf": "font/ttf",
  ".md": "text/markdown; charset=utf-8",
};

export function startStaticServer({ rootDir = REPO_ROOT, extraMount = null, port = 0, host = "127.0.0.1" } = {}) {
  const server = http.createServer((req, res) => {
    try {
      if (req.method !== "GET") {
        res.writeHead(405);
        res.end("Method not allowed");
        return;
      }
      const parsed = new URL(req.url || "/", `http://${host}`);
      let pathname = decodeURIComponent(parsed.pathname);

      let targetPath = null;
      if (extraMount && pathname.startsWith("/external/")) {
        const rel = pathname.slice("/external/".length);
        targetPath = path.resolve(extraMount, rel);
        if (!targetPath.startsWith(path.resolve(extraMount))) {
          res.writeHead(403);
          res.end("Forbidden");
          return;
        }
      } else {
        const rel = pathname.replace(/^\/+/, "");
        targetPath = path.resolve(rootDir, rel);
        if (!targetPath.startsWith(path.resolve(rootDir))) {
          res.writeHead(403);
          res.end("Forbidden");
          return;
        }
      }

      if (fs.existsSync(targetPath) && fs.statSync(targetPath).isDirectory()) {
        targetPath = path.join(targetPath, "index.html");
      }

      if (!fs.existsSync(targetPath) || !fs.statSync(targetPath).isFile()) {
        res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
        res.end(`Not found: ${pathname}`);
        return;
      }

      const ext = path.extname(targetPath).toLowerCase();
      const mime = MIME_TYPES[ext] || "application/octet-stream";
      res.writeHead(200, {
        "Content-Type": mime,
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'self' data: blob:; script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; style-src 'self' 'unsafe-inline'; connect-src 'self' data: blob:",
      });
      fs.createReadStream(targetPath).pipe(res);
    } catch (err) {
      res.writeHead(500, { "Content-Type": "text/plain; charset=utf-8" });
      res.end(String(err));
    }
  });

  return new Promise((resolve, reject) => {
    server.on("error", reject);
    server.listen(port, host, () => {
      const addr = server.address();
      const actualPort = typeof addr === "object" && addr ? addr.port : port;
      resolve({
        server,
        port: actualPort,
        baseUrl: `http://${host}:${actualPort}`,
        close: () => new Promise((r) => server.close(() => r())),
      });
    });
  });
}
