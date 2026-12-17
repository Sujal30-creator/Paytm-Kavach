// RESOLVE (6B.3): complaint drafts, consent, preview, copy, review, stale drafts, allowance, failures, external
// submission, closure, new-session protection, Hindi and other-session/expired records.
// Real browser against the production build and a mock + memory backend. Lines marked [double] use a controlled
// test double injected before page scripts. Lines marked [API setup] prepare or probe state with a direct API call.
import { BACK, closeChrome, controlsBackend, launchChrome, newPage, reporter, sleep, startBackend, stopBackend } from "./lib.mjs";
import { C, H, aiDraft, confirmDialog, createPaidIncident, createdIncident, dialogText, draftCalls, english, goHomeFromHelp, helpButton, helpH1, helpText, nextBtn, openMenuNewSession, patchCalls, resolveText, sessionId, standardDraft, waitFor, activeTab, openDraftOptions, showTab,
} from "./helpers.mjs";

const R = reporter("resolve");
const BANNED = /\b(complaint (has been |was )?(filed|submitted) (to|with)|money (was |has been )?recovered|refund (is )?guaranteed|verified complaint|bank-verified|guaranteed resolution|get your money back)\b/i;
const hasDoc = `!!${C}?.querySelector('.k-draftdoc')`;
const docText = (p) => p.ev(`${C}?.querySelector('.k-draftdoc')?.innerText ?? ''`);
const sourceChip = (p) => p.ev(`${C}?.querySelector('.k-draftdoc [data-source]')?.dataset.source ?? null`);
const statusChip = (p) => p.ev(`document.querySelector('#view-help [data-status]')?.dataset.status ?? null`);
const lastDraft = async (p) => (await draftCalls(p)).at(-1);
const api = (p, method, pathName, body) =>
  p.ev(`fetch(${JSON.stringify(BACK)} + ${JSON.stringify(pathName)}, { method: ${JSON.stringify(method)}, headers: { 'Content-Type': 'application/json', 'X-Demo-Session-Id': sessionStorage.getItem('kavach-demo-session') }, body: ${body ? JSON.stringify(JSON.stringify(body)) : "undefined"} }).then(async r => ({ status: r.status, code: (await r.json().catch(() => ({})))?.error?.code ?? null }))`);
/** [double] capture what the page writes to the clipboard, and count session-id writes. */
const CLIPBOARD_CAPTURE = `
  window.__clip = [];
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async (t) => { window.__clip.push(t); } } });
  window.__sessionWrites = 0;
  const realSet = Storage.prototype.setItem;
  Storage.prototype.setItem = function (k, v) { if (k === 'kavach-demo-session') window.__sessionWrites++; return realSet.call(this, k, v); };
`;

if (controlsBackend) R.check("backend started (mock AI, memory storage)", await startBackend());
await launchChrome();

// ---------------------------------------------------------------- main journey (390 px)
let p = await newPage({ width: 390, height: 844, mobile: true, init: CLIPBOARD_CAPTURE });
R.check("A/D create: paid 4,999 when 499 intended, incident page shown", await createPaidIncident(p));
const created = await createdIncident(p);
let t = await helpText(p);
R.check("E dashboard: '₹4,500 difference reported' and the customer's own amounts", t.includes("₹4,500 difference reported") && t.includes("You reported paying ₹4,999 when you intended to pay ₹499."));
R.check("dashboard: next step is 'Prepare your complaint', draft not requested automatically", /your next step/i.test(t) && t.includes("Prepare your complaint") && (await draftCalls(p)).length === 0);
R.check("dashboard: three sections (Overview, Protection, Complaint) as tabs, Overview shown first", (await p.ev("[...document.querySelectorAll('.k-tabs [role=tab]')].map(x => x.textContent).join('|')")) === "Overview|Protection|Complaint" && (await activeTab(p)) === "overview" && (await p.ev("document.querySelector('#incident-panel-complaint').hidden && document.querySelector('#incident-panel-protection').hidden")));
R.check("dashboard: Overview keeps the urgent 'Do this now' steps visible", await p.ev(`(() => { const u = document.querySelector('#incident-panel-overview .k-urgent'); return !!u && u.offsetParent !== null && u.querySelectorAll('li').length > 0; })()`));
await p.clickText("Review protection steps", "button", H);
await sleep(400);
R.check("'Review protection steps' opens the Protection section with official resources, focus on its heading", (await activeTab(p)) === "protection" && (await p.ev("document.activeElement?.id")) === "incident-protection-heading" && (await p.ev("document.querySelector('#incident-plan-resources')?.offsetParent !== null")));
await p.fullShot("02b_protection_section_en_390");
await showTab(p, "overview");
R.check("switching sections sends no request", (await draftCalls(p)).length === 0 && (await patchCalls(p)).length === 0);
await p.fullShot("02_dashboard_en_390");
await p.clickText("Go to complaint preparation", "button", H);
await sleep(500);
R.check("'Go to complaint preparation' opens the Complaint section and focuses it", (await activeTab(p)) === "complaint" && (await p.ev("document.activeElement?.id")) === "complaint-heading");
await p.shot("03_template_selection_en_390");

// F/G template
await p.ev(`(() => { const b = [...${C}.querySelectorAll('.k-draftoption')][0].querySelector('.k-btn'); b.click(); b.click(); })()`);
await waitFor(p, hasDoc);
let drafts = await draftCalls(p);
R.check("F repeated clicks: exactly one template request", drafts.length === 1, String(drafts.length));
R.check("F template body is exactly { mode: template, language: en }", drafts[0].body === JSON.stringify({ mode: "template", language: "en" }), drafts[0].body);
const template = drafts[0].resp;
t = await docText(p);
R.check("G preview: labelled 'Draft for your review' and 'Kavach standard template'", t.includes("Draft for your review") && t.includes("Kavach standard template") && (await sourceChip(p)) === "template");
R.check("G preview: subject, summary and discrepancy are the server's text", t.includes(template.draft.subject) && t.includes(template.draft.summary) && t.includes(template.draft.discrepancy.text));
R.check("G status from the server: draft_prepared; preview not marked reviewed", template.status === "draft_prepared" && (await statusChip(p)) === "draft_prepared" && t.includes("Current, not reviewed"));
R.check("G nothing invented: no UTR, transaction id or complaint number in the preview", !/\bUTR\b|transaction id|complaint no\.?\s*\d/i.test(t) && claimsOk(t), t.slice(0, 120));
await p.fullShot("06_template_preview_en_390");

// H copy
await p.clickText("Copy complaint", "button", C);
await sleep(300);
const clip = await p.ev("window.__clip");
R.check("H [double clipboard capture] Copy writes exactly copy_text (one write)", clip.length === 1 && clip[0] === template.draft.copy_text);
R.check("H success shown only after the write; copy sends no PATCH (not reviewed, not sent)", (await resolveText(p)).includes("Copied. Paste it wherever you choose to send it. Kavach has not sent it.") && (await patchCalls(p)).length === 0);
await p.shot("08_copy_confirmation_en_390");
await p.clickText("Show the exact text to copy", "button", C);
R.check("H exact text area holds copy_text, read-only", (await p.ev(`${C}.querySelector('textarea').value`)) === template.draft.copy_text && (await p.ev(`${C}.querySelector('textarea').readOnly`)));

// I consent required
const aiOption = `[...${C}.querySelectorAll('.k-draftoption')][1]`;
R.check("with a current draft the generation choices are collapsed behind 'Prepare another draft'", !(await p.ev(`!!${C}.querySelector('.k-draftoption')`)) && (await p.has("Prepare another draft", "button", C)));
await openDraftOptions(p);
await p.clickFinder(`${aiOption}.querySelector('.k-btn')`, "open AI");
await sleep(200);
t = await p.ev(`${aiOption}.innerText`);
R.check("I consent notice shown, box not ticked, mock disclosure from readiness", t.includes("Before you prepare with AI") && !(await p.ev(`${aiOption}.querySelector('input[type=checkbox]').checked`)) && (await p.ev(`${aiOption}.querySelector('[data-disclosure]').dataset.disclosure`)) === "mock");
R.check("I disclosure: offline demo generator, and what live would send", t.includes("offline demo generator") && t.includes("never your amounts, dates, names or description"));
R.check("I allowance from the server: 3 of 3", t.includes("AI drafts left for this incident: 3 of 3."));
await p.clickFinder(`${aiOption}.querySelector('.k-consent .k-btn--primary')`, "prepare without consent");
await sleep(300);
R.check("I pressing 'Prepare with AI' without consent sends nothing and asks for agreement", (await draftCalls(p)).length === 1 && (await p.ev(`${aiOption}.innerText`)).includes("Tick the box to agree before preparing with AI."));
await p.fullShot("04_ai_consent_en_390");

// L replacement confirmation, then J one AI request
await p.clickFinder(`${aiOption}.querySelector('.k-consent input[type=checkbox]')`, "consent");
await p.clickFinder(`${aiOption}.querySelector('.k-consent .k-btn--primary')`, "prepare with AI");
await sleep(300);
let dlg = await dialogText(p);
R.check("L replacing a current draft asks first ('Replace the current draft?')", dlg.includes("Replace the current draft?") && (await draftCalls(p)).length === 1);
R.check("L the safe choice has focus: 'Keep current draft'", (await p.ev("document.activeElement?.textContent?.trim()")) === "Keep current draft");
await confirmDialog(p, "Keep current draft");
R.check("L keeping the draft sends nothing and clears consent", (await draftCalls(p)).length === 1 && !(await p.ev(`${aiOption}.querySelector('input[type=checkbox]')?.checked ?? false`)));
await aiDraft(p);
await confirmDialog(p, "Replace draft");
await waitFor(p, `${C}?.querySelector('.k-draftdoc [data-source]')?.dataset.source === 'mock'`);
drafts = await draftCalls(p);
R.check("J explicit consent: exactly one AI request with consent_external_ai true", drafts.length === 2 && drafts[1].body === JSON.stringify({ mode: "ai", language: "en", consent_external_ai: true }), drafts[1].body);
const mockDraft = drafts[1].resp;
t = await docText(p);
R.check("K mock output labelled 'Demo AI generator (offline, simulated)', never live", mockDraft.draft.generation.execution === "mock" && t.includes("Demo AI generator (offline, simulated)") && !t.includes("AI-assisted wording"));
R.check("K allowance re-read from the server: 2 of 3", (await resolveText(p)).includes("AI drafts left for this incident: 2 of 3.") && mockDraft.ai_drafts.remaining === 2);
R.check("K consent is not reused: the box is cleared after the request", !(await p.ev(`${aiOption}?.querySelector('.k-consent input[type=checkbox]')?.checked ?? false`)));
await p.fullShot("07_mock_ai_preview_en_390");

// M review
await p.ev(`(() => { const b = [...${C}.querySelectorAll('.k-draftreview .k-btn')][0]; b.click(); b.click(); })()`);
await waitFor(p, `${C}?.innerText.includes('You marked this draft as reviewed')`);
let patches = await patchCalls(p);
R.check("M review: one PATCH { action: mark_reviewed } despite a double click", patches.length === 1 && patches[0].body === JSON.stringify({ action: "mark_reviewed" }));
R.check("M review state from the server: customer_reviewed, 'your own check'", patches[0].resp.status === "customer_reviewed" && (await resolveText(p)).includes("No bank or authority has checked it."));
await p.fullShot("09_customer_review_en_390");

// description-only edit keeps the draft current (server decides)
await showTab(p, "overview");
await helpButton(p, "Edit reported details");
await nextBtn(p);
await nextBtn(p);
await nextBtn(p);
await p.fill("#incident-description", "Synthetic note: paid from the demo app.");
await nextBtn(p);
await p.clickFinder(`${H}.querySelector('.k-confirmbox input')`, "confirm");
await p.clickFinder(`${H}.querySelector('.k-incident-review .k-btn--primary')`, "save");
await waitFor(p, `!!${H}?.querySelector('.k-incident')`);
patches = await patchCalls(p);
R.check("description-only edit: the server keeps the draft current", patches.at(-1).resp.draft_state === "current" && (await p.ev(hasDoc)));

// N/O stale
await showTab(p, "overview");
await helpButton(p, "Edit reported details");
await nextBtn(p);
await nextBtn(p);
await nextBtn(p);
await p.fill("#incident-reported", "5,999");
await nextBtn(p);
await p.clickFinder(`${H}.querySelector('.k-confirmbox input')`, "confirm");
await p.clickFinder(`${H}.querySelector('.k-incident-review .k-btn--primary')`, "save");
await waitFor(p, `!!${H}?.querySelector('.k-incident')`);
const staleResp = (await patchCalls(p)).at(-1).resp;
R.check("after saving an edit the Overview section is shown", (await activeTab(p)) === "overview");
t = await helpText(p);
await showTab(p, "complaint");
t += await helpText(p);
R.check("N amount edit: the server marks the draft stale; updated facts shown (₹5,500)", staleResp.draft_state === "stale" && t.includes("₹5,500 difference reported") && t.includes("You reported paying ₹5,999"));
R.check("N stale_draft_notice shown; the old text is not shown", t.includes(staleResp.stale_draft_notice) && !(await p.ev(hasDoc)) && t.includes("Your draft is out of date"));
R.check("O stale draft: no review button and no copy", !(await p.has("I have reviewed this draft", "button", C)) && !(await p.has("Copy complaint", "button", C)));
const staleReview = await api(p, "PATCH", `/api/v1/incidents/${created.incident_id}`, { action: "mark_reviewed" });
R.check("O [API setup] the server also refuses to review a stale draft (409 invalid_transition)", staleReview.status === 409 && staleReview.code === "invalid_transition", JSON.stringify(staleReview));
await p.fullShot("10_stale_warning_en_390");

// P regenerate (template, no replace dialog for a stale draft)
await standardDraft(p);
await waitFor(p, hasDoc);
R.check("P regenerate: a stale draft is replaced without a dialog; new draft has ₹5,999", !(await dialogText(p)) && (await docText(p)).includes("₹5,999") && (await lastDraft(p)).resp.draft_state === "current");
R.check("P AI regeneration asks for consent again (box unticked)", !(await p.ev(`${aiOption}?.querySelector('.k-consent input[type=checkbox]')?.checked ?? false`)));

// Q exhaust the allowance
for (let i = 0; i < 2; i += 1) {
  await aiDraft(p);
  if (await dialogText(p)) await confirmDialog(p, "Replace draft");
  await waitFor(p, `${C}?.querySelector('.k-draftdoc [data-source]')?.dataset.source === 'mock' && !${C}.querySelector('.k-loadingnote')`);
  await sleep(300);
}
t = await resolveText(p);
const remaining = (await lastDraft(p)).resp.ai_drafts.remaining;
R.check("Q allowance used up: server says 0, AI not offered, explanation shown", remaining === 0 && t.includes("AI drafts for this incident are used up. You can still create a standard draft.") && !(await p.has("Prepare with AI", "button", C)) && !(await p.has("Prepare again with AI", "button", C)));
await openDraftOptions(p);
R.check("Q the standard draft stays available", await p.enabled("Create a new standard draft", "button", C));
const fourth = await api(p, "POST", `/api/v1/incidents/${created.incident_id}/draft`, { mode: "ai", language: "en", consent_external_ai: true });
R.check("Q [API setup] a fourth AI draft is refused before any provider call (409 draft_limit_reached)", fourth.status === 409 && fourth.code === "draft_limit_reached");
await p.fullShot("11_ai_exhausted_en_390");

// T/U external submission
await p.clickFinder(`${C}.querySelector('.k-external input[value=bank]').closest('label')`, "bank");
await p.ev(`(() => { const b = ${C}.querySelector('.k-external .k-btn'); b.click(); b.click(); })()`);
await waitFor(p, `${C}?.innerText.includes('You reported sending it')`);
patches = await patchCalls(p);
const reportResp = patches.at(-1).resp;
R.check("T one PATCH { action: report_external_submission, channel: bank }", patches.filter((x) => x.body?.includes("report_external_submission")).length === 1 && patches.at(-1).body === JSON.stringify({ action: "report_external_submission", channel: "bank" }));
t = await resolveText(p);
R.check("U customer-reported and unverified: verified false, server note, 'Not verified by Kavach'", reportResp.external_submission.verified === false && t.includes(reportResp.external_submission.note) && t.includes("Reported by you · Not verified by Kavach") && t.includes("My bank"));
R.check("U no claim that anyone received or accepted it", claimsOk(await helpText(p)));
await p.fullShot("13_external_submission_en_390");
await showTab(p, "overview");
await p.clickText("Show recorded events", "button", H);
t = await helpText(p);
R.check("timeline: events in server order with modes and channel; external stage done", t.includes("Draft prepared · standard template") && t.includes("Draft prepared · with AI") && t.includes("You reported sending it · My bank") && (await p.ev(`document.querySelector('[data-stage=external]').dataset.state`)) === "done");
await p.ev("document.querySelector('.k-incident__side').scrollIntoView()");
await p.fullShot("14_timeline_en_390");

// V/W close
await p.clickText("Close incident", "button", H);
dlg = await dialogText(p);
R.check("V close asks first; says no refund or resolution is implied", dlg.includes("Close this incident?") && dlg.includes("does not mean any money was refunded or that a complaint was resolved"));
await confirmDialog(p, "Keep incident open");
R.check("V 'Keep incident open' sends nothing", !(await patchCalls(p)).some((x) => x.body === JSON.stringify({ action: "close" })));
await p.clickText("Close incident", "button", H);
await confirmDialog(p, "Close incident");
await waitFor(p, `document.querySelector('#view-help [data-status]')?.dataset.status === 'closed_by_customer'`);
t = await helpText(p);
const wParts = { closedBy: t.includes("Closed by you"), note: t.includes("It can be read until it expires, but not changed."), edit: await p.has("Edit reported details", "button", H), draft: await p.has("Create a new standard draft", "button", H), report: await p.has("Record that I submitted it", "button", H), close: await p.has("Close incident", "button", H) };
R.check("W closed: status 'Closed by you', read-only notes, no edit, draft, review, report or close actions", wParts.closedBy && wParts.note && !wParts.edit && !wParts.draft && !wParts.report && !wParts.close, JSON.stringify(wParts));
await showTab(p, "complaint");
R.check("W closed record stays readable: current draft still shown and copyable, read-only note", (await p.ev(hasDoc)) && (await p.has("Copy complaint", "button", C)) && !(await p.has("Prepare another draft", "button", C)) && (await resolveText(p)).includes("Closed records are read-only"));
const editClosed = await api(p, "PATCH", `/api/v1/incidents/${created.incident_id}`, { action: "close" });
R.check("W [API setup] the server rejects changes to a closed incident (409 incident_closed)", editClosed.status === 409 && editClosed.code === "incident_closed");
await p.fullShot("15_closed_en_390");

// X new session protects the incident
await goHomeFromHelp(p);
R.check("X home navigation keeps the session and offers Resume", (await p.ev("!!document.querySelector('.k-resume')")) && (await p.ev("window.__sessionWrites")) <= 1);
const before = await sessionId(p);
const writesBefore = await p.ev("window.__sessionWrites");
await openMenuNewSession(p);
dlg = await dialogText(p);
R.check("X new session with an incident in memory asks first, naming the incident", dlg.includes("Start a new session?") && dlg.includes(`You will lose access to the current incident (${created.demo_reference}) from this session.`) && dlg.includes("does not delete records already saved on the server"));
R.check("X focus starts on 'Keep current session'", (await p.ev("document.activeElement?.textContent?.trim()")) === "Keep current session");
await p.fullShot("16_new_session_confirmation_en_390");
await p.key("Escape", "Escape", 27);
await sleep(300);
R.check("X Escape cancels: same session, Resume kept, focus back on the menu button", !(await dialogText(p)) && (await sessionId(p)) === before && (await p.ev("!!document.querySelector('.k-resume')")) && (await p.ev("document.activeElement?.classList.contains('k-iconbtn')")));
await openMenuNewSession(p);
await confirmDialog(p, "Start new session");
await sleep(300);
R.check("X confirming rotates the session id exactly once and removes Resume", (await sessionId(p)) !== before && (await p.ev("window.__sessionWrites")) - writesBefore === 1 && !(await p.ev("!!document.querySelector('.k-resume')")));
R.check("X focus moves to the home heading", (await p.ev("document.activeElement?.id")) === "home-heading");
// The [API setup] probes above are refused on purpose (409); the browser logs those as failed loads.
const unexpected = p.logs.filter((line) => !/status of 409 \(Conflict\)/.test(line));
R.check("no console errors (main journey) apart from the deliberate 409 API probes", unexpected.length === 0, JSON.stringify(unexpected));
await p.close();

// ---------------------------------------------------------------- failures (test doubles)
// R provider failure [double]: an AI draft request is answered with the documented 503 ai_provider_unavailable.
p = await newPage({
  width: 390,
  height: 844,
  mobile: true,
  init: `
  const f0 = window.fetch; window.__aiCalls = 0;
  window.fetch = (u, o = {}) => {
    if ((o.method || 'GET') === 'POST' && /\\/draft$/.test(String(u)) && String(o.body).includes('"ai"')) {
      window.__aiCalls++;
      return Promise.resolve(new Response(JSON.stringify({ error: { code: 'ai_provider_unavailable', message: 'The AI service is unavailable.', details: null, request_id: 'test-double' } }), { status: 503, headers: { 'Content-Type': 'application/json' } }));
    }
    return f0(u, o);
  };`,
});
await createPaidIncident(p);
await standardDraft(p);
await waitFor(p, hasDoc);
await aiDraft(p);
await confirmDialog(p, "Replace draft");
await waitFor(p, `${C}?.innerText.includes('The AI service could not prepare a draft')`);
await sleep(600);
drafts = await draftCalls(p);
t = await resolveText(p);
R.check("R [double 503] one AI request, then no automatic template or retry", (await p.ev("window.__aiCalls")) === 1 && drafts.length === 1 && drafts[0].body.includes('"template"'));
R.check("R no fabricated AI draft: the earlier standard draft is still the one shown", (await sourceChip(p)) === "template" && t.includes("No AI draft was saved, and any earlier draft is unchanged"));
R.check("R the incident was re-read and a standard draft is offered as a choice", t.includes("Checked: this is the latest saved version") && (await p.has("Create a standard draft instead", "button", C)));
await p.fullShot("12_ai_failure_en_390");
await p.close();

// S AI timeout [double]: the AI draft request never answers; the client stops at 75 s and reads the incident back.
p = await newPage({
  width: 390,
  height: 844,
  mobile: true,
  init: `
  const f0 = window.fetch; window.__hung = 0;
  window.fetch = (u, o = {}) => {
    if ((o.method || 'GET') === 'POST' && /\\/draft$/.test(String(u)) && String(o.body).includes('"ai"')) {
      window.__hung++;
      return new Promise((_, rej) => o.signal?.addEventListener('abort', () => rej(new DOMException('Aborted', 'AbortError'))));
    }
    return f0(u, o);
  };`,
});
await createPaidIncident(p);
await aiDraft(p);
await sleep(1200);
t = await resolveText(p);
R.check("S loading: 'Preparing your complaint draft…' and the longer-wait note, buttons disabled", t.includes("Preparing your complaint draft…") && t.includes("AI-assisted drafting may take a little longer") && !(await p.enabled("Create a standard draft", "button", C)));
R.check("S language switch is locked while the draft is pending", await p.ev("document.querySelector('.k-seg--dark .k-seg__button[lang=hi]').disabled"));
await p.fullShot("05_ai_loading_en_390");
const t0 = Date.now();
await waitFor(p, `${C}?.innerText.includes('Kavach stopped waiting for the draft')`, 90000);
await sleep(1500);
const gets = (await (async () => (await p.net()).filter((e) => e.method === "GET" && /\/incidents\/[^/]+$/.test(new URL(e.url).pathname)))()).length;
t = await resolveText(p);
R.check("S [double hang] after about 75 s: outcome unknown said honestly, request not repeated", Date.now() - t0 > 60000 && (await p.ev("window.__hung")) === 1 && t.includes("Stopping does not cancel the work on the server"), `${Math.round((Date.now() - t0) / 1000)}s`);
R.check("S recovery: the incident is read back (GET) before another change is offered", gets >= 1 && t.includes("Checked: this is the latest saved version"));
R.check("S no AI timeout turns into a template", (await draftCalls(p)).length === 0 || (await draftCalls(p)).every((d) => !d.body.includes('"template"')));
await p.close();

// Clipboard denied [double]
p = await newPage({ width: 390, height: 844, mobile: true, init: `Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: () => Promise.reject(new DOMException('denied', 'NotAllowedError')) } });` });
await createPaidIncident(p);
await standardDraft(p);
await waitFor(p, hasDoc);
const copyText = (await lastDraft(p)).resp.draft.copy_text;
await p.clickText("Copy complaint", "button", C);
await sleep(400);
t = await resolveText(p);
R.check("[double clipboard denied] no false success; manual copy offered with the exact text selected", !t.includes("Copied.") && t.includes("Your browser did not allow copying") && (await p.ev(`document.activeElement?.tagName === 'TEXTAREA' && document.activeElement.value === ${JSON.stringify(copyText)} && document.activeElement.selectionEnd - document.activeElement.selectionStart === document.activeElement.value.length`)));
await p.close();

// Uncertain update [double]: mark_reviewed reaches the server but the page never gets the answer.
p = await newPage({
  width: 390,
  height: 844,
  mobile: true,
  init: `
  const f0 = window.fetch;
  window.fetch = (u, o = {}) => {
    if ((o.method || 'GET') === 'PATCH' && String(o.body).includes('mark_reviewed')) {
      const sig = o.signal; const copy = { ...o }; delete copy.signal;
      f0(u, copy).catch(() => {});
      return new Promise((_, rej) => sig?.addEventListener('abort', () => rej(new DOMException('Aborted', 'AbortError'))));
    }
    return f0(u, o);
  };`,
});
await createPaidIncident(p);
await standardDraft(p);
await waitFor(p, hasDoc);
await p.clickText("I have reviewed this draft", "button", C);
await waitFor(p, `${C}?.innerText.includes('could not confirm whether your change was saved')`, 25000);
await sleep(1500);
t = await resolveText(p);
R.check("[double lost answer] uncertain review: explained, not resent, then the server's state is shown (reviewed)", t.includes("Nothing was sent again") && t.includes("You marked this draft as reviewed") && (await patchCalls(p)).length === 1);
await p.close();

// Navigation while a draft is pending [double delay]: leaving asks first; the result is read on Resume.
p = await newPage({
  width: 390,
  height: 844,
  mobile: true,
  init: `
  const f0 = window.fetch;
  window.fetch = (u, o = {}) => {
    if ((o.method || 'GET') === 'POST' && /\\/draft$/.test(String(u))) {
      const copy = { ...o }; delete copy.signal;
      return new Promise((res) => setTimeout(() => res(f0(u, copy)), 4000));
    }
    return f0(u, o);
  };`,
});
await createPaidIncident(p);
await standardDraft(p);
await sleep(300);
await goHomeFromHelp(p);
dlg = await dialogText(p);
R.check("leaving while a draft is pending asks first and says leaving does not cancel it", dlg.includes("A request is still being processed") && dlg.includes("does not cancel it on the server"));
await confirmDialog(p, "Leave and clear");
await sleep(4500);
R.check("the late answer does not change the home screen", (await p.h1()) === "Check before you pay." && p.logs.length === 0, JSON.stringify(p.logs));
await p.clickFinder("document.querySelector('.k-resume .k-btn')", "resume");
await waitFor(p, hasDoc);
R.check("Resume reads the server's state: the draft that finished is shown", await p.ev(hasDoc));
await p.close();

// ---------------------------------------------------------------- Hindi (Y) and keyboard
p = await newPage({ width: 390, height: 844, mobile: true, init: CLIPBOARD_CAPTURE });
await createPaidIncident(p, "hi");
R.check("Y Hindi incident page", (await helpH1(p)) === "आपकी घटना");
R.check("Y draft language defaults to the record language (हिन्दी)", await p.ev(`${C}.querySelector('input[value=hi]').checked`));
await standardDraft(p);
await waitFor(p, hasDoc);
let d = await lastDraft(p);
R.check("Y Hindi template request and preview: language hi, lang=hi around the draft", d.body === JSON.stringify({ mode: "template", language: "hi" }) && (await p.ev(`${C}.querySelector('.k-draftdoc__paper').lang`)) === "hi" && (await docText(p)).includes("कवच का मानक टेम्पलेट"));
R.check("Y Hindi draft text is the server's (subject shown as returned)", (await docText(p)).includes(d.resp.draft.subject));
await p.fullShot("17_hindi_preview_390");
await english(p);
t = await helpText(p);
R.check("Y switching the screen to English sends no request and keeps the saved draft in Hindi", (await draftCalls(p)).length === 1 && (await patchCalls(p)).length === 0 && (await p.ev(`${C}.querySelector('.k-draftdoc__paper').lang`)) === "hi");
R.check("Y record-language indicator explains saved content keeps its language", t.includes("Record language: हिन्दी") && t.includes("Saved guidance and drafts stay in the language they were prepared in"));
await p.fullShot("18_mixed_language_dashboard_390");
await aiDraft(p);
await confirmDialog(p, "Replace draft");
await waitFor(p, `${C}?.querySelector('.k-draftdoc [data-source]')?.dataset.source === 'mock'`);
d = await lastDraft(p);
R.check("Y Hindi AI draft: language hi with consent, mock label", d.body === JSON.stringify({ mode: "ai", language: "hi", consent_external_ai: true }) && d.resp.draft.language === "hi");
R.check("no console errors (Hindi)", p.logs.length === 0, JSON.stringify(p.logs));
await p.close();

p = await newPage({ width: 1280, height: 900, init: CLIPBOARD_CAPTURE });
await createPaidIncident(p);
const active = () => p.ev("(() => { const a = document.activeElement; return { id: a?.id, tag: a?.tagName, text: a?.textContent?.trim().slice(0, 60), type: a?.type, value: a?.value }; })()");
async function tabTo(pred, max = 80) {
  for (let i = 0; i < max; i += 1) {
    await p.key("Tab", "Tab", 9);
    const a = await active();
    if (pred(a)) return a;
  }
  return null;
}
await tabTo((a) => a.text === "Overview");
R.check("keyboard: the selected tab is in the tab order", (await active()).id === "incident-tab-overview");
await p.key("ArrowRight", "ArrowRight", 39);
await p.key("ArrowRight", "ArrowRight", 39);
R.check("keyboard: arrow keys move between sections (Complaint selected and focused)", (await activeTab(p)) === "complaint" && (await active()).id === "incident-tab-complaint");
await tabTo((a) => a.tag === "BUTTON" && a.text === "Create a standard draft");
await p.key("Enter", "Enter", 13);
await waitFor(p, hasDoc);
await sleep(300);
R.check("keyboard: standard draft created with Enter; focus moves to the draft", (await p.ev(hasDoc)) && (await p.ev("document.activeElement?.classList.contains('k-draftdoc__title')")));
await tabTo((a) => a.tag === "BUTTON" && a.text === "Copy complaint");
await p.key("Enter", "Enter", 13);
await sleep(300);
R.check("keyboard: Copy complaint with Enter", (await p.ev("window.__clip.length")) === 1);
await tabTo((a) => a.tag === "BUTTON" && a.text === "I have reviewed this draft");
await p.key("Enter", "Enter", 13);
await waitFor(p, `${C}?.innerText.includes('You marked this draft as reviewed')`);
R.check("keyboard: review with Enter", (await patchCalls(p)).length === 1);
await tabTo((a) => a.type === "radio" && a.value === "bank");
await p.key(" ", "Space", 32);
await tabTo((a) => a.tag === "BUTTON" && a.text === "Record that I submitted it");
await p.key("Enter", "Enter", 13);
await waitFor(p, `${C}?.innerText.includes('You reported sending it')`);
R.check("keyboard: external submission recorded", (await patchCalls(p)).length === 2);
await tabTo((a) => a.id === "incident-tab-complaint");
await p.key("Home", "Home", 36);
await tabTo((a) => a.tag === "BUTTON" && a.text === "Close incident");
await p.key("Enter", "Enter", 13);
await sleep(300);
R.check("keyboard: close dialog opens with focus on 'Keep incident open'", (await active()).text === "Keep incident open");
await p.key("Tab", "Tab", 9);
await p.key("Enter", "Enter", 13);
await waitFor(p, `document.querySelector('#view-help [data-status]')?.dataset.status === 'closed_by_customer'`);
R.check("keyboard: incident closed", (await statusChip(p)) === "closed_by_customer");
await p.fullShot("19_closed_desktop_1280");
await p.close();

// desktop dashboard layout
p = await newPage({ width: 1280, height: 900 });
await createPaidIncident(p);
await standardDraft(p);
await waitFor(p, hasDoc);
R.check("desktop: complaint and steps in the main column, progress and details beside it", await p.ev("(() => { const m = document.querySelector('.k-incident__main').getBoundingClientRect(); const s = document.querySelector('.k-incident__side').getBoundingClientRect(); return s.left > m.right - 1 && Math.abs(s.top - m.top) < 4; })()"));
await p.fullShot("02_dashboard_desktop_1280");
await p.close();

// ---------------------------------------------------------------- Z other session and expiry
p = await newPage({ width: 390, height: 844, mobile: true });
await createPaidIncident(p);
await p.ev("sessionStorage.setItem('kavach-demo-session', '22222222-2222-4222-8222-222222222222')");
await helpButton(p, "Refresh");
await sleep(800);
t = await helpText(p);
R.check("Z another session's incident: 'no longer available' and Start again (404 hidden as expiry)", t.includes("no longer available") && (await p.has("Start again", "button", H)));
await p.close();
if (controlsBackend) {
  p = await newPage({ width: 390, height: 844, mobile: true });
  await createPaidIncident(p);
  await goHomeFromHelp(p);
  await stopBackend();
  R.check("Z backend restarted (memory cleared, as at expiry)", await startBackend());
  await p.clickFinder("document.querySelector('.k-resume .k-btn')", "resume");
  await sleep(1500);
  R.check("Z expired incident on Resume: 'no longer available' and Start again", (await helpText(p)).includes("no longer available") && (await p.has("Start again", "button", H)));
  await p.close();
} else R.info("Z expiry by backend restart skipped (set KAVACH_START_BACKEND=1)");

const failed = R.save();
await closeChrome();
await stopBackend();
process.exit(failed ? 1 : 0);

function claimsOk(text) {
  return text
    .split(/(?<=[.!?])\s+|\n/)
    .filter((sentence) => BANNED.test(sentence) && !/\b(no|not|never|cannot|nothing|does not)\b/i.test(sentence))
    .every(() => false);
}
