// Guided demonstration (6F.1): the home "Explore Kavach with sample scenarios" cards. Each scenario only prepares
// synthetic input; the customer runs the real check, and every result comes from the mock backend and local ML.
// With KAVACH_REVIEW_DIR=<dir> it writes the curated review captures there.
import fs from "node:fs";
import path from "node:path";
import { closeChrome, controlsBackend, launchChrome, newPage, reporter, sleep, startBackend, stopBackend } from "./lib.mjs";
import { H, P, expectState, hindi, net } from "./helpers.mjs";

const R = reporter("guided");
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

const card = (id) => `document.querySelector('.k-scenario[data-scenario=${id}]')`;
const heading = (p) => p.ev("document.querySelector('#result-heading')?.textContent ?? ''");
const ptext = (p) => p.ev(`${P}?.innerText ?? ''`);
const noOverflow = (p) => p.ev("document.documentElement.scrollWidth <= window.innerWidth + 1");

const TOGGLE = "document.querySelector('.k-scenarios__toggle')";
const visibleCards = (p) => p.ev("[...document.querySelectorAll('.k-scenario')].filter(c => c.checkVisibility()).length");
async function openScenario(p, id, { language = "en" } = {}) {
  await p.goto();
  if (language === "hi") await hindi(p);
  if (!(await p.ev(`!!${card(id)} && ${card(id)}.checkVisibility()`))) {
    await p.clickFinder(TOGGLE, "view all");
  }
  await p.clickFinder(card(id), id);
}
async function analyseAndContinue(p) {
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions .k-btn--primary')][0]`, "analyse");
  await expectState(p, `!!${P}.querySelector('.k-actions--analysis')`, "the analysis", 15000);
  await p.clickFinder(`[...${P}.querySelectorAll('.k-actions--analysis .k-btn')][0]`, "continue");
  await expectState(p, `!!${P}.querySelector('.k-panel--checkout')`, "the checkout");
  await expectState(p, "!!document.querySelector('#synthetic-profile-select')", "the profile list");
}
const applySuggestion = (p) => p.clickFinder(`${P}.querySelector('.k-suggestion .k-btn')`, "use suggestion");
async function submit(p) {
  const before = (await net(p, /\/payments\/assess$/)).length;
  await p.clickFinder(`${P}.querySelector('.k-checkout__form button[type=submit]')`, "check payment");
  await expectState(p, `window.__net.filter(e => e.url.endsWith('/payments/assess') && e.status).length > ${before}`, "the assessment", 15000);
  await expectState(p, `!!${P}.querySelector('.k-result')`, "the result", 15000);
  await sleep(250);
}

if (controlsBackend) await startBackend();
await launchChrome();
let p;
try {
  // Home: compact section, four featured, three more behind "View all 7 scenarios"
  p = await newPage({ width: 1280, height: 900 });
  await p.goto();
  R.check("home shows 'Explore Kavach with sample scenarios' with four featured cards", (await p.ev("document.querySelector('#scenarios-heading')?.textContent")) === "Explore Kavach with sample scenarios" && (await visibleCards(p)) === 4);
  R.check("paste, upload, samples, Get help and privacy notes are still on the home screen", await p.ev("document.querySelectorAll('.k-choice').length === 2 && !!document.querySelector('.k-samples') && !!document.querySelector('.k-help .k-btn') && !!document.querySelector('.k-privacy')"));
  R.check("no result is revealed before a check is run", !/₹4,500|₹10,800|Strong warning/.test(await p.ev("document.querySelector('.k-scenarios').innerText")));
  R.check("the first card is 'Wrong payment amount' (not 'An extra zero')", (await p.ev(`${card("wrong_amount")}?.querySelector('.k-scenario__title')?.textContent`)) === "Wrong payment amount" && (await p.ev(`${card("wrong_amount")}.getAttribute('aria-label')`)).startsWith("Wrong payment amount.") && !/extra zero/i.test(await p.ev("document.body.innerText")));
  R.check("collapsed: a native button 'View all 7 scenarios', aria-expanded=false, controls the hidden list", await p.ev(`(() => { const t = ${TOGGLE}; const list = document.getElementById(t.getAttribute('aria-controls')); return t.tagName === 'BUTTON' && t.textContent.trim() === 'View all 7 scenarios' && t.getAttribute('aria-expanded') === 'false' && list.hidden && getComputedStyle(t.querySelector('svg')).transform === 'none'; })()`));
  await capture(p, "01_home_desktop", ".k-scenarios", 120);
  await p.clickFinder(TOGGLE, "view all");
  await sleep(300);
  R.check("expanded: all seven visible, 'Show fewer scenarios', aria-expanded=true, chevron rotated", (await visibleCards(p)) === 7 && (await p.ev(`(() => { const t = ${TOGGLE}; return t.textContent.trim() === 'Show fewer scenarios' && t.getAttribute('aria-expanded') === 'true' && getComputedStyle(t.querySelector('svg')).transform !== 'none'; })()`)));
  await capture(p, "03_all_scenarios", ".k-scenarios", 80);
  await p.clickFinder(TOGGLE, "show fewer");
  R.check("collapse action hides the three extra scenarios again", (await visibleCards(p)) === 4 && (await p.ev(`${TOGGLE}.getAttribute('aria-expanded')`)) === "false");
  R.check("no network request was made by opening the scenarios", (await p.ev("window.__net.filter(e => /analysis|payments|incidents/.test(e.url)).length")) === 0);
  await p.close();

  // Keyboard: Enter and Space toggle; the extra cards join the Tab order only when shown
  p = await newPage({ width: 1280, height: 900 });
  await p.goto();
  await p.ev(`${TOGGLE}.focus()`);
  await p.key("Enter", "Enter", 13);
  await sleep(150);
  R.check("keyboard: Enter expands, focus stays on the toggle", (await p.ev(`${TOGGLE}.getAttribute('aria-expanded')`)) === "true" && (await p.ev(`document.activeElement === ${TOGGLE}`)));
  await p.key("Tab", "Tab", 9, 8);
  R.check("keyboard: Shift+Tab from the toggle reaches the last revealed card", (await p.ev("document.activeElement?.dataset?.scenario")) === "already_paid");
  await p.ev(`${TOGGLE}.focus()`);
  await p.key(" ", "Space", 32);
  await sleep(150);
  await p.key("Tab", "Tab", 9, 8);
  R.check("keyboard: Space collapses; hidden cards leave the Tab order", (await p.ev(`${TOGGLE}.getAttribute('aria-expanded')`)) === "false" && (await p.ev("document.activeElement?.dataset?.scenario")) === "lookalike");
  await p.close();

  // Reduced motion: no chevron animation
  p = await newPage({ width: 1280, height: 900 });
  await p.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await p.goto();
  R.check("reduced motion: the chevron does not animate", (await p.ev(`parseFloat(getComputedStyle(${TOGGLE}.querySelector('svg')).transitionDuration) < 0.01`)));
  await p.close();

  // Keyboard: the cards are buttons in order and reachable with Tab
  p = await newPage({ width: 390, height: 844, mobile: true });
  await p.goto();
  R.check("390 px home: no horizontal scrolling", await noOverflow(p));
  R.check("cards are native buttons with accessible names", await p.ev("[...document.querySelectorAll('.k-scenario')].every(b => b.tagName === 'BUTTON' && b.getAttribute('aria-label')?.length > 20)"));
  await capture(p, "02_home_mobile", ".k-scenarios", 80);
  await p.clickFinder(TOGGLE, "view all (mobile)");
  R.check("390 px: all seven scenarios reachable after 'View all 7 scenarios', no horizontal scrolling", (await visibleCards(p)) === 7 && (await noOverflow(p)));
  await p.close();

  // Hindi + 200% text at 320 px
  p = await newPage({ width: 320, height: 800, mobile: true, textScale: 200 });
  await p.goto();
  await hindi(p);
  R.check("Hindi: heading, 'गलत भुगतान राशि' and the toggle translated", (await p.ev("document.querySelector('#scenarios-heading')?.textContent")) === "उदाहरण स्थितियों के साथ कवच को जानें" && (await p.ev(`${card("wrong_amount")}.innerText`)).includes("गलत भुगतान राशि") && (await p.ev(`${TOGGLE}.textContent.trim()`)) === "सभी 7 स्थितियाँ देखें");
  R.check("Hindi 320 px at 200% text: no horizontal scrolling", await noOverflow(p));
  await p.clickFinder(TOGGLE, "view all (hi)");
  R.check("Hindi: expanded label 'कम स्थितियाँ दिखाएँ', seven cards, no horizontal scrolling", (await p.ev(`${TOGGLE}.textContent.trim()`)) === "कम स्थितियाँ दिखाएँ" && (await visibleCards(p)) === 7 && (await noOverflow(p)));
  await p.close();
  p = await newPage({ width: 1280, height: 900 });
  await p.goto();
  await hindi(p);
  await capture(p, "07_home_hindi", ".k-scenarios", 120);
  await p.close();

  // Scenario 1: wrong payment amount
  p = await newPage({ width: 1280, height: 900 });
  await openScenario(p, "wrong_amount");
  R.check("1 the message is filled in, nothing is analysed yet", (await p.ev("document.querySelector('#message-input')?.value")).includes("INR 499") && (await net(p, /\/analysis\/text$/)).length === 0);
  await analyseAndContinue(p);
  R.check("1 the suggestion waits for the customer (amount still empty)", (await p.ev("document.querySelector('#amount-input').value")) === "" && (await ptext(p)).includes("₹4,999"));
  await applySuggestion(p);
  R.check("1 the suggestion fills ₹4,999 and Sunrise Power Ltd", (await p.ev("document.querySelector('#amount-input').value")) === "4999.00" && (await p.ev("document.querySelector('#recipient-select')?.value")) === "merchant:mch_sunrise_power");
  await submit(p);
  R.check("1 result from the real assessment: ₹4,500 potential extra payment", (await heading(p)).includes("₹4,500") && (await net(p, /\/payments\/assess$/)).at(-1).resp.amounts.comparison.difference === "4500.00");
  await p.close();

  // Scenario 2: pressure to pay
  p = await newPage({ width: 390, height: 844, mobile: true });
  await openScenario(p, "pressure");
  await analyseAndContinue(p);
  await applySuggestion(p);
  await submit(p);
  const ev = await p.ev("[...document.querySelectorAll('.k-finding[data-finding=message_pressure] q')].map(q => q.textContent)");
  const msg = (await net(p, /\/analysis\/text$/)).at(-1).body;
  R.check("2 grounded wording evidence from the real classifier", ev.length > 0 && ev.every((e) => JSON.parse(msg).text.toLowerCase().includes(e.toLowerCase())), JSON.stringify(ev));
  await p.close();

  // Scenario 5: suspicious refund
  p = await newPage({ width: 1280, height: 900 });
  await openScenario(p, "suspicious_refund");
  await analyseAndContinue(p);
  R.check("5 the suggestion names the collect-request action", (await p.ev(`${P}.querySelector('.k-suggestion')?.innerText`)).includes("Approve"));
  await applySuggestion(p);
  R.check("5 the action is selected only after the click", await p.ev("document.querySelector('input[name=simulated_payment_action][value=approve_collect_debit]').checked"));
  await submit(p);
  R.check("5 direction conflict from the real intent check", (await heading(p)).startsWith("You expected to receive money, but this would send money") && (await ptext(p)).includes("Receive ₹2,000") && (await ptext(p)).includes("Pay ₹2,000"));
  const refundResp = (await net(p, /\/payments\/assess$/)).at(-1).resp;
  const det = await p.ev(`${P}.querySelector('.k-result__deterministic')?.innerText ?? ''`);
  R.check("5 the backend outcome is unchanged and still shown: 'Could not compare' with its own explanation", refundResp.outcome === "insufficient_information" && det.includes("Could not compare") && det.includes(refundResp.warning.body));
  R.check("5 contextual reason, supported by both responses, under the deterministic check", refundResp.signals.some((s) => s.code === "insufficient_payment_context" && s.reason === "no_payment_request") && (await p.ev(`${P}.querySelector('.k-result__deterministic [data-comparison-context=direction_not_comparable]')?.textContent ?? ''`)).startsWith("Why there is no amount comparison: the message offers money to you, but the selected action would send money from you."));
  R.check("5 the direction conflict still leads (headline before the deterministic block), no verified-recipient claim", (await p.ev(`(() => { const h = document.querySelector('#result-heading'); const d = ${P}.querySelector('.k-result__deterministic'); return !!(h.compareDocumentPosition(d) & Node.DOCUMENT_POSITION_FOLLOWING); })()`)) && !/verified|genuine|is safe/i.test(await ptext(p)));
  await capture(p, "04_refund_result");
  await p.close();

  // Scenario 5 in Hindi
  p = await newPage({ width: 1280, height: 900 });
  await openScenario(p, "suspicious_refund", { language: "hi" });
  await analyseAndContinue(p);
  await applySuggestion(p);
  await submit(p);
  R.check("5 Hindi: direction headline and the Hindi contextual reason", (await heading(p)).startsWith("आप पैसे पाने की उम्मीद कर रहे थे") && (await p.ev(`${P}.querySelector('[data-comparison-context]')?.textContent ?? ''`)).startsWith("राशि की तुलना क्यों नहीं हुई"));
  await capture(p, "08_refund_hindi");
  await p.close();

  // Scenario 4: lookalike recipient
  p = await newPage({ width: 1280, height: 900 });
  await openScenario(p, "lookalike");
  await analyseAndContinue(p);
  await applySuggestion(p);
  R.check("4 the typed handle is the lookalike", (await p.ev("document.querySelector('#handle-input')?.value")) === "sunrlse.power@kavachdemo");
  await submit(p);
  const t4 = await ptext(p);
  R.check("4 lookalike warning, no verification claim", (await p.ev("!!document.querySelector('.k-finding[data-finding=lookalike_recipient]')")) && t4.includes("cannot confirm who either recipient is") && !/verified recipient|is fraudulent/i.test(t4));
  await p.close();

  // Scenario 3: unusual bill (anomaly simulator)
  p = await newPage({ width: 1280, height: 900 });
  await openScenario(p, "unusual_bill");
  await expectState(p, "!!document.querySelector('#anomaly-sim-heading')", "the simulator");
  await expectState(p, "!!document.querySelector('.k-anomaly')", "the anomaly result", 15000);
  const t3 = await p.ev("document.querySelector('.k-anomaly').innerText");
  R.check("3 simulator: real anomaly result with typical ₹510, ₹12,000 and the chart", t3.includes("₹510") && t3.includes("₹12,000") && (await p.ev("!!document.querySelector('.k-anomaly .k-anomchart')")) && t3.includes("Based on a synthetic demonstration profile."));
  await p.close();

  // Scenario 6: Hindi screenshot, confirmation, ₹10,800
  p = await newPage({ width: 390, height: 844, mobile: true });
  await openScenario(p, "hindi_screenshot");
  await expectState(p, "!!document.querySelector('input[type=file]') && !!document.querySelector('#view-payment img')", "the synthetic screenshot preview", 8000);
  R.check("6 the synthetic screenshot is loaded through the upload, not analysed yet", (await net(p, /\/analysis\/image$/)).length === 0);
  await analyseAndContinue(p);
  await applySuggestion(p);
  await submit(p);
  R.check("6 the real assessment asks for confirmation first", (await net(p, /\/payments\/assess$/)).at(-1).resp.outcome === "confirmation_required");
  await p.clickFinder(`[...${P}.querySelectorAll('.k-confirm .k-pick')][0]`, "₹1,200");
  await p.clickFinder(`${P}.querySelector('.k-confirmpanel button[type=submit]')`, "confirm");
  await expectState(p, `window.__net.filter(e => e.url.endsWith('/payments/assess') && e.status).length >= 2`, "the reassessment", 15000);
  await expectState(p, `!${P}.querySelector('.k-confirmpanel')`, "the result after confirmation");
  R.check("6 after confirming ₹1,200: ₹10,800 potential extra payment", (await net(p, /\/payments\/assess$/)).at(-1).resp.amounts.comparison.difference === "10800.00" && (await ptext(p)).includes("₹10,800"));
  await p.close();

  // Scenario 7: already paid → Get help, nothing preselected or created
  p = await newPage({ width: 1280, height: 900 });
  await openScenario(p, "already_paid");
  await expectState(p, `!!${H}?.querySelector('h1')`, "the help journey");
  R.check("7 help opens with nothing preselected and no incident created", (await p.ev(`${H}.querySelectorAll('input:checked').length`)) === 0 && (await net(p, /\/incidents$/)).length === 0);
  await p.close();

  // Cancellation without data loss, no stale results, normal entry
  p = await newPage({ width: 1280, height: 900 });
  await openScenario(p, "wrong_amount");
  await analyseAndContinue(p);
  await p.fill("#amount-input", "777");
  await applySuggestion(p);
  await expectState(p, "!!document.querySelector('dialog[open]')", "the replace dialog");
  R.check("entered values: the suggestion asks before replacing them", (await p.ev("document.querySelector('dialog[open]').innerText")).includes("Replace what you entered?"));
  await p.clickFinder("[...document.querySelector('dialog[open]').querySelectorAll('button')].find(b => b.textContent === 'Keep my entries')", "keep");
  await sleep(200);
  R.check("cancelling keeps the entered amount", (await p.ev("document.querySelector('#amount-input').value")) === "777");
  await p.clickFinder("document.querySelector('.k-backhome')", "home");
  await sleep(300);
  if (await p.ev("!!document.querySelector('dialog[open]')")) await p.clickFinder("[...document.querySelector('dialog[open]').querySelectorAll('button')].find(b => b.className.includes('danger'))", "leave");
  await expectState(p, "!!document.querySelector('.k-scenarios')", "home");
  const session = await p.ev("sessionStorage.getItem('kavach-demo-session')");
  await p.clickFinder(card("suspicious_refund"), "refund");
  R.check("a new scenario starts clean: no old result or amount", !(await p.ev(`!!${P}.querySelector('.k-result')`)) && (await p.ev("document.querySelector('#message-input')?.value")).includes("refund"));
  R.check("the demo session is kept between scenarios", (await p.ev("sessionStorage.getItem('kavach-demo-session')")) === session);
  await p.close();
  p = await newPage({ width: 1280, height: 900 });
  await p.goto();
  await p.clickFinder("document.querySelectorAll('.k-choice')[0]", "paste");
  await sleep(300);
  R.check("normal entry: paste starts empty with no scenario suggestion", (await p.ev("document.querySelector('#message-input')?.value")) === "");
  R.check("no console errors (last page)", p.logs.length === 0, JSON.stringify(p.logs));
  await p.close();
} catch (error) {
  R.check("guided suite completed", false, String(error));
}
const failed = R.save();
await closeChrome();
await stopBackend();
process.exit(failed ? 1 : 0);
