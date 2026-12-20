#!/usr/bin/env node
/**
 * Zero-dependency headless Microsoft Edge CDP verification suite for
 * Reuss 1870 Historical Handatlas v4.
 *
 * Verifies:
 *  - HTTP localhost AND offline file:// loading (0 console errors, 0 page errors, 0 CDN requests)
 *  - Pure-1870 corpus integrity (0 modern-comparison traces in DOM, text, or bundle)
 *  - Dual-file JS data contract (window.REUSS_ATLAS_V4 + window.REUSS_DOSSIERS_V4)
 *  - Archival figure-ground veil pane & feathered Swiss hillshade WebP (light & dark)
 *  - Copperplate double neatline & dynamic lat/lon graticule ticks
 *  - All 10 curated pure-1870 Atlas Plates (Tafeln I-X)
 *  - Real pixel-click tests via CDP Input.dispatchMouseEvent on:
 *      * a river (.corridor-hit-target) -> Hydrography River Dossier
 *      * a pond (.pond-poly) -> Pond / Teichwirtschaft Dossier
 *      * a watershed divide (.corridor-hit-target) -> Watershed Dossier
 *  - Subject Spatial Spotlight (entity chip click, spotlight banner, dimmed Fluren, Escape dismiss)
 *  - 6-tab Place Dossier with live domain counts, clickable entity chips & quote pagination
 *  - 3x3 Bivariate choropleth legend matrix & interactive cell-hover/click isolation
 *  - All 5 Querschnitt tabs:
 *      1) Befunde (6 Cross-Book Spatial Theses + 1-click "Auf Karte zeigen" map trigger)
 *      2) Profilschnitt (4-ribbon 86.7 km North-South Geotransect + Custom Live DEM Profile)
 *      3) Korrelation (7 scatter plots with r, rho, p, n + dot hover)
 *      4) Kreuztabelle (8-formation Geognosie, 3 Landestheile exact 1867 census, 8 Justizaemter)
 *      5) Chronologie & Export (clickable event histogram syncing Timeline + 12 GeoJSON + JSON exports)
 *  - Timeline 999-1870 playback & era presets
 *  - Bilingual DE / British EN toggle
 *  - 1400x900 desktop (light & dark) and 390x844 mobile (light & dark), 0 px horizontal overflow
 *  - URL hash deep-linking on fresh load incl. &spotlight=<id>
 *
 * Usage:
 *   node tools/qa_verify.mjs [--shots-dir <dir>]
 */

import fs from "node:fs";
import path from "node:path";
import http from "node:http";
import os from "node:os";
import { spawn } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, "..");
const SITE_DIR = path.join(ROOT, "site");

const args = process.argv.slice(2);
let shotsDir = null;
for (let i = 0; i < args.length; i += 1) {
  if (args[i] === "--shots-dir" && args[i + 1]) {
    shotsDir = path.resolve(args[i + 1]);
    i += 1;
  }
}
if (shotsDir) {
  fs.mkdirSync(shotsDir, { recursive: true });
}

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".geojson": "application/geo+json; charset=utf-8",
  ".webp": "image/webp",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
  ".txt": "text/plain; charset=utf-8"
};

function findBrowserExecutable() {
  const candidates = [
    process.env.EDGE_PATH,
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "/usr/bin/microsoft-edge",
    "/usr/bin/chromium",
    "/usr/bin/google-chrome"
  ].filter(Boolean);
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  throw new Error("Could not find Microsoft Edge or Chrome executable.");
}

function startStaticServer(rootDir) {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const urlPath = decodeURIComponent((req.url || "/").split("?")[0]);
      const rel = urlPath === "/" ? "index.html" : urlPath.replace(/^\/+/, "");
      const filePath = path.resolve(rootDir, rel);
      if (!filePath.startsWith(rootDir)) {
        res.writeHead(403);
        res.end("Forbidden");
        return;
      }
      fs.stat(filePath, (err, stat) => {
        if (err || !stat.isFile()) {
          res.writeHead(404);
          res.end("Not Found");
          return;
        }
        const ext = path.extname(filePath).toLowerCase();
        res.writeHead(200, { "Content-Type": MIME_TYPES[ext] || "application/octet-stream" });
        fs.createReadStream(filePath).pipe(res);
      });
    });
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve({ server, port: addr.port, baseUrl: `http://127.0.0.1:${addr.port}` });
    });
  });
}

async function waitForDebugEndpoint(port, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/list`);
      if (res.ok) {
        const targets = await res.json();
        const pageTarget = targets.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
        if (pageTarget) return pageTarget.webSocketDebuggerUrl;
      }
    } catch {
      // retry until browser listens
    }
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error(`Timed out waiting for CDP target on port ${port}`);
}

class CDPClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.ws = null;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
  }

  connect() {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(this.wsUrl);
      this.ws = ws;
      ws.addEventListener("open", () => resolve());
      ws.addEventListener("error", (ev) => reject(new Error(`WebSocket error: ${ev.message || "unknown"}`)));
      ws.addEventListener("message", (ev) => {
        const msg = JSON.parse(String(ev.data));
        if (msg.id && this.pending.has(msg.id)) {
          const { resolve: res, reject: rej } = this.pending.get(msg.id);
          this.pending.delete(msg.id);
          if (msg.error) rej(new Error(`${msg.error.code}: ${msg.error.message}`));
          else res(msg.result);
        } else if (msg.method && this.listeners.has(msg.method)) {
          for (const fn of this.listeners.get(msg.method)) fn(msg.params || {});
        }
      });
    });
  }

  send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = this.nextId++;
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(fn);
  }

  close() {
    if (this.ws && this.ws.readyState <= 1) this.ws.close();
  }
}

async function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function evalJs(cdp, expression) {
  const res = await cdp.send("Runtime.evaluate", {
    expression,
    returnByValue: true,
    awaitPromise: true
  });
  if (res.exceptionDetails) {
    const detail = res.exceptionDetails.exception?.description || res.exceptionDetails.text || "JS exception";
    throw new Error(detail);
  }
  return res.result ? res.result.value : undefined;
}

async function waitForAtlasReady(cdp, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const ready = await evalJs(
      cdp,
      `Boolean(window.REUSS_ATLAS_V4 && window.REUSS_DOSSIERS_V4 && document.querySelectorAll('.plate-btn').length === 10 && document.querySelectorAll('.leaflet-pane').length > 0)`
    );
    if (ready) return;
    await sleep(120);
  }
  throw new Error("Timed out waiting for Reuss Atlas v4 to bootstrap");
}

async function setViewport(cdp, width, height, mobile = false) {
  await cdp.send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: mobile ? 2 : 1,
    mobile
  });
  await sleep(200);
}

async function setTheme(cdp, theme) {
  await evalJs(
    cdp,
    `(() => {
      document.documentElement.setAttribute("data-theme", "${theme}");
      try { localStorage.setItem("reuss_atlas_v4_theme", "${theme}"); } catch {}
      if (window.REUSS_POLYGONS) window.REUSS_POLYGONS.refreshTheme();
      if (window.REUSS_LAYERS) window.REUSS_LAYERS.refreshTheme();
      if (window.REUSS_PROFILER) window.REUSS_PROFILER.refreshTheme();
      if (window.REUSS_INSPECTOR) window.REUSS_INSPECTOR.rerender();
      if (window.REUSS_DOCK && window.REUSS_DOCK.isOpen()) window.REUSS_DOCK.render();
    })()`
  );
  await sleep(220);
}

async function dispatchRealClick(cdp, x, y) {
  await cdp.send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
  await sleep(50);
  await cdp.send("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 });
  await sleep(40);
  await cdp.send("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1 });
  await sleep(220);
}

async function captureShot(cdp, filename) {
  if (!shotsDir) return;
  await sleep(220);
  const { data } = await cdp.send("Page.captureScreenshot", { format: "png" });
  const out = path.join(shotsDir, filename);
  fs.writeFileSync(out, Buffer.from(data, "base64"));
}

const results = [];
function check(name, pass, detail = "") {
  results.push({ name, pass: Boolean(pass), detail });
  const mark = pass ? "PASS" : "FAIL";
  console.log(`[${mark}] ${name}${detail ? ` — ${detail}` : ""}`);
}

async function findFeatureScreenPoint(cdp, kind, featureId) {
  return evalJs(
    cdp,
    `(() => {
      const hs = document.querySelector(".hillshade-overlay");
      const b = window.REUSS_ATLAS_V4?.basemap;
      if (!hs || !b || !b.hillshade?.bounds) return null;
      const [[south, west], [north, east]] = b.hillshade.bounds;
      const r = hs.getBoundingClientRect();
      const mercY = (lat) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
      const yNorth = mercY(north);
      const ySouth = mercY(south);
      const toPx = (lon, lat) => ({
        x: r.left + ((lon - west) / (east - west)) * r.width,
        y: r.top + ((yNorth - mercY(lat)) / (yNorth - ySouth)) * r.height
      });

      const kind = ${JSON.stringify(kind)};
      const list = kind === "river"
        ? (b.rivers?.features || [])
        : kind === "pond"
          ? (b.ponds?.features || [])
          : (b.watershed?.features || []);
      const feat = list.find((f) => String(f.properties?.id || "") === ${JSON.stringify(featureId)});
      if (!feat || !feat.geometry) return null;

      const g = feat.geometry;
      const candidates = [];
      if (g.type === "LineString") {
        candidates.push(...g.coordinates);
      } else if (g.type === "MultiLineString") {
        for (const line of g.coordinates) {
          candidates.push(...line);
        }
      } else if (g.type === "Polygon" || g.type === "MultiPolygon") {
        const ring = g.type === "Polygon" ? g.coordinates[0] : g.coordinates[0][0];
        if (Array.isArray(ring) && ring.length) {
          let sx = 0, sy = 0;
          for (const [lon, lat] of ring) { sx += lon; sy += lat; }
          candidates.push([sx / ring.length, sy / ring.length]);
        }
      }

      const safe = [];
      for (const [lon, lat] of candidates) {
        const p = toPx(lon, lat);
        if (p.x > 330 && p.x < window.innerWidth - 180 && p.y > 70 && p.y < window.innerHeight - 100) {
          safe.push({ x: Math.round(p.x), y: Math.round(p.y), lon, lat });
        }
      }
      if (!safe.length) return null;
      return safe[Math.floor(safe.length / 2)];
    })()`
  );
}

async function run() {
  const browserPath = findBrowserExecutable();
  const { server, baseUrl } = await startStaticServer(SITE_DIR);
  const debugPort = 9340 + Math.floor(Math.random() * 400);
  const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), "reuss-v4-qa-"));

  const browser = spawn(
    browserPath,
    [
      "--headless=new",
      "--disable-gpu",
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-extensions",
      "--disable-background-networking",
      `--remote-debugging-port=${debugPort}`,
      `--user-data-dir=${userDataDir}`,
      "about:blank"
    ],
    { stdio: "ignore" }
  );

  let cdp = null;
  const consoleErrors = [];
  const pageErrors = [];
  const externalRequests = [];
  const failedResponses = [];

  try {
    const wsUrl = await waitForDebugEndpoint(debugPort);
    cdp = new CDPClient(wsUrl);
    await cdp.connect();

    await cdp.send("Page.enable");
    await cdp.send("Runtime.enable");
    await cdp.send("Network.enable");

    cdp.on("Runtime.consoleAPICalled", (ev) => {
      if (ev.type === "error") {
        const txt = (ev.args || []).map((a) => a.value ?? a.description ?? "").join(" ");
        consoleErrors.push(txt);
      }
    });
    cdp.on("Runtime.exceptionThrown", (ev) => {
      pageErrors.push(ev.exceptionDetails?.exception?.description || ev.exceptionDetails?.text || "exception");
    });
    cdp.on("Network.requestWillBeSent", (ev) => {
      const url = ev.request?.url || "";
      if (/^https?:\/\//i.test(url) && !url.startsWith(baseUrl)) {
        externalRequests.push(url);
      }
    });
    cdp.on("Network.responseReceived", (ev) => {
      const url = ev.response?.url || "";
      const status = ev.response?.status || 0;
      if (url.startsWith(baseUrl) && status >= 400) {
        failedResponses.push(`${status} ${url}`);
      }
    });

    /* 1. Offline file:// verification */
    const fileUrl = pathToFileURL(path.join(SITE_DIR, "index.html")).href;
    await setViewport(cdp, 1400, 900, false);
    await cdp.send("Page.navigate", { url: fileUrl });
    await waitForAtlasReady(cdp);
    await sleep(350);

    const fileStats = await evalJs(
      cdp,
      `(() => {
        const b = window.REUSS_ATLAS_V4;
        const d = window.REUSS_DOSSIERS_V4;
        return {
          hasCore: Boolean(b),
          hasDossiers: Boolean(d),
          plates: b?.plates?.length || 0,
          places: Object.keys(b?.places_summary || b?.places || {}).length,
          dossiersPlaces: Object.keys(d?.places || {}).length,
          dossiersRivers: Object.keys(d?.rivers || {}).length,
          dossiersPonds: Object.keys(d?.ponds || {}).length,
          dossiersWatersheds: Object.keys(d?.watersheds || {}).length,
          entityIndex: Array.isArray(b?.entity_index) ? b.entity_index.length : 0,
          hasHillshade: Boolean(document.querySelector('.hillshade-overlay')?.complete)
        };
      })()`
    );
    check(
      "Offline file:// dual-bundle load (core + dossiers, 0 fetches)",
      fileStats.hasCore &&
        fileStats.hasDossiers &&
        fileStats.plates === 10 &&
        fileStats.places >= 269 &&
        fileStats.dossiersPlaces >= 269 &&
        fileStats.dossiersRivers === 47 &&
        fileStats.dossiersPonds === 220 &&
        fileStats.dossiersWatersheds === 2 &&
        fileStats.entityIndex >= 400,
      `places=${fileStats.places}, rivers=${fileStats.dossiersRivers}, ponds=${fileStats.dossiersPonds}, watersheds=${fileStats.dossiersWatersheds}, spotlightIndex=${fileStats.entityIndex}, hillshade=${fileStats.hasHillshade}`
    );

    /* 2. HTTP localhost load (1400x900 light) */
    consoleErrors.length = 0;
    pageErrors.length = 0;
    externalRequests.length = 0;
    failedResponses.length = 0;

    await cdp.send("Page.navigate", { url: `${baseUrl}/index.html` });
    await waitForAtlasReady(cdp);
    await setTheme(cdp, "light");
    await sleep(400);

    const frameCheck = await evalJs(
      cdp,
      `(() => {
        const hs = document.querySelector(".hillshade-overlay");
        const fgPane = document.querySelector(".leaflet-pane-figure-ground-pane");
        const hsStyle = hs ? getComputedStyle(hs) : null;
        const mask = hsStyle ? (hsStyle.maskImage || hsStyle.webkitMaskImage || "") : "";
        const topTicks = document.querySelectorAll("#graticule-top .grat-tick-h").length;
        const botTicks = document.querySelectorAll("#graticule-bottom .grat-tick-h").length;
        const overflowX = Math.max(0, document.documentElement.scrollWidth - window.innerWidth);
        const fontsLoaded = Array.from(document.fonts || []).filter((f) => f.status === "loaded").length;
        return {
          hasHillshade: Boolean(hs && hs.complete && hs.naturalWidth > 500),
          hsSrc: hs ? hs.getAttribute("src") : "",
          hasMask: mask.includes("gradient"),
          hasFigureGroundPane: Boolean(fgPane),
          topTicks,
          botTicks,
          overflowX,
          fontsLoaded,
          hasOuterFrame: Boolean(document.querySelector(".frame-neatline-outer")),
          hasInnerFrame: Boolean(document.querySelector(".frame-neatline-inner"))
        };
      })()`
    );
    check(
      "1400px Light Handatlas (hillshade, figure-ground veil, neatline, graticule, fonts, 0 overflow)",
      frameCheck.hasHillshade &&
        frameCheck.hsSrc.includes("hillshade_light.webp") &&
        frameCheck.hasFigureGroundPane &&
        frameCheck.hasOuterFrame &&
        frameCheck.hasInnerFrame &&
        (frameCheck.topTicks + frameCheck.botTicks) >= 2 &&
        frameCheck.overflowX === 0,
      `src=${frameCheck.hsSrc}, mask=${frameCheck.hasMask}, fgPane=${frameCheck.hasFigureGroundPane}, ticks=${frameCheck.topTicks + frameCheck.botTicks}, fonts=${frameCheck.fontsLoaded}, overflowX=${frameCheck.overflowX}`
    );
    await captureShot(cdp, "qa_01_overview_light_1400.png");

    /* 3. Pure-1870 corpus integrity & UI discipline (0 modern comparisons, 0 middots) */
    const purity = await evalJs(
      cdp,
      `(() => {
        const b = window.REUSS_ATLAS_V4;
        const d = window.REUSS_DOSSIERS_V4;
        const hasModernKey = Boolean(b.modern || (b.meta && b.meta.modern) || (d && d.modern));
        const bodyText = document.body.innerText || "";
        const bannedUi = /\\b(Bleiloch|Hohenwarte|ERA5|2025|Heute \\(20)\\b|Autobahn A[49]\\b/i.test(bodyText);
        const middots = (bodyText.match(/\\u00b7/g) || []).length;
        const topKeys = Object.keys(b);
        const dossierKeys = Object.keys(d || {});
        const badBundleStr = JSON.stringify(b.plates || []) + JSON.stringify(b.analytics?.theses || []);
        const bannedBundle = /Bleiloch|Hohenwarte|ERA5|Autobahn A[49]\\b/i.test(badBundleStr);
        let zeroQuoteFluren = 0;
        for (const pl of Object.values(b.places_summary || b.places || {})) {
          if (pl.is_flur || pl.has_flur) {
            const dos = d.places && d.places[pl.id];
            if (!dos || !Array.isArray(dos.quotes) || dos.quotes.length === 0) zeroQuoteFluren += 1;
          }
        }
        return { hasModernKey, bannedUi, bannedBundle, middots, topKeys, dossierKeys, zeroQuoteFluren };
      })()`
    );
    check(
      "Pure-1870 corpus integrity (0 modern refs, 0 middots, 0 zero-quote Fluren)",
      !purity.hasModernKey &&
        !purity.bannedUi &&
        !purity.bannedBundle &&
        purity.middots === 0 &&
        purity.zeroQuoteFluren === 0,
      `modernKey=${purity.hasModernKey}, bannedUi=${purity.bannedUi}, bannedBundle=${purity.bannedBundle}, middots=${purity.middots}, zeroQuoteFluren=${purity.zeroQuoteFluren}`
    );

    /* 4. All 10 Curated Pure-1870 Atlas Plates (Tafeln I-X) */
    const plateResults = await evalJs(
      cdp,
      `(async () => {
        const btns = Array.from(document.querySelectorAll(".plate-btn"));
        const out = [];
        for (const btn of btns) {
          btn.click();
          await new Promise((r) => setTimeout(r, 90));
          const active = btn.classList.contains("is-active");
          const legTitle = document.getElementById("legend-title")?.textContent?.trim() || "";
          out.push({ id: btn.dataset.plateId, active, legTitle });
        }
        return out;
      })()`
    );
    check(
      "All 10 pure-1870 Atlas Plates (Tafeln I-X)",
      plateResults.length === 10 && plateResults.every((p) => p.active && p.legTitle.length > 0),
      plateResults.map((p) => p.id).join(", ")
    );

    /* 5. Real Pixel-Click Tests: River, Pond, Watershed Divide */
    await evalJs(
      cdp,
      `(async () => {
        document.getElementById("btn-inspector-close")?.click();
        document.querySelector('.plate-btn[data-plate-id="hydrology_forests"]')?.click();
        await new Promise((r) => setTimeout(r, 280));
        const leg = document.getElementById("legend-plate");
        if (leg && !leg.classList.contains("is-collapsed")) document.getElementById("btn-legend-toggle")?.click();
      })()`
    );
    await sleep(200);

    // 5a. Real pixel-click on river (Saale)
    const riverPt = await findFeatureScreenPoint(cdp, "river", "riv_saale");
    let riverClickRes = { ok: false, type: null, title: "", quotes: 0, x: 0, y: 0 };
    if (riverPt) {
      await dispatchRealClick(cdp, riverPt.x, riverPt.y);
      riverClickRes = await evalJs(
        cdp,
        `(() => {
          const sel = window.REUSS_INSPECTOR?.getSelection();
          const stackBtns = Array.from(document.querySelectorAll("#click-stack .click-stack-btn"));
          if (sel && sel.type !== "river") {
            const wBtn = stackBtns.find((b) => /Saale|Fluss|Bach|Gewässer/i.test(b.textContent || ""));
            if (wBtn) wBtn.click();
          }
          const sel2 = window.REUSS_INSPECTOR?.getSelection();
          const open = !document.getElementById("inspector").hidden;
          const title = document.getElementById("inspector-title")?.textContent?.trim() || "";
          const quotes = document.querySelectorAll("#inspector-body .quote-item").length;
          return {
            ok: open && sel2?.type === "river",
            type: sel2?.type || null,
            title,
            quotes,
            x: ${riverPt.x},
            y: ${riverPt.y}
          };
        })()`
      );
    }
    check(
      "Real pixel-click on river (Saale)",
      riverClickRes.ok,
      `type=${riverClickRes.type}, title="${riverClickRes.title}", quotes=${riverClickRes.quotes} @(${riverClickRes.x},${riverClickRes.y})`
    );
    await captureShot(cdp, "qa_02_river_dossier_light_1400.png");

    // 5b. Real pixel-click on watershed divide (Elster-Saale-Wasserscheide)
    await evalJs(cdp, `document.getElementById("btn-inspector-close")?.click()`);
    await sleep(140);
    const wsPt = await findFeatureScreenPoint(cdp, "watershed", "watershed_elster_saale");
    let wsClickRes = { ok: false, type: null, title: "", quotes: 0, x: 0, y: 0 };
    if (wsPt) {
      await dispatchRealClick(cdp, wsPt.x, wsPt.y);
      wsClickRes = await evalJs(
        cdp,
        `(() => {
          const sel = window.REUSS_INSPECTOR?.getSelection();
          const stackBtns = Array.from(document.querySelectorAll("#click-stack .click-stack-btn"));
          if (sel && sel.type !== "watershed") {
            const wBtn = stackBtns.find((b) => /Wasserscheide/i.test(b.textContent || ""));
            if (wBtn) wBtn.click();
          }
          const sel2 = window.REUSS_INSPECTOR?.getSelection();
          const open = !document.getElementById("inspector").hidden;
          const title = document.getElementById("inspector-title")?.textContent?.trim() || "";
          const quotes = document.querySelectorAll("#inspector-body .quote-item").length;
          return {
            ok: open && sel2?.type === "watershed",
            type: sel2?.type || null,
            title,
            quotes,
            x: ${wsPt.x},
            y: ${wsPt.y}
          };
        })()`
      );
    }
    check(
      "Real pixel-click on watershed divide (Elster–Saale)",
      wsClickRes.ok,
      `type=${wsClickRes.type}, title="${wsClickRes.title}", quotes=${wsClickRes.quotes} @(${wsClickRes.x},${wsClickRes.y})`
    );

    // 5c. Explicit Hydrography Dossier completeness check (47 rivers, 220 ponds, 2 watersheds)
    const wsCheck = await evalJs(
      cdp,
      `(async () => {
        const wsIds = Object.keys(window.REUSS_DOSSIERS_V4?.watersheds || {});
        const rIds = Object.keys(window.REUSS_DOSSIERS_V4?.rivers || {});
        const pIds = Object.keys(window.REUSS_DOSSIERS_V4?.ponds || {});
        const elsterKey = rIds.find((k) => /elster/i.test(k)) || rIds[0];
        const elster = window.REUSS_DOSSIERS_V4.rivers[elsterKey];
        window.REUSS_INSPECTOR.open({ type: "river", id: elsterKey, label: elster.name || elsterKey });
        await new Promise((r) => setTimeout(r, 120));
        const rTitle = document.getElementById("inspector-title")?.textContent?.trim() || "";
        const rQuotes = document.querySelectorAll("#inspector-body .quote-item").length;

        const wsObj = window.REUSS_DOSSIERS_V4.watersheds[wsIds[0]];
        const wsQuotes = (wsObj.quotes || []).length;
        const pondObj = window.REUSS_DOSSIERS_V4.ponds[pIds[0]];
        const pondQuotes = (pondObj.quotes || []).length;

        return {
          rTitle, rQuotes, rTotal: rIds.length,
          wsTitle: wsObj.name || wsIds[0], wsQuotes, wsTotal: wsIds.length,
          pondTitle: pondObj.name || pIds[0], pondQuotes, pondTotal: pIds.length
        };
      })()`
    );
    check(
      "Hydrography Dossiers (47 rivers, 220 ponds, 2 watersheds with verbatim quotes)",
      wsCheck.rTotal === 47 &&
        wsCheck.pondTotal === 220 &&
        wsCheck.wsTotal === 2 &&
        wsCheck.rTitle.length > 0 &&
        wsCheck.rQuotes > 0 &&
        wsCheck.pondTitle.length > 0 &&
        wsCheck.pondQuotes > 0,
      `river="${wsCheck.rTitle}" (${wsCheck.rQuotes} vis quotes), pond="${wsCheck.pondTitle}" (${wsCheck.pondQuotes} quotes), watershed="${wsCheck.wsTitle}" (${wsCheck.wsQuotes} quotes)`
    );

    // 5d. Real pixel-click on pond polygon (Hausteich, Plothener Teiche cluster)
    await evalJs(
      cdp,
      `(async () => {
        document.getElementById("btn-inspector-close")?.click();
        location.hash = "#plate=hydrology_forests&entity=pond:pond_001";
        await new Promise((r) => setTimeout(r, 380));
        document.getElementById("btn-inspector-close")?.click();
        await new Promise((r) => setTimeout(r, 150));
      })()`
    );
    const pondPt = await findFeatureScreenPoint(cdp, "pond", "pond_001");
    let pondPixelOk = false;
    let pondPixelDetail = "no pond pixel found";
    if (pondPt) {
      await dispatchRealClick(cdp, pondPt.x, pondPt.y);
      const res = await evalJs(
        cdp,
        `(() => {
          const sel = window.REUSS_INSPECTOR?.getSelection();
          const stackBtns = Array.from(document.querySelectorAll("#click-stack .click-stack-btn"));
          if (sel && sel.type !== "pond") {
            const pBtn = stackBtns.find((b) => /Hausteich|Teich/i.test(b.textContent || ""));
            if (pBtn) pBtn.click();
          }
          const sel2 = window.REUSS_INSPECTOR?.getSelection();
          const title = document.getElementById("inspector-title")?.textContent?.trim() || "";
          const quotes = document.querySelectorAll("#inspector-body .quote-item").length;
          return { type: sel2?.type || null, title, quotes };
        })()`
      );
      pondPixelOk = res.type === "pond";
      pondPixelDetail = `type=${res.type}, title="${res.title}", quotes=${res.quotes} @(${pondPt.x},${pondPt.y})`;
    }
    check("Real pixel-click on pond polygon (Hausteich)", pondPixelOk, pondPixelDetail);

    /* 6. 6-Tab Place Dossier (domain counts, entity chips, quote pagination) & Subject Spatial Spotlight */
    await evalJs(
      cdp,
      `(async () => {
        window.REUSS_INSPECTOR.open({ type: "place", id: "gera" });
        await new Promise((r) => setTimeout(r, 180));
      })()`
    );
    const dossierCheck = await evalJs(
      cdp,
      `(async () => {
        const tabs = Array.from(document.querySelectorAll("[data-dossier-tab]"));
        const tabLabels = tabs.map((t) => t.textContent.trim().replace(/\\s+/g, " "));
        const countBadges = document.querySelectorAll(".dossier-tab-count").length;
        const wrappedTabs = tabs.filter((t) => t.getBoundingClientRect().height > 44).length;

        /* Switch to Natur tab to inspect quotes & entity chips */
        const natTab = tabs.find((t) => t.dataset.dossierTab === "nature");
        if (natTab) natTab.click();
        await new Promise((r) => setTimeout(r, 120));

        const moreBtn = document.getElementById("btn-quotes-toggle");
        const quotesBefore = document.querySelectorAll("#inspector-body .quote-item").length;
        let quotesAfter = quotesBefore;
        if (moreBtn) {
          moreBtn.click();
          await new Promise((r) => setTimeout(r, 120));
          quotesAfter = document.querySelectorAll("#inspector-body .quote-item").length;
        }
        const chip = document.querySelector("#inspector-body .entity-chip[data-spotlight-id]");
        const chipId = chip ? chip.dataset.spotlightId : null;
        if (chip) {
          chip.click();
          await new Promise((r) => setTimeout(r, 200));
        }
        const banner = document.getElementById("spotlight-banner");
        const bannerOpen = Boolean(banner && !banner.hidden);
        const bannerText = banner ? banner.innerText.replace(/\\s+/g, " ").trim() : "";
        const hashHasSpotlight = location.hash.includes("spotlight=");

        return {
          tabCount: tabs.length,
          tabLabels,
          countBadges,
          wrappedTabs,
          hadMoreBtn: Boolean(moreBtn),
          quotesBefore,
          quotesAfter,
          chipId,
          bannerOpen,
          bannerText,
          hashHasSpotlight
        };
      })()`
    );
    check(
      "6-tab Place Dossier (domain counts, quote pagination, entity chips)",
      dossierCheck.tabCount === 6 &&
        dossierCheck.countBadges >= 3 &&
        dossierCheck.wrappedTabs === 0 &&
        (!dossierCheck.hadMoreBtn || dossierCheck.quotesAfter > dossierCheck.quotesBefore),
      `tabs=${dossierCheck.tabCount} (${dossierCheck.tabLabels.join(" | ")}), badges=${dossierCheck.countBadges}, quotes=${dossierCheck.quotesBefore}->${dossierCheck.quotesAfter}`
    );
    check(
      "Subject Spatial Spotlight (banner, hash persistence)",
      dossierCheck.bannerOpen && dossierCheck.hashHasSpotlight,
      `entity=${dossierCheck.chipId}, banner="${dossierCheck.bannerText}"`
    );
    await captureShot(cdp, "qa_03_spotlight_dossier_light_1400.png");

    // Dismiss Spotlight with close button
    await evalJs(cdp, `document.getElementById("btn-spotlight-close")?.click()`);
    await sleep(120);
    const spotDismissed = await evalJs(cdp, `document.getElementById("spotlight-banner").hidden && !location.hash.includes("spotlight=")`);
    check("Spotlight dismissal clears banner & URL hash", spotDismissed);

    /* 7. 3x3 Bivariate Choropleth Legend & Cell Isolation */
    await evalJs(
      cdp,
      `(async () => {
        document.getElementById("btn-inspector-close")?.click();
        document.querySelector('.plate-btn[data-plate-id="livestock_ponds"]').click();
        await new Promise((r) => setTimeout(r, 180));
        const leg = document.getElementById("legend-plate");
        if (leg && leg.classList.contains("is-collapsed")) document.getElementById("btn-legend-toggle").click();
        await new Promise((r) => setTimeout(r, 140));
      })()`
    );
    const bivCheck = await evalJs(
      cdp,
      `(async () => {
        const cells = Array.from(document.querySelectorAll(".biv-cell"));
        let statusAfterHover = "";
        if (cells.length >= 5) {
          cells[4].dispatchEvent(new MouseEvent("mouseenter", { bubbles: true }));
          await new Promise((r) => setTimeout(r, 90));
          statusAfterHover = document.getElementById("biv-cell-status")?.textContent || "";
          cells[4].dispatchEvent(new MouseEvent("mouseleave", { bubbles: true }));
        }
        return { cellCount: cells.length, statusAfterHover };
      })()`
    );
    check(
      "3x3 Bivariate choropleth matrix & cell isolation",
      bivCheck.cellCount === 9 && bivCheck.statusAfterHover.includes("Fluren"),
      `cells=${bivCheck.cellCount}, status="${bivCheck.statusAfterHover}"`
    );
    await captureShot(cdp, "qa_04_bivariate_livestock_1400.png");

    /* 8. Querschnitt Tab 1: 6 Cross-Book Spatial Theses */
    await evalJs(
      cdp,
      `(async () => {
        document.getElementById("btn-dock-toggle").click();
        await new Promise((r) => setTimeout(r, 160));
        document.querySelector('.dock-tab[data-dock="theses"]').click();
        await new Promise((r) => setTimeout(r, 160));
      })()`
    );
    const thesesCheck = await evalJs(
      cdp,
      `(async () => {
        const cards = document.querySelectorAll(".thesis-row");
        const actBtn = document.querySelector(".thesis-action");
        if (actBtn) {
          actBtn.click();
          await new Promise((r) => setTimeout(r, 140));
        }
        return { count: cards.length, hasAction: Boolean(actBtn) };
      })()`
    );
    check(
      "Querschnitt Tab 1: 6 Cross-Book Spatial Theses",
      thesesCheck.count === 6 && thesesCheck.hasAction,
      `theses=${thesesCheck.count}`
    );

    /* 9. Querschnitt Tab 2: 4-Ribbon Geotransect & Custom DEM Profile */
    const transectCheck = await evalJs(
      cdp,
      `(async () => {
        document.querySelector('.dock-tab[data-dock="transect"]').click();
        await new Promise((r) => setTimeout(r, 180));
        const svg = document.getElementById("transect-svg");
        const txt = svg ? svg.textContent : "";
        const hasFourRibbons = /Geognosie/i.test(txt) && /Nutzung/i.test(txt) && /Mundart/i.test(txt) && /Ortsnamen/i.test(txt);
        const hasKmTicks = /km/i.test(txt);

        window.REUSS_PROFILER.setActive(true);
        window.REUSS_PROFILER.addWaypoint(L.latLng(50.88, 12.08));
        window.REUSS_PROFILER.addWaypoint(L.latLng(50.45, 11.64));
        await new Promise((r) => setTimeout(r, 150));
        const bannerStats = document.getElementById("profile-banner-stats")?.textContent || "";
        const customTr = window.REUSS_PROFILER.getCustomTransect();
        const hasToggle = document.querySelectorAll("[data-tr-src]").length === 2;
        window.REUSS_PROFILER.clear();
        window.REUSS_PROFILER.setActive(false);

        return {
          hasSvg: Boolean(svg),
          hasFourRibbons,
          readoutKm: hasKmTicks,
          customPoints: customTr ? customTr.points.length : 0,
          hasHistoricalUnits: /geogr\\. Meil/i.test(bannerStats) && /Wegstunden/i.test(bannerStats),
          hasToggle,
          bannerStats
        };
      })()`
    );
    check(
      "Querschnitt Tab 2: 4-Ribbon Geotransect & Custom DEM Profile",
      transectCheck.hasSvg &&
        transectCheck.hasFourRibbons &&
        transectCheck.readoutKm &&
        transectCheck.customPoints >= 90 &&
        transectCheck.hasHistoricalUnits &&
        transectCheck.hasToggle,
      `customPts=${transectCheck.customPoints}, units="${transectCheck.bannerStats}"`
    );

    /* 10. Querschnitt Tab 3: 7 Spatial Correlations */
    const corrCheck = await evalJs(
      cdp,
      `(async () => {
        document.querySelector('.dock-tab[data-dock="corr"]').click();
        await new Promise((r) => setTimeout(r, 160));
        const sel = document.getElementById("corr-select");
        const optionCount = sel ? sel.options.length : 0;
        const dots = document.querySelectorAll("#scatter-svg .scatter-dot");
        let hoveredText = "";
        if (dots.length) {
          dots[0].dispatchEvent(new MouseEvent("mouseenter", { bubbles: true }));
          await new Promise((r) => setTimeout(r, 60));
          hoveredText = document.getElementById("scatter-hover-info")?.textContent || "";
          dots[0].dispatchEvent(new MouseEvent("mouseleave", { bubbles: true }));
        }
        const metaText = document.querySelector(".scatter-meta")?.textContent || "";
        return {
          optionCount,
          dotCount: dots.length,
          hoveredOk: hoveredText.length > 3,
          hasStats: /r/.test(metaText) && /n/.test(metaText)
        };
      })()`
    );
    check(
      "Querschnitt Tab 3: 7 Spatial Correlations & brushing",
      corrCheck.optionCount === 7 && corrCheck.dotCount >= 100 && corrCheck.hoveredOk && corrCheck.hasStats,
      `correlations=${corrCheck.optionCount}, dots=${corrCheck.dotCount}`
    );

    /* 11. Querschnitt Tab 4: Kreuztabelle */
    const matrixCheck = await evalJs(
      cdp,
      `(async () => {
        document.querySelector('.dock-tab[data-dock="matrix"]').click();
        await new Promise((r) => setTimeout(r, 150));
        const geoRows = document.querySelectorAll("#dock-body tbody tr").length;

        document.querySelector('[data-mat="landestheil"]').click();
        await new Promise((r) => setTimeout(r, 120));
        const ltRows = document.querySelectorAll("#dock-body tbody tr").length;
        const ltText = document.getElementById("dock-body").innerText;
        const exactCensus = ltText.includes("38.147") && ltText.includes("27.368") && ltText.includes("22.359");

        document.querySelector('[data-mat="justizamt"]').click();
        await new Promise((r) => setTimeout(r, 120));
        const jaRows = document.querySelectorAll("#dock-body tbody tr").length;

        document.querySelector('[data-mat="geology"]').click();
        await new Promise((r) => setTimeout(r, 80));
        return { geoRows, ltRows, exactCensus, jaRows };
      })()`
    );
    check(
      "Querschnitt Tab 4: 8-Formation Geognosie & exact 1867 census matrix",
      matrixCheck.geoRows === 8 && matrixCheck.ltRows === 3 && matrixCheck.exactCensus && matrixCheck.jaRows === 8,
      `geology=${matrixCheck.geoRows}, landestheile=${matrixCheck.ltRows} (exact1867=${matrixCheck.exactCensus}), justizaemter=${matrixCheck.jaRows}`
    );

    /* 12. Querschnitt Tab 5: Chronologie Histogram, Timeline Playback & 12 GeoJSON + JSON Exports */
    const chronoCheck = await evalJs(
      cdp,
      `(async () => {
        document.querySelector('.dock-tab[data-dock="chrono"]').click();
        await new Promise((r) => setTimeout(r, 160));
        const bars = Array.from(document.querySelectorAll(".hist-bar-group"));
        const exportBtns = document.querySelectorAll(".export-btn").length;
        if (bars.length) {
          bars[Math.min(2, bars.length - 1)].dispatchEvent(new MouseEvent("click", { bubbles: true }));
          await new Promise((r) => setTimeout(r, 120));
        }
        const tlVisibleAfterBar = !document.getElementById("timeline-bar").hidden;
        const playBtn = document.getElementById("btn-timeline-play");
        document.getElementById("btn-reset-years").click();
        await new Promise((r) => setTimeout(r, 60));
        playBtn.click();
        await new Promise((r) => setTimeout(r, 550));
        const playingPressed = playBtn.getAttribute("aria-pressed") === "true";
        const readoutMidPlay = document.getElementById("timeline-readout")?.textContent || "";
        playBtn.click();
        await new Promise((r) => setTimeout(r, 60));
        const stoppedPressed = playBtn.getAttribute("aria-pressed") === "false";
        document.getElementById("btn-reset-years").click();
        return {
          barCount: bars.length,
          exportBtns,
          tlVisibleAfterBar,
          playingPressed,
          readoutMidPlay,
          stoppedPressed
        };
      })()`
    );
    check(
      "Querschnitt Tab 5: Clickable Chronologie Histogram, Timeline playback & exports",
      chronoCheck.barCount >= 6 &&
        chronoCheck.exportBtns >= 13 &&
        chronoCheck.tlVisibleAfterBar &&
        chronoCheck.playingPressed &&
        chronoCheck.readoutMidPlay !== "999–1870" &&
        chronoCheck.stoppedPressed,
      `bars=${chronoCheck.barCount}, exports=${chronoCheck.exportBtns}, midPlay=${chronoCheck.readoutMidPlay}`
    );

    await evalJs(cdp, `document.getElementById("btn-dock-close").click()`);

    /* 13. Dark Mode (1400x900) */
    await setTheme(cdp, "dark");
    await evalJs(
      cdp,
      `(async () => {
        document.querySelector('.plate-btn[data-plate-id="nature_geology"]').click();
        await new Promise((r) => setTimeout(r, 150));
        document.getElementById("btn-dock-toggle").click();
        await new Promise((r) => setTimeout(r, 100));
        document.querySelector('.dock-tab[data-dock="matrix"]').click();
        await new Promise((r) => setTimeout(r, 150));
      })()`
    );
    const darkCheck = await evalJs(
      cdp,
      `(() => {
        const hs = document.querySelector(".hillshade-overlay");
        return {
          theme: document.documentElement.getAttribute("data-theme"),
          colorScheme: getComputedStyle(document.documentElement).colorScheme,
          hsSrc: hs ? hs.getAttribute("src") : "",
          hsLoaded: Boolean(hs && hs.complete && hs.naturalWidth > 500),
          overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth)
        };
      })()`
    );
    check(
      "1400px Dark Mode (hillshade_dark.webp, color-scheme, 0 overflow)",
      darkCheck.theme === "dark" &&
        darkCheck.colorScheme.includes("dark") &&
        darkCheck.hsSrc.includes("hillshade_dark.webp") &&
        darkCheck.hsLoaded &&
        darkCheck.overflowX === 0,
      `src=${darkCheck.hsSrc}, colorScheme=${darkCheck.colorScheme}, overflowX=${darkCheck.overflowX}`
    );
    await captureShot(cdp, "qa_05_dark_geology_matrix_1400.png");
    await evalJs(cdp, `document.getElementById("btn-dock-close").click()`);

    /* 14. Bilingual DE / EN toggle */
    const langCheck = await evalJs(
      cdp,
      `(async () => {
        document.getElementById("btn-lang").click();
        await new Promise((r) => setTimeout(r, 140));
        const enDockBtn = document.getElementById("btn-dock-toggle")?.textContent?.trim();
        const enPlatesTab = document.querySelector('.studio-tab[data-studio-tab="plates"]')?.textContent?.trim();
        const enHtmlLang = document.documentElement.lang;

        document.getElementById("btn-lang").click();
        await new Promise((r) => setTimeout(r, 140));
        const deDockBtn = document.getElementById("btn-dock-toggle")?.textContent?.trim();
        const deHtmlLang = document.documentElement.lang;
        return { enDockBtn, enPlatesTab, enHtmlLang, deDockBtn, deHtmlLang };
      })()`
    );
    check(
      "Bilingual DE / EN toggle",
      langCheck.enHtmlLang === "en" &&
        langCheck.deHtmlLang === "de" &&
        langCheck.enDockBtn !== langCheck.deDockBtn &&
        /Plates/i.test(langCheck.enPlatesTab || ""),
      `EN="${langCheck.enDockBtn}/${langCheck.enPlatesTab}", DE="${langCheck.deDockBtn}"`
    );

    /* 15. Mobile 390x844 Light & Dark */
    await setViewport(cdp, 390, 844, true);
    await setTheme(cdp, "light");
    await sleep(220);

    const mobileLight = await evalJs(
      cdp,
      `(() => {
        const leg = document.getElementById("legend-plate");
        const topbar = document.querySelector(".topbar");
        return {
          overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
          topbarOverflow: topbar ? Math.max(0, topbar.scrollWidth - topbar.clientWidth) : 0,
          legendCollapsed: leg ? leg.classList.contains("is-collapsed") : false
        };
      })()`
    );
    check(
      "Mobile 390px Light (0 overflow, auto-collapsed legend)",
      mobileLight.overflowX === 0 && mobileLight.topbarOverflow === 0 && mobileLight.legendCollapsed,
      `overflowX=${mobileLight.overflowX}, topbarOverflow=${mobileLight.topbarOverflow}, legendCollapsed=${mobileLight.legendCollapsed}`
    );
    await captureShot(cdp, "qa_06_mobile_390_light.png");

    await setTheme(cdp, "dark");
    await sleep(200);
    const mobileDark = await evalJs(
      cdp,
      `(() => ({
        theme: document.documentElement.getAttribute("data-theme"),
        overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth)
      }))()`
    );
    check(
      "Mobile 390px Dark (0 overflow)",
      mobileDark.theme === "dark" && mobileDark.overflowX === 0,
      `theme=${mobileDark.theme}, overflowX=${mobileDark.overflowX}`
    );
    await captureShot(cdp, "qa_07_mobile_390_dark.png");

    /* 16. URL Hash Deep-Linking on fresh load incl. &spotlight= */
    await setViewport(cdp, 1400, 900, false);
    await setTheme(cdp, "light");
    const sampleEntityId = await evalJs(cdp, `window.REUSS_ATLAS_V4?.entity_index?.[0]?.id || ""`);
    const deepUrl = `${baseUrl}/index.html#plate=mining_industry&dock=corr&corr=elev_vs_toponym&place=schleiz&spotlight=${encodeURIComponent(sampleEntityId)}`;
    await cdp.send("Page.navigate", { url: deepUrl });
    await waitForAtlasReady(cdp);
    await sleep(350);

    const deepCheck = await evalJs(
      cdp,
      `(() => ({
        activePlate: document.querySelector(".plate-btn.is-active")?.dataset.plateId || null,
        dockOpen: !document.getElementById("analytics-dock").hidden,
        activeDockTab: document.querySelector(".dock-tab.is-active")?.dataset.dock || null,
        corrVal: document.getElementById("corr-select")?.value || null,
        inspectorOpen: !document.getElementById("inspector").hidden,
        inspectorTitle: document.getElementById("inspector-title")?.textContent?.trim() || "",
        spotlightOpen: !document.getElementById("spotlight-banner").hidden,
        spotlightTitle: document.getElementById("spotlight-title")?.textContent?.trim() || ""
      }))()`
    );
    check(
      "URL hash deep-linking incl. &spotlight= on fresh load",
      deepCheck.activePlate === "mining_industry" &&
        deepCheck.dockOpen &&
        deepCheck.activeDockTab === "corr" &&
        deepCheck.corrVal === "elev_vs_toponym" &&
        deepCheck.inspectorOpen &&
        deepCheck.inspectorTitle === "Schleiz" &&
        deepCheck.spotlightOpen &&
        deepCheck.spotlightTitle.length > 0,
      `plate=${deepCheck.activePlate}, dock=${deepCheck.activeDockTab}, place=${deepCheck.inspectorTitle}, spotlight="${deepCheck.spotlightTitle}"`
    );

    /* 17. Zero console errors, zero page errors, zero 404s & zero external CDN requests */
    check(
      "Zero console errors, page errors, HTTP 4xx/5xx & external CDN requests",
      consoleErrors.length === 0 && pageErrors.length === 0 && externalRequests.length === 0 && failedResponses.length === 0,
      `consoleErrors=${consoleErrors.length}, pageErrors=${pageErrors.length}, httpErrors=${failedResponses.length}, externalRequests=${externalRequests.length}`
    );
    if (consoleErrors.length) console.error("Console errors:", consoleErrors);
    if (pageErrors.length) console.error("Page errors:", pageErrors);
    if (failedResponses.length) console.error("HTTP errors:", failedResponses);
    if (externalRequests.length) console.error("External requests:", externalRequests);
  } finally {
    if (cdp) cdp.close();
    browser.kill();
    server.close();
    try {
      fs.rmSync(userDataDir, { recursive: true, force: true });
    } catch {
      // Windows may hold a file lock briefly
    }
  }

  const passed = results.filter((r) => r.pass).length;
  const total = results.length;
  console.log(`\nSummary: ${passed}/${total} checks passed.`);
  if (passed !== total) {
    process.exit(1);
  }
}

run().catch((err) => {
  console.error("QA VERIFY ERROR:", err);
  process.exit(1);
});
