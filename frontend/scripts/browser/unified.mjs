// Unified payment result (6E.AI.3): one coherent result from the authoritative assessment and the optional local
// checks. Scenarios A–L against the production build and a mock backend. Lines marked [double] use a controlled
// test double injected into the page. With KAVACH_REVIEW_DIR=<dir> it also writes the curated review captures there.
import fs from "node:fs";
import path from "node:path";
import { FIXTURES as FIX, IMAGES, closeChrome, controlsBackend, launchChrome, newPage, reporter, sleep, startBackend, stopBackend } from "./lib.mjs";
import { P, expectState, hindi, net } from "./helpers.mjs";

const R = reporter("unified");
const REVIEW = process.env.KAVACH_REVIEW_DIR ?? null;
if (REVIEW) fs.mkdirSync(REVIEW, { recursive: true });

async function capture(p, name, selector = null, offset = 72) {
  if (!REVIEW) return;
  if (selector) await p.ev(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (el) { el.scrollIntoView({ block: 'start' }); window.scrollBy(0, -${offset}); } })()`);
  else await p.ev("window.scrollTo(0, 0)");
  await sleep(400);
  const shot = await p.send("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(path.join(REVIEW, `${name}.png`), Buffer.from(shot.result.data, "base64"));
}

const ptext = (p) => p.ev(`${P}?.innerText ?? ''`);
const badge = (p) => p.ev("document.querySelector('#result-badge')?.textContent ?? ''");
const heading = (p) => p.ev("document.querySelector('#result-heading')?.textContent ?? ''");
const findings = (p) => p.ev("[...document.querySelectorAll('.k-finding')].map(f => f.dataset.finding + ':' + (f.classList.contains('k-finding--high') ? 'high' : 'review'))");
const primaryButton = (p) => p.ev(`[...${P}.querySelectorAll('.k-result .k-actions .k-btn--primary')][0]?.textContent ?? ''`);
const checkStates = (p) => p.ev("Object.fromEntries([...document.querySelectorAll('.k-checks__item')].map(i => [i.dataset.check, i.dataset.state]))");

async function analyse(p, { text, image }) {
  if (image) {
    await p.clickFinder("document.querySelectorAll('.k-choice')[1]", "upload");
    await sleep(300);
    await p.upload(`${IMAGES}/${image}`);
  } else {
    await p.clickFinder("document.querySelectorAll('.k-choice')[0]", "paste");
    await sleep(300);
    await p.fill("#message-input", text);
  }
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
  await expectState(p, `!!${P}.querySelector('.k-actions--analysis')`, "the analysis", 15000);
}

async function toCheckout(p) {
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions--analysis .k-btn')][0]`, "continue");
  await expectState(p, `!!${P}.querySelector('.k-panel--checkout')`, "the checkout");
  await expectState(p, "!!document.querySelector('#synthetic-profile-select')", "the profile list");
}

async function checkout(p, { amount, merchant, handle, profile, action }) {
  if (profile) await p.setValue("#synthetic-profile-select", profile);
  if (amount !== undefined) await p.fill("#amount-input", amount);
  if (merchant) {
    await p.ev(`(() => { const el = document.querySelector('#recipient-select'); const opt = [...el.options].find(o => o.textContent.includes(${JSON.stringify(merchant)})); if (!opt) throw new Error('merchant option not found'); Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, opt.value); el.dispatchEvent(new Event('change', { bubbles: true })); })()`);
    await sleep(150);
  }
  if (handle) {
    await p.setValue("#recipient-select", "handle");
    await p.fill("#handle-input", handle);
  }
  if (action) await p.clickFinder(`document.querySelector('input[name=simulated_payment_action][value=${action}]').closest('label')`, action);
}

async function submit(p) {
  const before = (await net(p, /\/payments\/assess$/)).length;
  await p.clickFinder(`${P}.querySelector('.k-checkout__form button[type=submit]')`, "check payment");
  await expectState(p, `window.__net.filter(e => e.url.endsWith('/payments/assess') && e.status).length > ${before}`, "the assessment", 15000);
  await expectState(p, `!!${P}.querySelector('.k-result')`, "the result", 15000);
  await sleep(250);
}

async function journey(p, { lang = "en", text, image, ...pay }) {
  await p.goto();
  if (lang === "hi") await hindi(p);
  await analyse(p, { text, image });
  await toCheckout(p);
  await checkout(p, pay);
  await submit(p);
}

const lastAssess = async (p) => (await net(p, /\/payments\/assess$/)).at(-1)?.resp ?? null;
const noOverflow = (p) => p.ev("document.documentElement.scrollWidth <= window.innerWidth + 1");

if (controlsBackend) await startBackend();
await launchChrome();
let p;
try {
  // 01 home
  p = await newPage({ width: 1280, height: 900 });
  await p.goto();
  await capture(p, "01_home_desktop");
  await p.close();

  // A. ₹499 requested vs ₹4,999 entered
  p = await newPage({ width: 390, height: 844, mobile: true });
  await journey(p, { text: FIX.pay_electricity_499_pending, amount: "4999", merchant: "Sunrise Power" });
  let t = await ptext(p);
  R.check("A ₹499 vs ₹4,999: the authoritative ₹4,500 warning still leads", (await heading(p)).includes("₹4,500") && (await badge(p)) === "Strong warning" && t.includes("₹4,999"));
  R.check("A no advisory headline replaces the deterministic one", !(await p.ev("!!document.querySelector('.k-result__deterministic')")));
  await capture(p, "02_amount_warning_mobile");
  await p.close();

  // B. screenshot ₹1,200 confirmed vs ₹12,000
  p = await newPage({ width: 1280, height: 900 });
  await journey(p, { image: "hi_electricity_1200.png", amount: "12000" });
  R.check("B screenshot: confirmation first, no advisory findings shown yet", (await lastAssess(p))?.outcome === "confirmation_required" && (await findings(p)).length === 0);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-confirm .k-pick')][0]`, "₹1,200");
  await p.clickFinder(`${P}.querySelector('.k-confirmpanel button[type=submit]')`, "confirm");
  await expectState(p, `window.__net.filter(e => e.url.endsWith('/payments/assess') && e.status).length >= 2`, "the reassessment", 15000);
  await expectState(p, `!${P}.querySelector('.k-confirmpanel')`, "the result after confirmation");
  const b = await lastAssess(p);
  R.check("B ₹1,200 confirmed vs ₹12,000: difference ₹10,800 unchanged", b?.amounts?.comparison?.difference === "10800.00" && (await ptext(p)).includes("₹10,800"));
  await p.close();

  // C. expected ₹2,000 refund vs outgoing payment
  p = await newPage({ width: 1280, height: 900 });
  await journey(p, { text: FIX.pay_refund_collect_2000, amount: "2000", action: "approve_collect_debit" });
  t = await ptext(p);
  R.check("C refund vs debit: the direction conflict is the headline", (await heading(p)).startsWith("You expected to receive money") && (await badge(p)) === "Direction conflict");
  R.check("C the summary names both actions (Receive ₹2,000 / Pay ₹2,000)", t.includes("Receive ₹2,000") && t.includes("Pay ₹2,000"));
  R.check("C the deterministic result stays visible, labelled", await p.ev("document.querySelector('.k-result__deterministic')?.innerText.includes('Amount and recipient check')"));
  R.check("C badge announced as an alert", (await p.ev("document.querySelector('#result-badge')?.getAttribute('role')")) === "alert");
  R.check("C primary action is reviewing details, not finishing", (await primaryButton(p)) === "Review payment details");
  R.check("C one direction finding, not duplicated", (await findings(p)).filter((f) => f.startsWith("direction_conflict")).length === 1);
  await capture(p, "03_unified_warning_desktop");
  await capture(p, "08_refund_intent_warning", ".k-findings");
  // J. edit: choose "check only" and recheck: the old direction warning must not remain
  await p.clickFinder(`[...${P}.querySelectorAll('.k-result .k-actions .k-btn')].find(b => b.textContent === 'Review payment details')`, "review details");
  await expectState(p, `!!${P}.querySelector('.k-panel--checkout')`, "the checkout");
  R.check("J editing leaves no stale result on screen", !(await p.ev(`!!${P}.querySelector('.k-result')`)));
  await checkout(p, { action: "check_only" });
  await submit(p);
  R.check("J after changing the action the direction conflict is gone", !(await findings(p)).some((f) => f.startsWith("direction_conflict")) && !(await heading(p)).startsWith("You expected"));
  await p.close();

  // D. unusual ₹12,000 against a typical ₹510 (synthetic household profile), via "Load anomaly demo"
  p = await newPage({ width: 1280, height: 900 });
  await p.goto();
  await analyse(p, { text: FIX.pay_electricity_499_pending });
  await toCheckout(p);
  await p.clickFinder("[...document.querySelectorAll('button')].find(b => b.textContent.includes('12,000') && b.offsetParent !== null)", "load demo");
  await sleep(300);
  R.check("D/K empty form: the demo fills in without asking", !(await p.ev("!!document.querySelector('dialog[open]')")) && (await p.ev("document.querySelector('#amount-input').value")) === "12000.00");
  await submit(p);
  t = await ptext(p);
  R.check("D strong amount warning still leads; unusual payment named in the summary", (await badge(p)) === "Strong warning" && (await p.ev("document.querySelector('.k-result__also')?.innerText.includes('Unusual payment')")));
  R.check("D behavioural explanation: typical ₹510, this payment ₹12,000, 23.53 times", t.includes("₹510") && t.includes("₹12,000") && t.includes("23.53"));
  R.check("D synthetic disclosure visible next to the chart", await p.ev("!!document.querySelector('.k-finding[data-finding=unusual_amount] .k-finding__synthetic') && document.querySelector('.k-finding[data-finding=unusual_amount]').innerText.includes('Based on a synthetic demonstration profile.')"));
  R.check("D chart has a text alternative and draws no invented points", await p.ev("(() => { const f = document.querySelector('.k-anomchart'); return !!f && f.querySelectorAll('.k-anomchart__row').length === 3 && !!f.querySelector('table') && f.innerText.includes('₹480'); })()"));
  await capture(p, "05_anomaly_chart_desktop", ".k-finding[data-finding=unusual_amount]");
  await p.close();
  p = await newPage({ width: 390, height: 844, mobile: true });
  await journey(p, { text: FIX.pay_electricity_499_pending, profile: "household_customer", amount: "12000", merchant: "Sunrise Power" });
  R.check("D 390 px: the chart fits without horizontal scrolling", await noOverflow(p));
  await capture(p, "06_anomaly_chart_mobile", ".k-anomchart", 120);
  await p.close();

  // E. lookalike recipient handle
  p = await newPage({ width: 1280, height: 900 });
  await journey(p, { text: FIX.pay_electricity_499_pending, amount: "499", handle: "sunrlse.power@kavachdemo" });
  t = await ptext(p);
  R.check("E expected and selected recipients are both visible", await p.ev("(() => { const f = document.querySelector('.k-finding[data-finding=lookalike_recipient]'); return !!f && f.innerText.includes('sunrlse.power@kavachdemo') && f.innerText.includes('Expected'); })()"));
  R.check("E no identity verification claim", !/verified recipient|recipient is verified|genuine recipient/i.test(t) && t.includes("cannot confirm who either recipient is"));
  await capture(p, "07_recipient_impersonation", ".k-findings");
  await p.close();

  // F. threatening urgent electricity request
  p = await newPage({ width: 390, height: 844, mobile: true });
  await journey(p, { text: FIX.urgent_electricity_bill_499, amount: "499" });
  const evidence = await p.ev("[...document.querySelectorAll('.k-finding[data-finding=message_pressure] q')].map(q => q.textContent)");
  R.check("F message finding shows evidence copied from the message", evidence.length > 0 && evidence.every((e) => FIX.urgent_electricity_bill_499.toLowerCase().includes(e.toLowerCase())), JSON.stringify(evidence));
  R.check("F an actionable next step is given", await p.ev("!!document.querySelector('.k-finding[data-finding=message_pressure] .k-finding__next')"));
  R.check("F no fraud certainty claimed", !/is a scam|confirmed fraud|ai confirms/i.test(await ptext(p)));
  await capture(p, "04_scam_evidence_mobile", ".k-finding[data-finding=message_pressure]");
  await p.close();

  // G. legitimate routine reminder
  p = await newPage({ width: 1280, height: 900 });
  await journey(p, { text: FIX.routine_bill_reminder, amount: "799" });
  const g = await findings(p);
  R.check("G routine reminder: no high concern and no advisory headline", !g.some((f) => f.endsWith(":high")) && !(await p.ev("!!document.querySelector('.k-result__deterministic')")), JSON.stringify(g));
  await p.close();

  // H. multiple warnings: refund collect + lookalike handle + synthetic profile
  p = await newPage({ width: 1280, height: 900 });
  await journey(p, { text: FIX.pay_refund_collect_2000, profile: "household_customer", amount: "12000", handle: "sunrlse.power@kavachdemo", action: "approve_collect_debit" });
  const h = await findings(p);
  R.check("H the direction conflict leads; other high findings are listed once", (await heading(p)).startsWith("You expected to receive money") && h[0]?.startsWith("direction_conflict") && new Set(h).size === h.length, JSON.stringify(h));
  R.check("H the summary also names the other important findings", await p.ev("!!document.querySelector('.k-result__also')"));
  R.check("H no contradictory primary actions (one primary button, not Finish)", (await p.ev(`${P}.querySelectorAll('.k-result .k-actions .k-btn--primary').length`)) === 1 && !(await primaryButton(p)).includes("Finish"));
  await capture(p, "09_multiple_warnings");
  await p.close();

  // I. optional checks unavailable [double]
  const failML = "(() => { const f = window.fetch; window.fetch = (url, opts) => /\\/payments\\/(anomaly|impersonation-check|intent-check)$/.test(String(url)) ? Promise.resolve(new Response(JSON.stringify({ error: { code: 'service_busy', message: 'busy', details: null, request_id: 'x' } }), { status: 503, headers: { 'Content-Type': 'application/json' } })) : f(url, opts); })();";
  p = await newPage({ width: 1280, height: 900, init: failML });
  await journey(p, { text: FIX.pay_electricity_499_pending, profile: "household_customer", amount: "4999", merchant: "Sunrise Power" });
  const states = await checkStates(p);
  R.check("I [double] the core ₹4,500 assessment is still shown", (await heading(p)).includes("₹4,500"));
  R.check("I [double] failed checks are disclosed as unavailable, not as clear", states.anomaly === "unavailable" && states.intent === "unavailable" && states.impersonation === "unavailable" && (await ptext(p)).includes("Some additional checks were unavailable"), JSON.stringify(states));
  await capture(p, "10_unavailable_checks", ".k-checks", 160);
  await p.close();

  // K. demo overwrite confirmation keeps entries when cancelled
  p = await newPage({ width: 390, height: 844, mobile: true });
  await p.goto();
  await analyse(p, { text: FIX.pay_electricity_499_pending });
  await toCheckout(p);
  await p.fill("#amount-input", "777");
  await p.clickFinder("[...document.querySelectorAll('button')].find(b => b.textContent.includes('12,000') && b.offsetParent !== null)", "load demo");
  await expectState(p, "!!document.querySelector('dialog[open]')", "the replace dialog");
  R.check("K entered values: the demo asks before replacing them", (await p.ev("document.querySelector('dialog[open]').innerText")).includes("Replace the payment you entered?"));
  R.check("K the safe choice has focus", (await p.ev("document.activeElement?.textContent")) === "Keep my entries");
  await capture(p, "12_simulator_confirmation");
  await p.clickFinder("[...document.querySelector('dialog[open]').querySelectorAll('button')].find(b => b.textContent === 'Keep my entries')", "keep");
  await sleep(250);
  R.check("K cancelling preserves the entered amount", (await p.ev("document.querySelector('#amount-input').value")) === "777" && !(await p.ev("!!document.querySelector('dialog[open]')")));
  await p.close();

  // L. Hindi and 200% text
  p = await newPage({ width: 390, height: 844, mobile: true, textScale: 200 });
  await journey(p, { lang: "hi", text: FIX.pay_refund_collect_2000, amount: "2000", action: "approve_collect_debit" });
  R.check("L Hindi: Devanagari headline for the direction conflict", (await heading(p)).startsWith("आप पैसे पाने की उम्मीद") && (await p.ev("document.documentElement.lang")) === "hi");
  R.check("L Hindi 200% text: no horizontal overflow", await noOverflow(p));
  R.check("L Hindi: the findings heading is translated", (await ptext(p)).includes("कवच आपसे यह जाँच क्यों करवा रहा है"));
  await p.close();
  p = await newPage({ width: 1280, height: 900 });
  await journey(p, { lang: "hi", text: FIX.pay_electricity_499_pending, profile: "household_customer", amount: "12000", merchant: "Sunrise Power" });
  R.check("L Hindi: synthetic disclosure and chart labels translated", (await ptext(p)).includes("एक सिंथेटिक (काल्पनिक) प्रदर्शन प्रोफ़ाइल पर आधारित।") && (await ptext(p)).includes("सामान्य भुगतान"));
  await capture(p, "11_hindi_result");
  R.check("no console errors (last page)", p.logs.length === 0, JSON.stringify(p.logs));
  await p.close();
} catch (error) {
  R.check("unified suite completed", false, String(error));
}
const failed = R.save();
await closeChrome();
await stopBackend();
process.exit(failed ? 1 : 0);
