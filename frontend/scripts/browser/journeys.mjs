// End-to-end customer journeys A to J (6B.4 integration audit) through the real interface, against the production
// build and a mock AI backend. Lines marked [double] use a controlled test double injected into the page. Lines
// marked [API] are direct API checks, not customer UI coverage. With KAVACH_REVIEW_DIR set, the run also writes the
// curated review screenshots (normal viewport captures, not full-page) into <KAVACH_REVIEW_DIR>/selected.
import fs from "node:fs";
import path from "node:path";
import { BACK, FIXTURES as FIX, IMAGES, closeChrome, controlsBackend, launchChrome, newPage, reporter, sleep, startBackend, stopBackend } from "./lib.mjs";
import {
  C,
  H,
  P,
  activeTab,
  aiDraft,
  confirmDialog,
  dialogText,
  draftCalls,
  expectState,
  getHelpFromResult,
  goHomeFromHelp,
  helpText,
  hindi,
  net,
  nextBtn,
  onOverview,
  onPlan,
  openDraftOptions,
  openMenuNewSession,
  patchCalls,
  pickValue,
  resolveText,
  reviewAndCreate,
  sessionId,
  showTab,
  standardDraft,
  startStandalone,
  toPaymentResult,
  waitFor,
} from "./helpers.mjs";

const R = reporter("journeys");
const REVIEW = process.env.KAVACH_REVIEW_DIR ? path.join(process.env.KAVACH_REVIEW_DIR, "selected") : null;
if (REVIEW) fs.mkdirSync(REVIEW, { recursive: true });
/** A normal viewport capture with `selector` scrolled to the top of the screen (below the sticky header). */
async function review(p, name, selector = null, offset = 72) {
  if (!REVIEW) return;
  if (selector) await p.ev(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (el) { el.scrollIntoView({ block: 'start' }); window.scrollBy(0, -${offset}); } })()`);
  else await p.ev("window.scrollTo(0, 0)");
  await sleep(350);
  const shot = await p.send("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(path.join(REVIEW, `${name}.png`), Buffer.from(shot.result.data, "base64"));
}
const ptext = (p) => p.ev(`${P}?.innerText ?? ''`);
const heading = (p) => p.ev(`${P}.querySelector('#result-heading')?.textContent ?? null`);
const assessments = (p) => net(p, /\/payments\/assess$/);
const LOSS = /\b(you lost|money (was )?(moved|transferred)|was debited|refund (is )?(due|guaranteed|started)|money (will be |has been )?recovered|payment (was )?completed)\b/i;
const claims = (text) => text.split(/(?<=[.!?])\s+|\n/).filter((x) => LOSS.test(x) && !/\b(no|not|never|cannot|nothing|does not)\b/i.test(x));
const hasDoc = `!!${C}?.querySelector('.k-draftdoc')`;
async function analyseMessage(p, text) {
  await p.clickFinder("document.querySelectorAll('.k-choice')[0]", "paste");
  await sleep(400);
  await p.fill("#message-input", text);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
  return waitFor(p, `!!${P}.querySelector('.k-panel--analysis')`, 15000);
}
async function toCheckout(p) {
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions--analysis .k-btn')][0]`, "continue");
  return waitFor(p, `!!${P}.querySelector('.k-panel--checkout')`);
}
const pickRecipient = async (p, name) => {
  await p.ev(`(() => { const el = document.querySelector('#recipient-select'); const opt = [...el.options].find(o => o.textContent.includes(${JSON.stringify(name)})); if (!opt) throw new Error('recipient option not found'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, opt.value); el.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  await sleep(150);
};
async function submitCheckout(p) {
  const before = (await assessments(p)).length;
  await p.clickFinder(`${P}.querySelector('.k-checkout__form button[type=submit]')`, "check payment");
  await waitFor(p, `window.__net.filter(e => e.url.endsWith('/payments/assess') && e.status).length > ${before}`, 15000);
  return waitFor(p, `!!${P}.querySelector('.k-result')`);
}

if (controlsBackend) R.check("backend started (mock AI, memory storage)", await startBackend());
await launchChrome();

// ---------------------------------------------------------------- home captures
let p = await newPage({ width: 1440, height: 900 });
await p.goto();
await review(p, "01_home_desktop");
await p.close();
p = await newPage({ width: 390, height: 844, mobile: true });
await p.goto();
await review(p, "02_home_mobile");
await p.close();

// ---------------------------------------------------------------- A. accidental overpayment prevention
p = await newPage({ width: 390, height: 844, mobile: true });
await p.goto();
await p.clickFinder("document.querySelectorAll('.k-choice')[0]", "paste");
await sleep(400);
await p.fill("#message-input", FIX.pay_electricity_499_pending);
await review(p, "03_payment_input", "#message-input", 200);
await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
await waitFor(p, `!!${P}.querySelector('.k-panel--analysis')`, 15000);
let t = await ptext(p);
R.check("A analysis shows the requested ₹499", t.includes("₹499"));
await review(p, "04_ai_analysis", "#view-payment .k-panel--analysis");
await toCheckout(p);
await p.fill("#amount-input", "4999");
await pickRecipient(p, "Sunrise Power");
await review(p, "05_payment_checkout", "#amount-input", 260);
await submitCheckout(p);
let a = (await assessments(p)).at(-1);
R.check("A ₹4,999 to Sunrise Power: strong warning 'You may be paying ₹4,500 extra'", (await heading(p)) === "You may be paying ₹4,500 extra" && a.resp.outcome === "strong_warning");
await review(p, "06_overpayment_warning", "#view-payment .k-result");
await p.clickText("Use the requested amount", "button", P);
await sleep(400);
R.check("A 'Use the requested amount' fills 499.00 on the checkout", (await p.ev("document.querySelector('#amount-input')?.value")) === "499.00");
await submitCheckout(p);
a = (await assessments(p)).at(-1);
R.check("A reassessed: no detected mismatch, request sent once", a.resp.outcome === "no_detected_mismatch" && (await assessments(p)).length === 2);
await p.clickText("Finish demonstration", "button", P);
await sleep(300);
R.check("A demonstration finished, nothing paid", (await ptext(p)).includes("Demonstration finished. No payment was made."));
R.check("no console errors (A)", p.logs.length === 0, JSON.stringify(p.logs));
await p.close();

// ---------------------------------------------------------------- B. recipient discrepancy
p = await newPage({ width: 390, height: 844, mobile: true });
await p.goto();
await analyseMessage(p, FIX.pay_gas_799_to_handle);
await toCheckout(p);
await p.fill("#amount-input", "799");
await pickRecipient(p, "Sunrise Power");
await submitCheckout(p);
a = (await assessments(p)).at(-1);
t = await ptext(p);
R.check("B ₹799 to a different known merchant: recipient conflict reported", t.includes("The selected recipient is different") && a.resp.signals.some((s) => s.code === "recipient_mismatch"));
R.check("B a zero amount difference does not hide the recipient warning", a.resp.outcome !== "no_detected_mismatch" && !t.includes("No mismatch detected"), a.resp.outcome);
await review(p, "07_recipient_mismatch", "#view-payment .k-result");
const toEdit = (await p.has("Review recipient", "button", P)) ? "Review recipient" : "Edit payment amount";
await p.clickText(toEdit, "button", P);
await sleep(400);
await pickRecipient(p, "Nilgiri Gas");
await submitCheckout(p);
a = (await assessments(p)).at(-1);
R.check("B recipient corrected and reassessed: no detected mismatch", a.resp.outcome === "no_detected_mismatch", a.resp.outcome);
await p.close();

// ---------------------------------------------------------------- C. Hindi screenshot, confirm ₹1,200, ₹12,000
async function screenshotTo(p, { lang, correct }) {
  await p.goto();
  if (lang === "hi") await hindi(p);
  await p.clickFinder("document.querySelectorAll('.k-choice')[1]", "upload");
  await sleep(400);
  await p.upload(`${IMAGES}/hi_electricity_1200.png`);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
  await waitFor(p, `!!${P}.querySelector('.k-panel--analysis')`, 15000);
  await toCheckout(p);
  await p.fill("#amount-input", "12000");
  await submitCheckout(p);
  const first = (await assessments(p)).at(-1);
  if (lang === "hi") await review(p, "08_hindi_confirmation", "#view-payment .k-confirmpanel");
  if (correct) {
    await p.clickFinder(`[...${P}.querySelectorAll('.k-confirm .k-pick')].at(-1)`, "enter correct amount");
    await sleep(200);
    await p.fill("#correction-input", correct);
  } else await p.clickFinder(`[...${P}.querySelectorAll('.k-confirm .k-pick')][0]`, "₹1,200");
  await p.clickFinder(`${P}.querySelector('.k-confirmpanel button[type=submit]')`, "confirm");
  await waitFor(p, `window.__net.filter(e => e.url.endsWith('/payments/assess') && e.status).length >= 2`, 15000);
  await waitFor(p, `!${P}.querySelector('.k-confirmpanel')`);
  await sleep(300);
  return first;
}
p = await newPage({ width: 390, height: 844, mobile: true });
let first = await screenshotTo(p, { lang: "hi" });
const confirms = await net(p, /\/confirm$/);
a = (await assessments(p)).at(-1);
t = await ptext(p);
R.check("C Hindi screenshot: confirmation required first", first.resp.outcome === "confirmation_required");
R.check("C confirming ₹1,200 sends one confirmation; reassessment shows ₹10,800", confirms.length === 1 && a.resp.amounts?.comparison?.difference === "10800.00" && t.includes("₹10,800"), JSON.stringify(a.resp.amounts?.comparison ?? {}).slice(0, 160));
R.check("C completed in Hindi (lang=hi, Devanagari headline)", (await p.ev("document.documentElement.lang")) === "hi" && /[\u0900-\u097F]/.test((await heading(p)) ?? ""));
R.check("no console errors (C)", p.logs.length === 0, JSON.stringify(p.logs));
await p.close();

// ---------------------------------------------------------------- D. corrected screenshot ₹1,250
p = await newPage({ width: 390, height: 844, mobile: true });
await screenshotTo(p, { lang: "en", correct: "1250" });
a = (await assessments(p)).at(-1);
t = await ptext(p);
R.check("D corrected to ₹1,250, proposed ₹12,000: ₹10,750", a.resp.amounts?.comparison?.difference === "10750.00" && t.includes("₹10,750"));
R.check("D customer-corrected provenance is visible, original reading shown", /corrected/i.test(t) && t.includes("₹1,200") && t.includes("₹1,250"), t.slice(0, 700).replace(/\n+/g, " / "));
await p.close();

// ---------------------------------------------------------------- E. multiple amounts
p = await newPage({ width: 390, height: 844, mobile: true });
await toPaymentResult(p, FIX.multiple_amounts_unambiguous, "1500");
a = (await assessments(p)).at(-1);
t = await ptext(p);
R.check("E ₹1,500 against a ₹500 request: ₹1,000 difference", a.resp.amounts?.comparison?.difference === "1000.00" && t.includes("₹1,000"));
R.check("E total-due explanation shown", t.includes("matches the total due in the message"));
await p.close();

// ---------------------------------------------------------------- F. unpaid protection from the warning
p = await newPage({ width: 390, height: 844, mobile: true });
await toPaymentResult(p, FIX.pay_electricity_499_pending, "4999", "Sunrise Power");
await getHelpFromResult(p);
await waitFor(p, `${H}?.innerText.includes('Started from your payment check')`);
R.check("F Get help from the warning: nothing preselected", await p.ev(`[...${H}.querySelectorAll('input')].every(i => !i.checked)`));
await pickValue(p, "not_made");
await nextBtn(p);
await pickValue(p, "suspicious_payment_request");
await nextBtn(p);
await pickValue(p, "no");
await nextBtn(p);
await nextBtn(p);
await waitFor(p, onPlan);
const fPlan = (await net(p, /\/protection\/plan$/)).at(-1);
t = await helpText(p);
R.check("F plan for not_made: no amounts sent, no discrepancy, situation is about a proposal", JSON.parse(fPlan.body).payment_status === "not_made" && JSON.parse(fPlan.body).reported_amount === null && fPlan.resp.discrepancy === null && !t.includes("Difference you reported"));
R.check("F no transfer, loss, refund or completed payment is inferred", claims(t).length === 0, claims(t).join(" / "));
await p.close();

// ---------------------------------------------------------------- G. complete incident resolution (linked)
p = await newPage({
  width: 390,
  height: 844,
  mobile: true,
  init: "window.__clip = []; Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (t) => { window.__clip.push(t); } } });",
});
await toPaymentResult(p, FIX.pay_electricity_499_pending, "4999", "Sunrise Power");
await getHelpFromResult(p);
await waitFor(p, `${H}?.innerText.includes('Started from your payment check')`);
await review(p, "09_get_help", "#view-help .k-intake");
await pickValue(p, "made_by_customer");
await nextBtn(p);
await pickValue(p, "incorrect_amount");
await pickValue(p, "wrong_amount");
await nextBtn(p);
await pickValue(p, "no");
await nextBtn(p);
await p.clickText("Use ₹499", "button", H);
await p.fill("#incident-reported", "4999");
await pickValue(p, "upi");
await nextBtn(p);
await waitFor(p, onPlan);
const gPlan = (await net(p, /\/protection\/plan$/)).at(-1);
R.check("G guidance: linked ids kept, ₹4,500 customer-reported difference", JSON.parse(gPlan.body).assessment_id && gPlan.resp.discrepancy?.difference === "4500.00" && gPlan.resp.discrepancy?.basis === "customer_reported");
await review(p, "10_protection_plan", "#view-help .k-planscreen");
R.check("G incident created after review and confirmation", await reviewAndCreate(p));
const gCreated = (await net(p, /\/incidents$/)).at(-1);
R.check("G create body: customer_confirmed, 4999.00 paid, 499.00 intended, linked", JSON.parse(gCreated.body).customer_confirmed === true && JSON.parse(gCreated.body).reported_amount === "4999.00" && JSON.parse(gCreated.body).intended_amount === "499.00" && !!JSON.parse(gCreated.body).assessment_id);
t = await helpText(p);
R.check("G dashboard: '₹4,500 difference reported'", t.includes("₹4,500 difference reported"));
await review(p, "11_incident_overview", "#view-help .k-incident");
await p.clickText("Go to complaint preparation", "button", H);
await sleep(400);
R.check("G 'Go to complaint preparation' opens the Complaint section", (await activeTab(p)) === "complaint");
await review(p, "12_complaint_options", "#view-help .k-draftoptions", 120);
await standardDraft(p);
await waitFor(p, hasDoc);
R.check("G standard draft: one template request", (await draftCalls(p)).length === 1 && (await draftCalls(p))[0].body === JSON.stringify({ mode: "template", language: "en" }));
await openDraftOptions(p);
await p.clickFinder(`[...${C}.querySelectorAll('.k-draftoption')][1].querySelector('.k-btn')`, "open AI");
await expectState(p, `!![...${C}.querySelectorAll('.k-draftoption')][1]?.querySelector('.k-consent input[type=checkbox]')`, "the AI consent box");
await review(p, "13_ai_consent", "#view-help .k-consent", 140);
await aiDraft(p);
await confirmDialog(p, "Replace draft");
await waitFor(p, `${C}?.querySelector('.k-draftdoc [data-source]')?.dataset.source === 'mock'`);
const gAi = (await draftCalls(p)).at(-1);
R.check("G mock AI draft with fresh consent: exactly one AI request", gAi.body === JSON.stringify({ mode: "ai", language: "en", consent_external_ai: true }) && (await draftCalls(p)).length === 2);
await review(p, "14_complaint_preview", "#view-help .k-draftdoc");
await p.clickText("Copy complaint", "button", C);
await sleep(300);
R.check("G [double clipboard capture] copy is exactly copy_text", (await p.ev("window.__clip.length")) === 1 && (await p.ev("window.__clip[0]")) === gAi.resp.draft.copy_text);
await p.clickText("I have reviewed this draft", "button", C);
await waitFor(p, `${C}?.innerText.includes('You marked this draft as reviewed')`);
R.check("G reviewed: one mark_reviewed PATCH", (await patchCalls(p)).length === 1);
await review(p, "15_customer_review", "#view-help .k-resolve .k-alert--positive", 260);
await p.clickFinder(`${C}.querySelector('.k-external input[value=bank]').closest('label')`, "bank");
await p.clickText("Record that I submitted it", "button", C);
await waitFor(p, `${C}?.innerText.includes('You reported sending it')`);
const gRep = (await patchCalls(p)).at(-1).resp;
R.check("G submission recorded as customer-reported, verified false", gRep.external_submission?.verified === false && (await resolveText(p)).includes("Not verified by Kavach"));
await review(p, "16_submission_reported", "#view-help .k-external", 100);
await showTab(p, "overview");
await p.clickText("Show recorded events", "button", H);
await review(p, "17_incident_timeline", "#incident-progress", 90);
await p.clickText("Close incident", "button", H);
await confirmDialog(p, "Close incident");
await waitFor(p, `document.querySelector('#view-help [data-status]')?.dataset.status === 'closed_by_customer'`);
R.check("G closed: read-only (no edit or close)", !(await p.has("Edit reported details", "button", H)) && !(await p.has("Close incident", "button", H)));
await review(p, "18_closed_incident", "#view-help .k-incident");
R.check("privacy (G): no ids, amounts or complaint text in storage, cookies or URL", !(await p.ev(`(() => { const all = JSON.stringify(sessionStorage) + JSON.stringify(localStorage) + document.cookie + location.href; return [${JSON.stringify(gCreated.resp.incident_id)}, ${JSON.stringify(gCreated.resp.demo_reference)}, '4999', 'Request to review'].some(v => all.includes(v)); })()`)));
R.check("privacy (G): browser contacted only the configured backend", (await p.net()).every((e) => new URL(e.url).origin === new URL(BACK).origin));
R.check("no console errors (G)", p.logs.length === 0, JSON.stringify(p.logs));
await goHomeFromHelp(p);
R.info("G Home with the linked payment check still on screen asks before clearing it (expected)", (await dialogText(p)).slice(0, 60));
if (await dialogText(p)) await confirmDialog(p, "Stay on this screen");
await p.ev("window.scrollTo(0, 0)");
await openMenuNewSession(p);
await review(p, "20_new_session_dialog");
await confirmDialog(p, "Keep current session");
await p.close();

// ---------------------------------------------------------------- H. standalone unauthorised payment
p = await newPage({ width: 390, height: 844, mobile: true });
await startStandalone(p);
await pickValue(p, "made_without_customer_authorisation");
await nextBtn(p);
await pickValue(p, "unauthorised_transaction");
await pickValue(p, "unrecognised_transaction");
await nextBtn(p);
await pickValue(p, "yes");
await pickValue(p, "otp");
await nextBtn(p);
await p.fill("#incident-reported", "2,000");
await nextBtn(p);
await waitFor(p, onPlan);
const hPlan = (await net(p, /\/protection\/plan$/)).at(-1);
R.check("H plan: unauthorised, immediate steps, official resources incl. tel:1930", JSON.parse(hPlan.body).payment_status === "made_without_customer_authorisation" && hPlan.resp.actions.some((x) => x.priority === "immediate") && (await p.ev(`!!${H}.querySelector('.k-resource a[href^="tel:1930"]')`)));
R.check("H links: https, official hosts, new tab with noopener", await p.ev(`[...${H}.querySelectorAll('.k-resource a')].every(a => (a.protocol === 'https:' && a.rel.includes('noopener') && a.target === '_blank') || a.protocol === 'tel:')`));
R.check("H incident created", await reviewAndCreate(p));
t = await helpText(p);
R.check("H wording: no fraud finding, refund or recovery claim", claims(t).length === 0 && !/fraud (confirmed|established|detected)/i.test(t));
await p.close();

// ---------------------------------------------------------------- I. complaint regeneration
p = await newPage({ width: 390, height: 844, mobile: true });
await startStandalone(p);
await pickValue(p, "made_by_customer");
await nextBtn(p);
await pickValue(p, "incorrect_amount");
await pickValue(p, "wrong_amount");
await nextBtn(p);
await pickValue(p, "no");
await nextBtn(p);
await p.fill("#incident-reported", "4999");
await p.fill("#incident-intended", "499");
await nextBtn(p);
await waitFor(p, onPlan);
await reviewAndCreate(p);
await standardDraft(p);
await waitFor(p, hasDoc);
await showTab(p, "overview");
await p.clickText("Edit reported details", "button", H);
for (let i = 0; i < 3; i += 1) await nextBtn(p);
await p.fill("#incident-reported", "5,999");
await nextBtn(p);
await p.clickFinder(`${H}.querySelector('.k-confirmbox input')`, "confirm");
await p.clickFinder(`${H}.querySelector('.k-incident-review .k-btn--primary')`, "save");
await waitFor(p, onOverview);
await showTab(p, "complaint");
t = await resolveText(p);
R.check("I amount edit: draft out of date, no copy or review", t.includes("Your draft is out of date") && !(await p.has("Copy complaint", "button", C)) && !(await p.has("I have reviewed this draft", "button", C)));
await standardDraft(p);
await waitFor(p, hasDoc);
R.check("I regenerated draft carries ₹5,999 and ₹5,500", (await p.ev(`${C}.querySelector('.k-draftdoc').innerText`)).includes("₹5,999") && (await draftCalls(p)).at(-1).resp.draft.discrepancy?.difference === "5500.00");
await openDraftOptions(p);
await p.clickFinder(`[...${C}.querySelectorAll('.k-draftoption')][1].querySelector('.k-btn')`, "open AI");
await expectState(p, `!![...${C}.querySelectorAll('.k-draftoption')][1]?.querySelector('.k-consent input[type=checkbox]')`, "the AI consent box");
R.check("I AI regeneration needs new consent (box unticked)", !(await p.ev(`[...${C}.querySelectorAll('.k-draftoption')][1].querySelector('.k-consent input').checked`)));
await p.close();

// ---------------------------------------------------------------- Hindi complaint
p = await newPage({ width: 390, height: 844, mobile: true });
await startStandalone(p, "hi");
await pickValue(p, "made_by_customer");
await nextBtn(p);
await pickValue(p, "incorrect_amount");
await pickValue(p, "wrong_amount");
await nextBtn(p);
await pickValue(p, "no");
await nextBtn(p);
await p.fill("#incident-reported", "4999");
await p.fill("#incident-intended", "499");
await pickValue(p, "upi");
await nextBtn(p);
await waitFor(p, onPlan);
await reviewAndCreate(p);
await standardDraft(p);
await waitFor(p, hasDoc);
const hiDraft = (await draftCalls(p)).at(-1);
R.check("Hindi complaint: language hi request, Hindi draft marked lang=hi", hiDraft.body === JSON.stringify({ mode: "template", language: "hi" }) && hiDraft.resp.draft.language === "hi" && (await p.ev(`${C}.querySelector('.k-draftdoc__paper').lang`)) === "hi");
await review(p, "19_hindi_complaint", "#view-help .k-draftdoc");
await p.close();

// ---------------------------------------------------------------- J. failures and recovery (doubles where noted)
const ANALYSIS_DOUBLE = (status, body, headers = {}) => `
  const f0 = window.fetch; window.__hits = 0;
  window.fetch = (u, o = {}) => {
    if (/\\/analysis\\/text$/.test(String(u))) { window.__hits++; return Promise.resolve(new Response(JSON.stringify(${JSON.stringify(body)}), { status: ${status}, headers: { 'Content-Type': 'application/json', ...${JSON.stringify(headers)} } })); }
    return f0(u, o);
  };`;
p = await newPage({ width: 390, height: 844, mobile: true, init: ANALYSIS_DOUBLE(429, { error: { code: "rate_limit_exceeded", message: "Too many requests.", details: null, request_id: "double" } }, { "Retry-After": "9" }) });
await p.goto();
await p.clickFinder("document.querySelectorAll('.k-choice')[0]", "paste");
await sleep(300);
await p.fill("#message-input", FIX.pay_electricity_499_pending);
await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
await sleep(600);
t = await ptext(p);
R.check("J [double 429 + Retry-After] rate limit shown with the wait, analyse disabled, not retried", /Too many requests\. Try again in \d+ seconds/.test(t) && (await p.ev(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0].disabled`)) && (await p.ev("window.__hits")) === 1);
await p.close();

const ASSESS_DOUBLE = (code) => `
  const f0 = window.fetch; window.__assessHits = 0;
  window.fetch = (u, o = {}) => {
    if (/\\/payments\\/assess$/.test(String(u)) && String(o.body).includes('confirmation_id')) { window.__assessHits++; return Promise.resolve(new Response(JSON.stringify({ error: { code: '${code}', message: 'm', details: null, request_id: 'double' } }), { status: ${code === "stale_confirmation" ? 409 : 422}, headers: { 'Content-Type': 'application/json' } })); }
    return f0(u, o);
  };`;
for (const code of ["stale_confirmation", "invalid_candidate"]) {
  p = await newPage({ width: 390, height: 844, mobile: true, init: ASSESS_DOUBLE(code) });
  await p.goto();
  await p.clickFinder("document.querySelectorAll('.k-choice')[1]", "upload");
  await sleep(300);
  await p.upload(`${IMAGES}/hi_electricity_1200.png`);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
  await waitFor(p, `!!${P}.querySelector('.k-panel--analysis')`, 15000);
  await toCheckout(p);
  await p.fill("#amount-input", "12000");
  await submitCheckout(p);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-confirm .k-pick')][0]`, "₹1,200");
  await p.clickFinder(`${P}.querySelector('.k-confirmpanel button[type=submit]')`, "confirm");
  await sleep(1200);
  t = await ptext(p);
  const ok =
    code === "stale_confirmation"
      ? t.includes("The amount you confirmed has changed. Please choose the amount again.") && (await p.ev(`!!${P}.querySelector('.k-confirmpanel')`))
      : t.includes("That amount choice is no longer available") && (await p.ev(`!!${P}.querySelector('.k-panel--checkout')`));
  R.check(`J [double ${code}] explained and routed back, no repeat`, ok && (await p.ev("window.__assessHits")) === 1);
  await p.close();
}

if (controlsBackend) {
  p = await newPage({ width: 390, height: 844, mobile: true });
  await p.goto();
  await analyseMessage(p, FIX.pay_electricity_499_pending);
  await toCheckout(p);
  await stopBackend();
  R.check("J backend restarted between analysis and assessment (memory cleared)", await startBackend());
  await p.fill("#amount-input", "4999");
  await p.clickFinder(`${P}.querySelector('.k-checkout__form button[type=submit]')`, "check payment");
  await sleep(1500);
  R.check("J expired analysis: 'no longer available', back to the request", (await ptext(p)).includes("This analysis is no longer available") && (await p.ev("!!document.querySelector('#message-input')")));
  await p.close();
} else R.info("J expired analysis skipped (set KAVACH_START_BACKEND=1)");

p = await newPage({ width: 390, height: 844, mobile: true });
await p.goto();
await p.clickFinder("document.querySelectorAll('.k-choice')[0]", "paste");
await sleep(300);
await p.fill("#message-input", FIX.pay_electricity_499_pending);
await p.ev(`(() => { const b = [...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]; b.click(); b.click(); b.click(); })()`);
await waitFor(p, `!!${P}.querySelector('.k-panel--analysis')`, 15000);
R.check("J duplicate clicks on Analyse: exactly one analysis request", (await net(p, /\/analysis\/text$/)).length === 1);
await p.close();

p = await newPage({
  width: 390,
  height: 844,
  mobile: true,
  init: `const f0 = window.fetch; window.fetch = (u, o = {}) => { if (/\\/analysis\\/text$/.test(String(u))) { const copy = { ...o }; delete copy.signal; return new Promise((res) => setTimeout(() => res(f0(u, copy)), 3000)); } return f0(u, o); };`,
});
await p.goto();
await p.clickFinder("document.querySelectorAll('.k-choice')[0]", "paste");
await sleep(300);
await p.fill("#message-input", FIX.pay_electricity_499_pending);
const s0 = await sessionId(p);
await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
await sleep(400);
await openMenuNewSession(p);
R.check("J new session while a request runs: the dialog says its result will not be shown", (await dialogText(p)).includes("A request is still being processed"));
await confirmDialog(p, "Start new session");
await sleep(3500);
R.check("J [double delayed answer] the late answer does not restore the old analysis", (await p.h1()) === "Check before you pay." && !(await p.ev("!!document.querySelector('.k-panel--analysis')")) && (await sessionId(p)) !== s0);
await p.close();

const failed = R.save();
await closeChrome();
await stopBackend();
process.exit(failed ? 1 : 0);
