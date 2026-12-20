// Backend readiness and cold-start experience (6F.2). The local mock backend is always running; slow or unreachable
// conditions come only from controlled test doubles injected before the page loads:
// - window.__down = true makes every request to the API origin fail like an unreachable host (TypeError), before
//   it leaves the browser. Each attempt is recorded in window.__attempts as "METHOD /path".
// - window.__clockStep moves the page clock forward on each readiness GET, so the bounded waiting period can end in
//   seconds instead of minutes. The real pauses between attempts are unchanged.
// With KAVACH_REVIEW_DIR=<dir> it writes the startup and unavailable captures there.
import fs from "node:fs";
import path from "node:path";
import { BACK, closeChrome, controlsBackend, launchChrome, newPage, reporter, sleep, startBackend, stopBackend } from "./lib.mjs";
import { P, expectState, hindi, net, waitFor } from "./helpers.mjs";

const R = reporter("readiness");
const REVIEW = process.env.KAVACH_REVIEW_DIR ?? null;
if (REVIEW) fs.mkdirSync(REVIEW, { recursive: true });
async function capture(p, name) {
  if (!REVIEW) return;
  await p.ev("window.scrollTo(0, 0)");
  await sleep(400);
  const shot = await p.send("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(path.join(REVIEW, `${name}.png`), Buffer.from(shot.result.data, "base64"));
}

const double = ({ down = false, clockStep = 0 } = {}) => `
  window.__down = ${down};
  window.__clockStep = ${clockStep};
  window.__attempts = [];
  window.__noticeSeen = false;
  const realNow = Date.now.bind(Date);
  let offset = 0;
  Date.now = () => realNow() + offset;
  const api = ${JSON.stringify(new URL(BACK).origin)};
  const inner = window.fetch;
  window.fetch = (u, o = {}) => {
    const url = new URL(String(u), location.href);
    if (url.origin === api) {
      window.__attempts.push((o.method || 'GET') + ' ' + url.pathname);
      if (url.pathname.endsWith('/health/ready')) offset += window.__clockStep;
      if (window.__down) return Promise.reject(new TypeError('Failed to fetch'));
    }
    return inner(u, o);
  };
  document.addEventListener('DOMContentLoaded', () => {
    new MutationObserver(() => { if (document.querySelector('[data-readiness]')) window.__noticeSeen = true; })
      .observe(document.documentElement, { subtree: true, childList: true });
  });
`;
const attempts = (p, re) => p.ev(`window.__attempts.filter(a => ${re}.test(a)).length`);
const readyGets = (p) => attempts(p, "/^GET .*\\/health\\/ready$/");
const mutations = (p) => p.ev("window.__attempts.filter(a => !a.startsWith('GET ')).length");
const notice = (p) => p.ev("document.querySelector('[data-readiness]')?.dataset.readiness ?? null");
const noticeText = (p) => p.ev("document.querySelector('.k-readiness-region')?.innerText ?? ''");
const footerMode = (p) => p.ev("document.querySelector('.k-mode')?.textContent ?? null");
const WRONG = "document.querySelector('.k-scenario[data-scenario=wrong_amount]')";
const messageValue = (p) => p.ev("document.querySelector('#message-input')?.value ?? null");

if (controlsBackend) await startBackend();
await launchChrome();
let p;
try {
  // A. Backend immediately ready: one GET, no notice at any time, nothing afterwards
  p = await newPage({ width: 1280, height: 900, init: double() });
  await p.goto();
  await sleep(4000);
  R.check("A ready: exactly one readiness GET and no further polling", (await readyGets(p)) === 1);
  R.check("A ready: no readiness notice ever appeared; the footer shows the mode", !(await p.ev("window.__noticeSeen")) && (await footerMode(p)) === "Backend mode: Demo data");
  R.check("A ready: the live region exists for polite announcements", await p.ev("document.querySelector('.k-readiness-region')?.getAttribute('role') === 'status'"));
  await p.close();

  // B. Unreachable at first, then ready: calm notice, the page stays usable, then "ready"
  p = await newPage({ width: 1280, height: 900, init: double({ down: true }) });
  await p.goto();
  await expectState(p, "document.querySelector('[data-readiness]')?.dataset.readiness === 'waiting'", "the getting-ready notice", 5000);
  R.check("B starting: 'Getting Kavach ready. The first check may take a minute.'", (await noticeText(p)).startsWith("Getting Kavach ready. The first check may take a minute."));
  R.check("B starting: no 'sleeping' claim, no technical detail, no final 'unavailable' footer", !/sleep|asleep|render|cold start|503|server error/i.test(await noticeText(p)) && (await footerMode(p)) === null);
  R.check("B starting: the home page, disclosures and scenarios render", await p.ev("!!document.querySelector('#home-heading') && !!document.querySelector('.k-privacy') && document.querySelectorAll('.k-scenario').length === 7"));
  await capture(p, "05_backend_starting");
  await p.clickFinder(WRONG, "wrong amount while starting");
  await sleep(300);
  R.check("B starting: a scenario can be prepared while waiting (sample text filled in)", (await messageValue(p))?.includes("INR 499") && (await p.ev("document.querySelector('[data-readiness]')?.dataset.readiness")) === "waiting");
  await p.fill("#message-input", "My own synthetic note: electricity bill INR 499.");
  const typed = await messageValue(p);
  await sleep(6000);
  const during = await readyGets(p);
  R.check("B waiting: bounded back-off (2–3 GETs in ~7 s), never overlapping, no mutation sent", during >= 2 && during <= 3 && (await mutations(p)) === 0, `${during} GETs`);
  await p.ev("window.__down = false");
  await expectState(p, "document.querySelector('[data-readiness]')?.dataset.readiness === 'ready'", "the ready notice", 20000);
  R.check("B recovered: 'Kavach is ready. You can run a check now.'", (await noticeText(p)) === "Kavach is ready. You can run a check now.");
  R.check("B recovered: the customer's typed text is unchanged", (await messageValue(p)) === typed);
  const afterReady = await readyGets(p);
  await sleep(8000);
  R.check("B recovered: polling stopped; the ready notice clears itself", (await readyGets(p)) === afterReady && (await notice(p)) === null && (await footerMode(p)) === "Backend mode: Demo data");
  R.check("B no request that changes data was sent by readiness handling", (await mutations(p)) === 0);
  await p.close();

  // C. Persistently unreachable: the period ends, a manual retry is offered, nothing else is sent
  p = await newPage({ width: 1280, height: 900, init: double({ down: true, clockStep: 40_000 }) });
  await p.goto();
  await p.clickFinder(WRONG, "wrong amount");
  await sleep(300);
  const sample = await messageValue(p);
  await expectState(p, "document.querySelector('[data-readiness]')?.dataset.readiness === 'unavailable'", "the unavailable notice", 40000);
  const t = await noticeText(p);
  R.check("C unavailable: understandable message and a 'Try again' button", t.includes("Kavach could not connect yet.") && t.includes("Anything you have entered on this page is kept.") && (await p.ev("[...document.querySelectorAll('.k-readiness__retry')].some(b => b.textContent === 'Try again' && !b.disabled)")));
  R.check("C unavailable: cause not guessed (no 'asleep' or host detail)", !/sleep|asleep|render|cold start/i.test(t));
  R.check("C unavailable: stopped after a bounded number of GETs (4 with the test clock)", (await readyGets(p)) === 4, String(await readyGets(p)));
  await sleep(10000);
  R.check("C unavailable: no further requests without the customer", (await readyGets(p)) === 4 && (await mutations(p)) === 0);
  R.check("C unavailable: the prepared input is kept", (await messageValue(p)) === sample && sample.includes("INR 499"));
  R.check("C unavailable: the footer reports it honestly", (await footerMode(p)) === "Backend mode: Status unavailable");
  await p.ev("window.scrollTo(0, 0)");
  await capture(p, "06_backend_unavailable");

  // D. Manual retry while still unreachable, then after recovery
  await p.ev("window.__clockStep = 0");
  await p.clickFinder("document.querySelector('.k-readiness__retry')", "try again");
  await expectState(p, "document.querySelector('[data-readiness]')?.dataset.readiness === 'waiting'", "a new waiting period");
  R.check("D manual retry: starts one new period (one GET at once), no overlap", (await readyGets(p)) === 5);
  await p.ev("window.__down = false");
  await expectState(p, "document.querySelector('[data-readiness]')?.dataset.readiness === 'ready'", "ready after retry", 20000);
  R.check("D manual retry: ready, input still there, still no mutation sent", (await messageValue(p)) === sample && (await mutations(p)) === 0);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
  await expectState(p, `!!${P}.querySelector('.k-actions--analysis')`, "the analysis", 15000);
  R.check("D after recovery the customer's own check runs exactly once", (await attempts(p, "/^POST .*\\/analysis\\/text$/")) === 1);
  await p.close();

  // E. Connection lost during a payment check: one attempt only, entries kept, no stale result
  p = await newPage({ width: 1280, height: 900, init: double() });
  await p.goto();
  await sleep(500);
  await p.clickFinder(WRONG, "wrong amount");
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
  await expectState(p, `!!${P}.querySelector('.k-actions--analysis')`, "the analysis", 15000);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions--analysis .k-btn')][0]`, "continue");
  await expectState(p, "!!document.querySelector('#synthetic-profile-select')", "the profile list");
  await p.clickFinder(`${P}.querySelector('.k-suggestion .k-btn')`, "use suggestion");
  await p.ev("window.__down = true");
  await p.clickFinder(`${P}.querySelector('.k-checkout__form button[type=submit]')`, "check payment");
  await expectState(p, `!!${P}.querySelector('[role=alert]') && ${P}.innerText.includes('Kavach is not reachable right now')`, "the connection message");
  R.check("E the assessment was attempted once and shows no result", (await attempts(p, "/^POST .*\\/payments\\/assess$/")) === 1 && !(await p.ev(`!!${P}.querySelector('.k-result')`)));
  R.check("E the payment entries are kept", (await p.ev("document.querySelector('#amount-input')?.value")) === "4999.00" && (await p.ev("document.querySelector('#recipient-select')?.value")) === "merchant:mch_sunrise_power");
  await expectState(p, "document.querySelector('[data-readiness]')?.dataset.readiness === 'waiting'", "the getting-ready notice after the failure", 5000);
  await p.ev("window.__down = false");
  await expectState(p, "document.querySelector('[data-readiness]')?.dataset.readiness === 'ready'", "ready again", 20000);
  await sleep(1000);
  R.check("E after recovery nothing was resubmitted automatically", (await attempts(p, "/^POST .*\\/payments\\/assess$/")) === 1 && (await attempts(p, "/^POST .*\\/incidents/")) === 0);
  await p.clickFinder(`${P}.querySelector('.k-checkout__form button[type=submit]')`, "check payment again");
  await expectState(p, `!!${P}.querySelector('.k-result')`, "the result", 15000);
  R.check("E the customer's second press gives the real result (₹4,500), one new request", (await attempts(p, "/^POST .*\\/payments\\/assess$/")) === 2 && (await net(p, /\/payments\/assess$/)).filter((e) => e.resp?.amounts).at(-1)?.resp.amounts.comparison?.difference === "4500.00");
  R.check("no console errors (E)", p.logs.filter((l) => !/Failed to fetch|ERR_|net::/.test(l)).length === 0, JSON.stringify(p.logs));
  await p.close();

  // F. Hindi and small screens
  p = await newPage({ width: 320, height: 800, mobile: true, textScale: 200, init: double({ down: true, clockStep: 40_000 }) });
  await p.goto();
  await hindi(p);
  R.check("F Hindi starting notice", (await waitFor(p, "document.querySelector('.k-readiness-region')?.innerText.includes('कवच तैयार हो रहा है। पहली जाँच में लगभग एक मिनट लग सकता है।')", 5000)) || (await noticeText(p)).includes("कवच से अभी जुड़ नहीं पाए।"));
  await expectState(p, "document.querySelector('[data-readiness]')?.dataset.readiness === 'unavailable'", "Hindi unavailable", 40000);
  R.check("F Hindi unavailable notice and retry button", (await noticeText(p)).includes("कवच से अभी जुड़ नहीं पाए।") && (await p.ev("document.querySelector('.k-readiness__retry')?.textContent")) === "फिर प्रयास करें");
  R.check("F 320 px at 200% text: no horizontal scrolling with the notice", await p.ev("document.documentElement.scrollWidth <= window.innerWidth + 1"));
  await p.close();
} catch (error) {
  R.check("readiness suite completed", false, String(error));
}
const failed = R.save();
await closeChrome();
await stopBackend();
process.exit(failed ? 1 : 0);
