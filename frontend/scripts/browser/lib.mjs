// Shared driver for the Kavach browser regression suites. Plain Node (>= 22) and a local Chrome over the DevTools
// protocol: no test framework and no extra dependency. Everything is configured with environment variables and
// every generated file (Chrome profile, screenshots, results) goes to a temporary directory outside the repository.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
/** The repository root, found from this file (frontend/scripts/browser). */
export const REPO = path.resolve(HERE, "../../..");

export const FRONT = process.env.KAVACH_FRONTEND_URL ?? "http://localhost:54673";
export const BACK = process.env.KAVACH_API_URL ?? "http://127.0.0.1:54672";
const OUT = process.env.KAVACH_BROWSER_OUT ?? path.join(os.tmpdir(), "kavach-browser");
export const SHOTS = process.env.KAVACH_SHOTS_DIR ?? path.join(OUT, "shots");
export const RESULTS = path.join(OUT, "results");
const PROFILE = path.join(OUT, "chrome-profile");
const PORT = Number(process.env.KAVACH_CDP_PORT ?? 9567);
/** Synthetic evaluation images that ship with the backend tests. */
export const IMAGES = path.join(REPO, "backend/tests/ai/eval/images");
export const FIXTURES = JSON.parse(fs.readFileSync(path.join(HERE, "fixtures.json"), "utf8"));

const CHROME_CANDIDATES = [
  process.env.CHROME_PATH,
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
].filter(Boolean);

export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// ---- optional local backend (mock AI, in-memory storage, no credentials) ------------------------------------------

let backend = null;
/**
 * Starts the backend in mock and memory mode when KAVACH_START_BACKEND=1. It runs from a temporary working directory
 * with a minimal environment, so no .env file and no database or AI credentials are picked up. Suites that restart
 * the backend (to show expiry or an outage) need this.
 */
export const controlsBackend = process.env.KAVACH_START_BACKEND === "1";
// Never leave a backend or Chrome behind, also when a suite stops on an error.
process.on("exit", () => {
  backend?.kill();
  chrome?.kill();
});
export async function startBackend() {
  if (!controlsBackend) return false;
  const backendDir = process.env.KAVACH_BACKEND_DIR ?? path.join(REPO, "backend");
  const python = process.env.KAVACH_BACKEND_PYTHON ?? path.join(backendDir, ".venv/bin/python");
  const cwd = path.join(OUT, "backend-cwd");
  fs.mkdirSync(cwd, { recursive: true });
  const port = new URL(BACK).port || "80";
  const env = {
    PATH: process.env.PATH ?? "/usr/bin:/bin",
    HOME: OUT,
    PYTHONPATH: backendDir,
    AI_PROVIDER: "mock",
    PERSISTENCE_MODE: "memory",
    PROMPT_VERSION: "v1",
    COMPLAINT_PROMPT_VERSION: "v1",
    APP_ENV: "local",
    LOG_LEVEL: "WARNING",
    CORS_ORIGINS: JSON.stringify([new URL(FRONT).origin]),
  };
  const log = fs.openSync(path.join(OUT, "backend.log"), "a");
  backend = spawn(python, ["-m", "uvicorn", "app.main:create_app", "--factory", "--host", new URL(BACK).hostname, "--port", port, "--log-level", "warning"], {
    cwd,
    env,
    stdio: ["ignore", log, log],
  });
  for (let i = 0; i < 80; i += 1) {
    try {
      if ((await fetch(`${BACK}/health`)).ok) return true;
    } catch {
      // not up yet
    }
    await sleep(250);
  }
  return false;
}
export async function stopBackend() {
  if (!backend) return;
  backend.kill();
  backend = null;
  for (let i = 0; i < 40; i += 1) {
    try {
      await fetch(`${BACK}/health`);
      await sleep(250);
    } catch {
      return;
    }
  }
}

// ---- Chrome -------------------------------------------------------------------------------------------------------

let chrome = null;
let browserWs = null;
let browserId = 0;
const browserPending = new Map();
const LOOPBACK = new Set(["localhost", "127.0.0.1", "::1", "[::1]"]);
/**
 * Refuses to run against anything but a loopback frontend and a loopback backend in mock AI mode. The suites never
 * reach a live AI provider, a hosted database or any external service.
 */
export async function preflight() {
  for (const [name, url] of [["KAVACH_FRONTEND_URL", FRONT], ["KAVACH_API_URL", BACK]]) {
    if (!LOOPBACK.has(new URL(url).hostname)) throw new Error(`${name} must be a loopback address`);
  }
  let readiness = null;
  try {
    readiness = await (await fetch(`${BACK}/api/v1/health/ready`)).json();
  } catch {
    throw new Error("The backend is not reachable. Start it, or set KAVACH_START_BACKEND=1.");
  }
  // Something else listening on the port (not a Kavach backend) has no readiness modes.
  if (!readiness?.modes || typeof readiness.modes.ai_execution_mode !== "string") {
    throw new Error("Refusing to run: the API address does not answer like a Kavach backend.");
  }
  if (readiness.modes.ai_execution_mode !== "mock" || readiness.modes.ai_provider !== "mock") {
    throw new Error("Refusing to run: the backend is not in mock AI mode. These suites never use live AI.");
  }
  // A backend the suites started is always in memory mode. A PostgreSQL backend is accepted only when the developer
  // says it is the local disposable kavach_test database (readiness cannot show which database it is).
  if (readiness.modes.persistence !== "memory" && process.env.KAVACH_ALLOW_LOCAL_POSTGRES !== "1") {
    throw new Error(
      "Refusing to run: the backend uses PostgreSQL. Set KAVACH_ALLOW_LOCAL_POSTGRES=1 only for a backend you started on the local kavach_test database.",
    );
  }
  return readiness;
}
export async function launchChrome() {
  await preflight();
  const binary = CHROME_CANDIDATES.find((candidate) => fs.existsSync(candidate));
  if (!binary) throw new Error("Chrome not found. Set CHROME_PATH.");
  fs.mkdirSync(SHOTS, { recursive: true });
  fs.mkdirSync(RESULTS, { recursive: true });
  chrome = spawn(binary, ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });
  let version = null;
  for (let i = 0; i < 60 && !version; i += 1) {
    try {
      version = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json();
    } catch {
      await sleep(250);
    }
  }
  if (!version) throw new Error("Chrome did not start");
  browserWs = new WebSocket(version.webSocketDebuggerUrl);
  await new Promise((resolve) => (browserWs.onopen = resolve));
  browserWs.onmessage = (message) => {
    const data = JSON.parse(message.data);
    if (data.id && browserPending.has(data.id)) {
      browserPending.get(data.id)(data);
      browserPending.delete(data.id);
    }
  };
}
const bsend = (method, params = {}) =>
  new Promise((resolve) => {
    const id = ++browserId;
    const timer = setTimeout(() => {
      browserPending.delete(id);
      resolve({ result: {}, timeout: true });
    }, 8000);
    browserPending.set(id, (data) => {
      clearTimeout(timer);
      resolve(data);
    });
    browserWs.send(JSON.stringify({ id, method, params }));
  });
export async function closeChrome() {
  try {
    browserWs.close();
  } catch {
    // already closed
  }
  chrome?.kill();
}

/**
 * A fresh, isolated browser context (own session storage). Every fetch the page makes is recorded in window.__net
 * (method, URL, body, status, response JSON) so a suite can assert exact requests. `init` runs before page scripts:
 * suites use it for controlled test doubles (a hanging request, a refused clipboard, a provider failure).
 */
export async function newPage({ width = 1280, height = 900, init = "", mobile = false, textScale = 100 } = {}) {
  const context = (await bsend("Target.createBrowserContext")).result.browserContextId;
  const target = (await bsend("Target.createTarget", { url: "about:blank", browserContextId: context })).result.targetId;
  const ws = new WebSocket(`ws://127.0.0.1:${PORT}/devtools/page/${target}`);
  await new Promise((resolve) => (ws.onopen = resolve));
  let id = 0;
  const pending = new Map();
  const logs = [];
  ws.onmessage = (message) => {
    const data = JSON.parse(message.data);
    if (data.id && pending.has(data.id)) {
      pending.get(data.id)(data);
      pending.delete(data.id);
      return;
    }
    if (data.method === "Runtime.exceptionThrown") logs.push(`exception: ${(data.params.exceptionDetails.exception?.description ?? data.params.exceptionDetails.text).slice(0, 200)}`);
    if (data.method === "Log.entryAdded" && ["error", "warning"].includes(data.params.entry.level)) logs.push(`log.${data.params.entry.level}: ${data.params.entry.text.slice(0, 160)}`);
    if (data.method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(data.params.type)) logs.push(`console.${data.params.type}: ${data.params.args.map((a) => a.value ?? a.description ?? "").join(" ").slice(0, 200)}`);
  };
  const send = (method, params = {}) =>
    new Promise((resolve, reject) => {
      const requestId = ++id;
      const timer = setTimeout(() => {
        pending.delete(requestId);
        reject(new Error(`CDP timeout: ${method}`));
      }, 90000);
      pending.set(requestId, (data) => {
        clearTimeout(timer);
        resolve(data);
      });
      ws.send(JSON.stringify({ id: requestId, method, params }));
    });
  await send("Runtime.enable");
  await send("Log.enable");
  await send("Page.enable");
  await send("DOM.enable");
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile });
  const scale = textScale === 100 ? "" : `document.addEventListener('DOMContentLoaded', () => { document.documentElement.style.fontSize = '${textScale}%'; });`;
  await send("Page.addScriptToEvaluateOnNewDocument", {
    source: `
    window.__net = [];
    const of = window.fetch.bind(window);
    const allowed = new Set([${JSON.stringify(new URL(FRONT).origin)}, ${JSON.stringify(new URL(BACK).origin)}]);
    window.fetch = async (url, opts = {}) => {
      const target = new URL(String(url), location.href).origin;
      if (!allowed.has(target)) { console.error('kavach-suite: blocked request to another origin'); throw new TypeError('blocked by the test suite: not the configured frontend or API'); }
      const e = { method: (opts.method || 'GET'), url: String(url), session: null, body: null, status: null, resp: null, err: null };
      try { const h = new Headers(opts.headers || {}); e.session = h.get('X-Demo-Session-Id'); if (typeof opts.body === 'string') e.body = opts.body; } catch {}
      window.__net.push(e);
      try { const r = await of(url, opts); e.status = r.status; try { e.resp = await r.clone().json(); } catch {} return r; }
      catch (x) { e.err = String(x); throw x; }
    };
    ${scale}
    ${init}
  `,
  });
  const ev = async (expression) => {
    const result = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (result.result.exceptionDetails) throw new Error(result.result.exceptionDetails.exception?.description ?? "eval failed");
    return result.result.result.value;
  };
  const q = (value) => JSON.stringify(value);
  const page = {
    send,
    ev,
    logs,
    async goto(url = FRONT) {
      await send("Page.navigate", { url });
      await sleep(1800);
    },
    // The app smooth-scrolls new content (for example a fresh complaint draft) into view. A click point
    // measured while the page is still moving can land on another element, so the point is taken only once
    // the element's position has been identical for three consecutive animation frames (at most ~2 s).
    point(finder) {
      return ev(`(async () => {
        const el = (${finder});
        if (!el) return null;
        el.scrollIntoView({ block: 'center' });
        const frame = () => new Promise((resolve) => requestAnimationFrame(() => resolve()));
        let last = null, still = 0;
        for (let i = 0; i < 120 && still < 3; i += 1) {
          await frame();
          const r = el.getBoundingClientRect();
          const key = r.x + ',' + r.y + ',' + r.width + ',' + r.height + ',' + window.scrollY;
          still = key === last ? still + 1 : 0;
          last = key;
          if (still === 0 && i > 0) el.scrollIntoView({ block: 'center' });
        }
        const r = el.getBoundingClientRect();
        const x = r.x + r.width / 2, y = r.y + r.height / 2;
        const top = document.elementFromPoint(x, y);
        return { x, y, disabled: !!el.disabled, covered: !!(top && top !== el && !el.contains(top) && !top.contains(el)) };
      })()`);
    },
    async clickFinder(finder, what = "element") {
      const p = await page.point(finder);
      if (!p) throw new Error(`not found: ${what}`);
      if (p.disabled) throw new Error(`disabled: ${what}`);
      if (p.covered) throw new Error(`covered: ${what}`);
      await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: p.x, y: p.y });
      await send("Input.dispatchMouseEvent", { type: "mousePressed", x: p.x, y: p.y, button: "left", clickCount: 1 });
      await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: p.x, y: p.y, button: "left", clickCount: 1 });
      await sleep(250);
      return p;
    },
    clickText(text, tag = "button", scope = "document") {
      return page.clickFinder(`[...${scope}.querySelectorAll(${q(tag)})].find(x => x.textContent.trim().startsWith(${q(text)}) && x.offsetParent !== null)`, text);
    },
    has(text, tag = "button", scope = "document") {
      return ev(`!![...${scope}.querySelectorAll(${q(tag)})].find(x => x.textContent.trim().startsWith(${q(text)}) && x.offsetParent !== null)`);
    },
    enabled(text, tag = "button", scope = "document") {
      return ev(`(() => { const b = [...${scope}.querySelectorAll(${q(tag)})].find(x => x.textContent.trim().startsWith(${q(text)}) && x.offsetParent !== null); return !!b && !b.disabled; })()`);
    },
    async fill(selector, value) {
      await page.clickFinder(`document.querySelector(${q(selector)})`, selector);
      await ev(`document.querySelector(${q(selector)}).select && document.querySelector(${q(selector)}).select()`);
      if (value === "") {
        await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Backspace", code: "Backspace", windowsVirtualKeyCode: 8 });
        await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Backspace", code: "Backspace", windowsVirtualKeyCode: 8 });
      } else await send("Input.insertText", { text: value });
      await sleep(150);
    },
    async setValue(selector, value) {
      await ev(`(() => { const el = document.querySelector(${q(selector)}); const set = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set; set.call(el, ${q(value)}); el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); })()`);
      await sleep(150);
    },
    async upload(file) {
      const { result } = await send("Runtime.evaluate", { expression: "document.querySelector('input[type=file]')" });
      await send("DOM.setFileInputFiles", { files: [file], objectId: result.result.objectId });
      await sleep(400);
    },
    async key(k, code, vk, modifiers = 0) {
      await send("Input.dispatchKeyEvent", { type: "keyDown", key: k, code, windowsVirtualKeyCode: vk, modifiers, ...(k === "Enter" ? { text: "\r" } : k === " " ? { text: " " } : {}) });
      await send("Input.dispatchKeyEvent", { type: "keyUp", key: k, code, windowsVirtualKeyCode: vk, modifiers });
      await sleep(80);
    },
    async shot(name) {
      const s = await send("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(path.join(SHOTS, `${name}.png`), Buffer.from(s.result.data, "base64"));
    },
    async fullShot(name) {
      const m = (await send("Page.getLayoutMetrics")).result;
      const h = Math.ceil(m.cssContentSize?.height ?? m.contentSize.height);
      const w = Math.ceil(m.cssLayoutViewport?.clientWidth ?? m.layoutViewport.clientWidth);
      const s = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true, clip: { x: 0, y: 0, width: w, height: Math.min(h, 16000), scale: 1 } });
      fs.writeFileSync(path.join(SHOTS, `${name}.png`), Buffer.from(s.result.data, "base64"));
    },
    net: () => ev("window.__net.map(e => ({ method: e.method, url: e.url, status: e.status, body: e.body, resp: e.resp, session: e.session, err: e.err }))"),
    text: (selector = "main") => ev(`document.querySelector(${q(selector)})?.innerText ?? null`),
    h1: () => ev("[...document.querySelectorAll('h1')].find(h => h.offsetParent !== null)?.textContent ?? null"),
    async close() {
      try {
        ws.close();
      } catch {
        // already closed
      }
      await bsend("Target.disposeBrowserContext", { browserContextId: context });
    },
  };
  return page;
}

/** PASS / FAIL / INFO lines on stdout, and a JSON file in the results directory. Never prints identifiers' values. */
export function reporter(name) {
  const rows = [];
  const check = (label, ok, detail = "") => {
    rows.push({ label, ok: !!ok, detail: String(detail).slice(0, 400) });
    console.log(`${ok ? "PASS" : "FAIL"} ${label}${detail ? ` | ${String(detail).slice(0, 260)}` : ""}`);
    return ok;
  };
  const info = (label, detail = "") => {
    rows.push({ label, ok: null, detail: String(detail).slice(0, 400) });
    console.log(`INFO ${label}${detail ? ` | ${String(detail).slice(0, 260)}` : ""}`);
  };
  return {
    rows,
    check,
    info,
    save() {
      fs.writeFileSync(path.join(RESULTS, `${name}.json`), JSON.stringify(rows, null, 1));
      const failed = rows.filter((row) => row.ok === false).length;
      console.log(`DONE ${name}: ${failed} failed of ${rows.filter((row) => row.ok !== null).length}`);
      return failed;
    },
  };
}
