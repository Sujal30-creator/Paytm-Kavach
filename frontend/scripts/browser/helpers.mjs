// Page helpers shared by the suites: the help journey (PROTECT, RESOLVE) and the payment journey (PREVENT).
// Selectors use the app's own structure and visible labels, so a suite reads like the customer's actions.
import { FRONT, sleep } from "./lib.mjs";

export const H = "document.querySelector('#view-help')";
export const P = "document.querySelector('#view-payment')";
export const helpH1 = (p) => p.ev(`${H}?.querySelector('h1')?.textContent ?? null`);
export const helpText = (p) => p.ev(`${H}?.innerText ?? ''`);
/** Recorded requests whose path matches `re` (relative same-origin URLs, such as the demo screenshot, are allowed). */
export const net = async (p, re) => (await p.net()).filter((e) => re.test(new URL(e.url, "http://localhost").pathname));
export async function waitFor(p, expr, ms = 8000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    try {
      if (await p.ev(expr)) return true;
    } catch {
      // the page is still changing
    }
    await sleep(150);
  }
  return false;
}
export const sessionId = (p) => p.ev("sessionStorage.getItem('kavach-demo-session')");

export async function hindi(p) {
  await p.clickFinder("document.querySelector('.k-seg--dark .k-seg__button[lang=hi]')", "hi");
  await sleep(250);
}
export async function english(p) {
  await p.clickFinder("document.querySelector('.k-seg--dark .k-seg__button[lang=en]')", "en");
  await sleep(250);
}
export async function openMenuNewSession(p) {
  await p.clickFinder("document.querySelector('.k-menu .k-iconbtn')", "menu");
  await sleep(200);
  await p.clickFinder("[...document.querySelectorAll('.k-menu__item')].find(b => b.textContent.includes('New session') || b.textContent.includes('नया सत्र'))", "new session");
  await sleep(400);
}

// ---- help journey -----------------------------------------------------------------------------------------------

/** Choose an option by its value (works in both languages). */
export const pickValue = (p, value) => p.clickFinder(`${H}.querySelector('input[value=${value}]').closest('label')`, value).then(() => sleep(120));
export async function pick(p, label) {
  await p.clickFinder(`[...${H}.querySelectorAll('label.k-pick')].find(l => l.querySelector('strong')?.textContent.trim() === ${JSON.stringify(label)})`, `pick ${label}`);
  await sleep(120);
}
export async function helpButton(p, text) {
  await p.clickText(text, "button", H);
  await sleep(250);
}
export const nextBtn = (p) => p.clickFinder(`[...${H}.querySelectorAll('.k-actions--intake .k-btn--primary')][0]`, "next").then(() => sleep(250));
export async function startStandalone(p, lang = "en") {
  await p.goto(FRONT);
  if (lang === "hi") await hindi(p);
  await p.clickFinder("document.querySelector('.k-help .k-btn')", "home get help");
  await sleep(400);
}
export const onPlan = `!!${H}?.querySelector('.k-planscreen .k-plan')`;
export const onOverview = `!!${H}?.querySelector('.k-incident')`;
/** The paid 4,999 / 499 incident, by option values so it works in English and Hindi. */
export async function answerPaid(p, { reported = "4,999", intended = "499", sensitive = "no" } = {}) {
  await pickValue(p, "made_by_customer");
  await nextBtn(p);
  await pickValue(p, "incorrect_amount");
  await pickValue(p, "wrong_amount");
  await nextBtn(p);
  await pickValue(p, sensitive);
  await nextBtn(p);
  await p.fill("#incident-reported", reported);
  await p.fill("#incident-intended", intended);
  await pickValue(p, "upi");
  await nextBtn(p);
}
export async function answer(p, { status, category, problems = [], sensitive, types = [], details = {} }) {
  await pick(p, status);
  await nextBtn(p);
  await pick(p, category);
  for (const x of problems) await pick(p, x);
  await nextBtn(p);
  await pick(p, sensitive);
  for (const x of types) await pick(p, x);
  await nextBtn(p);
  if (details.reported !== undefined) await p.fill("#incident-reported", details.reported);
  if (details.intended !== undefined) await p.fill("#incident-intended", details.intended);
  if (details.method) await pick(p, details.method);
  if (details.date) await p.setValue("#incident-date", details.date);
  if (details.description) await p.fill("#incident-description", details.description);
  await nextBtn(p);
}
/** From the plan screen: review, tick the confirmation, create. Resolves when the incident page shows. */
export async function reviewAndCreate(p, { confirm = true } = {}) {
  await p.clickFinder("document.querySelector('#plan-create')", "review and create");
  await sleep(250);
  if (confirm) await p.clickFinder(`${H}.querySelector('.k-confirmbox input')`, "confirm box");
  await p.clickFinder(`${H}.querySelector('.k-incident-review .k-btn--primary')`, "create");
  return waitFor(p, onOverview);
}
/** A standalone paid incident (4,999 paid, 499 intended), created through the interface. */
export async function createPaidIncident(p, lang = "en") {
  await startStandalone(p, lang);
  await answerPaid(p);
  await waitFor(p, onPlan);
  return reviewAndCreate(p);
}
export const createdIncident = async (p) => (await net(p, /\/incidents$/)).find((e) => e.status === 201)?.resp ?? null;
export const goHomeFromHelp = (p) => p.clickFinder("document.querySelector('#view-help .k-backhome')", "home").then(() => sleep(300));

// ---- payment journey --------------------------------------------------------------------------------------------

export async function toPaymentResult(p, text, amount, recipient) {
  await p.goto(FRONT);
  await p.clickFinder("document.querySelectorAll('.k-choice')[0]", "paste");
  await sleep(400);
  await p.fill("#message-input", text);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
  await waitFor(p, `${P}.querySelector('h1')?.textContent?.startsWith("Here's what")`);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions--analysis .k-btn')][0]`, "continue");
  await waitFor(p, `!!${P}.querySelector('.k-panel--checkout')`);
  await p.fill("#amount-input", amount);
  if (recipient) {
    await p.ev(`(() => { const el = document.querySelector('#recipient-select'); const opt = [...el.options].find(o => o.textContent.includes(${JSON.stringify(recipient)})); if (!opt) throw new Error('recipient option not found'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, opt.value); el.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(150);
  }
  await p.clickFinder(`${P}.querySelector('.k-checkout__form button[type=submit]')`, "check payment");
  return waitFor(p, `!!${P}.querySelector('.k-result')`);
}
export async function getHelpFromResult(p) {
  await p.clickFinder(`${P}.querySelector('.k-helpentry .k-btn')`, "result get help");
  await sleep(500);
}

// ---- complaint drafts -------------------------------------------------------------------------------------------

/** Show one section of the incident page (overview, protection, complaint) by pressing its tab. */
export async function showTab(p, key) {
  if (await p.ev(`document.querySelector('#incident-tab-${key}')?.getAttribute('aria-selected') === 'true'`)) return;
  await p.clickFinder(`document.querySelector('#incident-tab-${key}')`, `tab ${key}`);
  await sleep(200);
}
export const activeTab = (p) => p.ev("document.querySelector('.k-tabs [aria-selected=true]')?.id?.replace('incident-tab-', '') ?? null");
/** With a current draft, the generation choices are behind "Prepare another draft". Open them if needed. */
/** Like waitFor, but a state that never arrives is a clear failure instead of a later TypeError. */
export async function expectState(p, expr, what, ms = 8000) {
  if (!(await waitFor(p, expr, ms))) throw new Error(`timed out waiting for ${what}`);
}
/** The complaint section has finished any request and re-render: not busy, no loading note. */
const RESOLVE_SETTLED = `(() => { const c = ${H}?.querySelector('.k-resolve'); return !!c && c.getAttribute('aria-busy') !== 'true' && !c.querySelector('.k-loadingnote'); })()`;
/** Both generation choices (standard and AI) are rendered and visible. */
const OPTIONS_READY = `(() => { const o = [...(${H}?.querySelectorAll('.k-resolve .k-draftoption') ?? [])]; return o.length >= 2 && o.every((x) => x.offsetParent !== null); })()`;
export async function openDraftOptions(p) {
  await showTab(p, "complaint");
  await expectState(p, RESOLVE_SETTLED, "the complaint section to settle");
  if (await p.ev(OPTIONS_READY)) return;
  await p.clickFinder(`${H}.querySelector('.k-resolve [aria-controls$="-options-body"]')`, "prepare another draft");
  await expectState(p, OPTIONS_READY, "the draft options to open");
}

export const C = `${H}?.querySelector('.k-resolve')`;
export const draftCalls = (p) => net(p, /\/incidents\/[^/]+\/draft$/);
export const patchCalls = async (p) => (await net(p, /\/incidents\/[^/]+$/)).filter((e) => e.method === "PATCH");
export const resolveText = (p) => p.ev(`${C}?.innerText ?? ''`);
export async function standardDraft(p) {
  await openDraftOptions(p);
  await p.clickFinder(`[...${C}.querySelectorAll('.k-draftoption')][0].querySelector('.k-btn')`, "standard draft");
  await sleep(300);
}
/** Open the AI option, optionally tick consent, and press "Prepare with AI". */
export async function aiDraft(p, { consent = true } = {}) {
  await openDraftOptions(p);
  const option = `[...${C}.querySelectorAll('.k-draftoption')][1]`;
  if (!(await p.ev(`!!${option}.querySelector('.k-consent')`))) {
    await p.clickFinder(`${option}.querySelector('.k-btn')`, "open AI");
    await expectState(p, `!!${option}?.querySelector('.k-consent input[type=checkbox]')`, "the AI consent box");
  }
  if (consent) await p.clickFinder(`${option}.querySelector('.k-consent input[type=checkbox]')`, "consent");
  await p.clickFinder(`${option}.querySelector('.k-consent .k-btn--primary')`, "prepare with AI");
  await sleep(300);
}
export async function confirmDialog(p, text) {
  await p.clickFinder(`[...document.querySelector('dialog[open]').querySelectorAll('button')].find(b => b.textContent.includes(${JSON.stringify(text)}))`, `dialog ${text}`);
  await sleep(300);
}
export const dialogText = (p) => p.ev("document.querySelector('dialog[open]')?.innerText ?? ''");
