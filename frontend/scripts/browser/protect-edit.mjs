import { BACK, closeChrome, controlsBackend, launchChrome, newPage, reporter, sleep, startBackend, stopBackend } from "./lib.mjs";
import { H, answer, english, helpButton, helpH1, helpText, hindi, net, nextBtn, onOverview, onPlan, pick, reviewAndCreate as toReviewAndCreate, startStandalone, waitFor } from "./helpers.mjs";
const R = reporter("protect-edit");
const PAID = { status: "I made the payment", category: "Wrong amount", problems: ["The amount was wrong"], sensitive: "No", details: { reported: "4,999", intended: "499", method: "UPI" } };
async function created(p) {
  await startStandalone(p); await answer(p, PAID); await waitFor(p, onPlan);
  return toReviewAndCreate(p);
}
const sess = (p) => p.ev("sessionStorage.getItem('kavach-demo-session')");
const incId = async (p) => (await net(p, /\/incidents$/)).find((e) => e.status === 201 || e.status === 200)?.resp?.incident_id;
async function editTo(p, fill) {
  await helpButton(p, "Edit reported details");
  await fill();
  await p.clickFinder(`${H}.querySelector('.k-confirmbox input')`, "confirm");
}
const saveBtn = `${H}.querySelector('.k-incident-review .k-btn--primary')`;
const api = (p, method, path, body) => p.ev(`fetch(${JSON.stringify(BACK)} + ${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, headers: { 'Content-Type': 'application/json', 'X-Demo-Session-Id': sessionStorage.getItem('kavach-demo-session') }, body: ${JSON.stringify(JSON.stringify(body))} }).then(r => r.status)`);
if (controlsBackend) await startBackend();
await launchChrome();

// Q / R / stale draft / closed
let p = await newPage({ width: 390, height: 844, mobile: true });
R.check("setup: incident created", await created(p));
let id = await incId(p);
await editTo(p, async () => { await nextBtn(p); await nextBtn(p); await nextBtn(p); await p.fill("#incident-reported", "5,999"); await nextBtn(p); });
await p.ev(`(() => { const b = ${saveBtn}; b.click(); b.click(); })()`);
await waitFor(p, onOverview);
let patches = (await net(p, /\/incidents\/[^/]+$/)).filter((e) => e.method === "PATCH");
let body = JSON.parse(patches[0].body);
R.check("Q double click on Save: exactly one PATCH", patches.length === 1, String(patches.length));
R.check("Q PATCH is update_facts, customer_confirmed true, complete facts", body.action === "update_facts" && body.customer_confirmed === true && body.facts.reported_amount === "5999.00" && body.facts.intended_amount === "499.00" && body.facts.payment_status === "made_by_customer" && Array.isArray(body.facts.reported_problems) && "sensitive_info_shared" in body.facts && "language" in body.facts, JSON.stringify(body));
R.check("Q server returns ₹5,500 difference", patches[0].resp?.discrepancy?.difference === "5500.00" || patches[0].resp?.plan?.discrepancy?.difference === "5500.00", JSON.stringify(patches[0].resp?.discrepancy ?? patches[0].resp?.plan?.discrepancy));
let t = await helpText(p);
R.check("Q dashboard: Version 2, 'Your changes were saved.', ₹5,500", t.includes("Version 2") && t.includes("Your changes were saved.") && t.includes("₹5,500"));
await editTo(p, async () => { await nextBtn(p); await nextBtn(p); await nextBtn(p); await nextBtn(p); });
await p.clickFinder(saveBtn, "save unchanged"); await sleep(400);
R.check("Q unchanged save: no PATCH sent, 'Nothing has changed yet.'", (await net(p, /\/incidents\/[^/]+$/)).filter((e) => e.method === "PATCH").length === 1 && (await helpText(p)).includes("Nothing has changed yet."));
await helpButton(p, "Cancel editing"); await sleep(300);
// R
await helpButton(p, "Edit reported details");
await pick(p, "I haven't paid"); await nextBtn(p);
R.check("R 'I haven't paid' drops the paid-only problem choices", !(await p.ev(`[...${H}.querySelectorAll('label.k-pick')].some(l => l.textContent.includes('The amount was wrong'))`)));
await pick(p, "A suspicious payment request"); await nextBtn(p); await nextBtn(p);
R.check("R amount fields gone", !(await p.ev("!!document.querySelector('#incident-reported, #incident-intended')")));
await nextBtn(p);
await p.clickFinder(`${H}.querySelector('.k-confirmbox input')`, "confirm");
await p.clickFinder(saveBtn, "save"); await waitFor(p, onOverview); await sleep(300);
patches = (await net(p, /\/incidents\/[^/]+$/)).filter((e) => e.method === "PATCH");
body = JSON.parse(patches.at(-1).body);
R.check("R PATCH: not_made, amounts null, wrong_amount dropped", body.facts.payment_status === "not_made" && body.facts.reported_amount === null && body.facts.intended_amount === null && !body.facts.reported_problems.includes("wrong_amount"), JSON.stringify(body.facts));
t = await helpText(p);
R.check("R no discrepancy returned or shown", (patches.at(-1).resp?.discrepancy ?? patches.at(-1).resp?.plan?.discrepancy ?? null) === null && !t.includes("Difference you reported"));
// stale draft (API set-up)
const ds = await api(p, "POST", `/api/v1/incidents/${id}/draft`, { mode: "template", language: "en" });
R.info("[API setup] draft created with the tab's session", String(ds));
await helpButton(p, "Refresh"); await sleep(700);
R.check("stale: refresh shows the current draft", ds < 300 && (await p.ev(`!!${H}.querySelector('.k-draftdoc')`)));
await editTo(p, async () => { await pick(p, "I made the payment"); await nextBtn(p); await pick(p, "Wrong amount"); await pick(p, "The amount was wrong"); await nextBtn(p); await nextBtn(p); await p.fill("#incident-reported", "1,000"); await p.fill("#incident-intended", "100"); await nextBtn(p); });
await p.clickFinder(saveBtn, "save"); await waitFor(p, onOverview); await sleep(300);
t = await helpText(p);
const sp = (await net(p, /\/incidents\/[^/]+$/)).filter((e) => e.method === "PATCH").at(-1).resp;
await p.clickFinder("document.querySelector('#incident-tab-complaint')", "complaint tab"); await sleep(200);
t += "\n" + (await helpText(p));
await p.clickFinder("document.querySelector('#incident-tab-overview')", "overview tab"); await sleep(200);
R.check("stale: server says draft_state stale with a notice", sp.draft_state === "stale" && !!sp.stale_draft_notice, sp.stale_draft_notice);
R.check("stale: after edit the dashboard shows the server's stale_draft_notice, status Guidance available", t.includes(sp.stale_draft_notice ?? "@@") && /Status\s*Guidance available/.test(t), t.slice(0, 900).replace(/\n+/g, " / "));
// closed
const cs = await api(p, "PATCH", `/api/v1/incidents/${id}`, { action: "close" });
R.info("[API setup] incident closed", String(cs));
await helpButton(p, "Refresh"); await sleep(700);
t = await helpText(p);
R.check("closed: no Edit button, closed note, 'Closed by you'", cs === 200 && !(await p.has("Edit reported details", "button", H)) && t.includes("This incident is closed. It can be read until it expires") && t.includes("Closed by you"));
R.check("no console errors (Q/R/stale/closed)", p.logs.length === 0, JSON.stringify(p.logs));
await p.close();

// V other session
p = await newPage({ width: 390, height: 844, mobile: true });
await created(p);
await p.ev("sessionStorage.setItem('kavach-demo-session', '22222222-2222-4222-8222-222222222222')");
await helpButton(p, "Refresh"); await sleep(800);
let g = (await net(p, /\/incidents\/[^/]+$/)).filter((e) => e.method === "GET").at(-1);
t = await helpText(p);
R.check("V other session: 404 incident_not_found", g.status === 404 && g.resp?.error?.code === "incident_not_found", JSON.stringify(g.resp));
R.check("V message names expiry or other session, offers Start again", t.includes("belongs to a different demo session") && (await p.has("Start again", "button", H)));
await helpButton(p, "Start again"); await sleep(400);
R.check("V afterwards: no Resume card", !(await p.ev("!!document.querySelector('.k-resume')")));
await p.close();

if (controlsBackend) {
// W backend restart
p = await newPage({ width: 390, height: 844, mobile: true });
await created(p);
await p.clickFinder("document.querySelector('#view-help .k-backhome')", "home"); await sleep(300);
await stopBackend(); R.check("W backend restarted (memory cleared)", await startBackend());
await p.clickFinder("document.querySelector('.k-resume .k-btn')", "resume"); await sleep(1200);
t = await helpText(p);
R.check("W resume after restart: 'no longer available' and Start again", t.includes("no longer available") && (await p.has("Start again", "button", H)));
await p.close();

// X backend down during intake
p = await newPage({ width: 390, height: 844, mobile: true });
await startStandalone(p);
await pick(p, "I made the payment"); await nextBtn(p); await pick(p, "Wrong amount"); await pick(p, "The amount was wrong"); await nextBtn(p); await pick(p, "No"); await nextBtn(p);
await p.fill("#incident-reported", "4,999"); await p.fill("#incident-intended", "499");
await stopBackend();
await nextBtn(p); await sleep(1500);
t = await helpText(p);
R.check("X backend down: 'not reachable… Your answers are kept.' with Try again", t.includes("Kavach is not reachable right now. Your answers are kept.") && (await p.has("Try again", "button", H)));
R.check("X backend up again", await startBackend());
await helpButton(p, "Try again"); await waitFor(p, `${H}.innerText.includes('₹4,500')`);
R.check("X Try again: plan with ₹4,500", (await helpText(p)).includes("₹4,500"));
await p.close();

} else R.info("W/X backend restart scenarios skipped (set KAVACH_START_BACKEND=1)");

// create timeout (test double)
p = await newPage({ width: 390, height: 844, mobile: true, init: `
  const f2 = window.fetch; window.__hung = 0;
  window.fetch = (u, o = {}) => { if ((o.method || 'GET') === 'POST' && /\\/incidents$/.test(String(u))) { window.__hung++; return new Promise((_, rej) => { o.signal?.addEventListener('abort', () => rej(new DOMException('Aborted', 'AbortError'))); }); } return f2(u, o); };` });
await startStandalone(p); await answer(p, PAID); await waitFor(p, onPlan);
await helpButton(p, "Review and create");
await p.clickFinder(`${H}.querySelector('.k-confirmbox input')`, "confirm");
await p.clickFinder(saveBtn, "create");
await waitFor(p, `${H}.innerText.includes('second record')`, 25000);
t = await helpText(p);
R.check("[double] create hangs: exactly one request", (await p.ev("window.__hung")) === 1, String(await p.ev("window.__hung")));
R.check("[double] timeout copy: outcome unknown, a second record possible, no lookup", t.includes("Starting again could create a second record") && t.includes("this demo has no way to look records up"));
await sleep(1500);
R.check("[double] still exactly one request after the timeout (no retry)", (await p.ev("window.__hung")) === 1);
await p.close();

// U new session
const openNew = async (p) => { await p.clickFinder("document.querySelector('.k-menu .k-iconbtn')", "menu"); await sleep(200); await p.clickFinder("[...document.querySelectorAll('.k-menu__item')].find(b => b.textContent.includes('New session'))", "new session"); await sleep(400); };
p = await newPage({ width: 390, height: 844, mobile: true });
await created(p);
const s1 = await sess(p);
await p.clickFinder("document.querySelector('#view-help .k-backhome')", "home"); await sleep(300);
R.check("U setup: Resume card present before reset", await p.ev("!!document.querySelector('.k-resume')"));
await openNew(p);
let dlg = await p.ev("document.querySelector('dialog[open]')?.innerText ?? ''");
R.check("U incident in memory: New session asks first and says saved records are not deleted", dlg.includes("You will lose access to the current incident") && dlg.includes("does not delete records already saved on the server"), dlg.slice(0, 160));
await p.clickFinder("[...document.querySelector('dialog[open]').querySelectorAll('button')].find(b => b.textContent.includes('Keep current session'))", "keep"); await sleep(300);
R.check("U 'Keep current session' keeps the session and Resume", (await sess(p)) === s1 && (await p.ev("!!document.querySelector('.k-resume')")));
await openNew(p);
await p.clickFinder("[...document.querySelector('dialog[open]').querySelectorAll('button')].find(b => b.textContent.includes('Start new session'))", "start"); await sleep(500);
R.check("U new session id, no Resume card, help closed", (await sess(p)) !== s1 && !(await p.ev("!!document.querySelector('.k-resume')")) && !(await p.ev("!!document.querySelector('#view-help:not([hidden])')")));
await openNew(p);
R.check("U nothing to lose: New session starts at once without a dialog", !(await p.ev("!!document.querySelector('dialog[open]')")));
await p.clickFinder("document.querySelector('.k-help .k-btn')", "help"); await sleep(400);
await pick(p, "I haven't paid");
const s2 = await sess(p);
await openNew(p);
dlg = await p.ev("document.querySelector('dialog[open]')?.innerText ?? ''");
R.check("U with unsaved answers: dialog says answers are cleared and nothing is deleted on the server", dlg.includes("Answers and results on screen will be cleared.") && dlg.includes("Nothing is deleted or closed on the server."), dlg.slice(0, 160));
await p.clickFinder("[...document.querySelector('dialog[open]').querySelectorAll('button')].find(b => b.textContent.includes('Start new session'))", "confirm"); await sleep(500);
R.check("U after confirming: new session id, back home", (await sess(p)) !== s2 && (await p.h1()) === "Check before you pay.");
await p.close();

// Y Hindi
p = await newPage({ width: 390, height: 844, mobile: true });
await startStandalone(p, "hi");
R.check("Y Hindi intake heading", (await helpH1(p)) === "आइए समझें कि क्या हुआ");
const pv = (v) => p.clickFinder(`${H}.querySelector('input[value=${v}]').closest('label')`, v);
await pv("made_by_customer"); await nextBtn(p); await pv("incorrect_amount"); await pv("wrong_amount"); await nextBtn(p); await pv("no"); await nextBtn(p);
await p.fill("#incident-reported", "4999"); await p.fill("#incident-intended", "499"); await nextBtn(p); await waitFor(p, onPlan);
let plans = await net(p, /\/protection\/plan$/);
R.check("Y Hindi plan: language hi, 'आपके अगले कदम', ₹4,500", JSON.parse(plans.at(-1).body).language === "hi" && (await helpH1(p)) === "आपके अगले कदम" && (await helpText(p)).includes("₹4,500"));
await english(p);
R.check("Y switch to English: no new request, offers 'Show these steps in English'", (await net(p, /\/protection\/plan$/)).length === plans.length && (await p.has("Show these steps in English", "button", H)));
await helpButton(p, "Show these steps in English"); await sleep(800);
plans = await net(p, /\/protection\/plan$/);
R.check("Y explicit re-request: exactly one more, language en", plans.length === 2 && JSON.parse(plans.at(-1).body).language === "en" && (await helpH1(p)) === "Your next steps");
await hindi(p);
await p.clickFinder(`[...${H}.querySelectorAll('.k-actions .k-btn--primary')].at(-1)`, "review"); await sleep(300);
await p.clickFinder(`${H}.querySelector('.k-confirmbox input')`, "confirm");
await p.clickFinder(saveBtn, "create"); await waitFor(p, onOverview);
const cr = (await net(p, /\/incidents$/)).at(-1);
R.check("Y Hindi create: language hi, 'आपकी घटना', html lang=hi", JSON.parse(cr.body).language === "hi" && (await helpH1(p)) === "आपकी घटना" && (await p.ev("document.documentElement.lang")) === "hi");
R.check("Y Hindi dashboard shows the demo notice in Hindi", (await helpText(p)).includes("केवल डेमो। कुछ भी जमा नहीं किया जाता"));
await p.fullShot("y_dashboard_hi_390");
await english(p);
R.check("Y dashboard: urgent steps visible by default", await p.ev("!!document.querySelector('#incident-plan-now')"));
await p.clickFinder("document.querySelector('#incident-tab-protection')", "protection tab"); await sleep(200);
R.check("Y dashboard switch to English: no PATCH, notes steps are in हिन्दी", (await net(p, /\/incidents\/[^/]+$/)).filter((e) => e.method === "PATCH").length === 0 && (await helpText(p)).includes("These steps are in हिन्दी"));
await p.fullShot("y_dashboard_hi_record_en_ui_390");
R.check("no console errors (Hindi)", p.logs.length === 0, JSON.stringify(p.logs));
await p.close();

// Z keyboard
p = await newPage({ width: 1280, height: 900 });
await p.goto();
const active = () => p.ev("(() => { const a = document.activeElement; return { id: a?.id, tag: a?.tagName, type: a?.type, value: a?.value, text: a?.textContent?.trim().slice(0, 60), checked: a?.checked }; })()");
async function tabTo(pred, max = 60) { for (let i = 0; i < max; i++) { await p.key("Tab", "Tab", 9); const a = await active(); if (pred(a)) return a; } return null; }
await p.ev("document.querySelector('.k-help .k-btn').focus()");
await p.key("Enter", "Enter", 13); await sleep(500);
R.check("Z Enter on Get help moves focus to the intake heading", (await active()).id === "intake-heading");
async function radioTo(value) {
  const a = await tabTo((x) => x.tag === "INPUT" && x.type === "radio");
  if (!a) return false;
  for (let i = 0; i < 8; i++) { const c = await active(); if (c.value === value && c.checked) return true; await p.key("ArrowDown", "ArrowDown", 40); }
  return false;
}
const tabBtn = (text) => tabTo((x) => x.tag === "BUTTON" && x.text?.startsWith(text));
R.check("Z arrow keys select 'I made the payment'", await radioTo("made_by_customer"));
await tabBtn("Next"); await p.key("Enter", "Enter", 13); await sleep(300);
R.check("Z current step marked aria-current: 'What happened'", (await p.ev(`${H}.querySelector('[aria-current=step]')?.textContent`)) === "What happened");
await radioTo("incorrect_amount");
await tabTo((x) => x.type === "checkbox" && x.value === "wrong_amount"); await p.key(" ", "Space", 32);
await tabBtn("Next"); await p.key("Enter", "Enter", 13); await sleep(300);
await radioTo("no");
await tabBtn("Next"); await p.key("Enter", "Enter", 13); await sleep(300);
await tabTo((x) => x.id === "incident-reported"); await p.send("Input.insertText", { text: "4999" });
await tabTo((x) => x.id === "incident-intended"); await p.send("Input.insertText", { text: "499" });
await tabBtn("Next"); await p.key("Enter", "Enter", 13); await waitFor(p, onPlan);
await tabBtn("Review and create"); await p.key("Enter", "Enter", 13); await sleep(400);
await tabTo((x) => x.type === "checkbox"); await p.key(" ", "Space", 32);
R.check("Z confirmation ticked by keyboard", await p.ev(`${H}.querySelector('.k-confirmbox input').checked`));
await tabBtn("Create incident record"); await p.key("Enter", "Enter", 13); await waitFor(p, onOverview); await sleep(400);
R.check("Z keyboard-only flow created the incident; focus on incident heading", (await helpH1(p)) === "Your incident" && (await active()).id === "incident-heading");
R.check("no console errors (keyboard)", p.logs.length === 0, JSON.stringify(p.logs));
await p.close();
const failed = R.save();
await closeChrome();
await stopBackend();
process.exit(failed ? 1 : 0);
