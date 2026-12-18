// Responsive containment: 10 viewport sizes x English and Hindi x 100% and 200% text, across the help journey and
// RESOLVE (dashboard, complaint draft, AI consent, close dialog, closed record). Automated measurement only:
// sideways scroll, children escaping their box, text beyond the viewport, clipped text, wrapped amounts and
// touch targets under 44 px. Screenshots are taken at a subset of sizes for visual inspection.
import { closeChrome, controlsBackend, launchChrome, newPage, reporter, sleep, startBackend, stopBackend } from "./lib.mjs";
import { C, H, expectState, nextBtn, onOverview, onPlan, openDraftOptions, showTab, waitFor } from "./helpers.mjs";

const R = reporter("responsive");
const SIZES = [[320, 568], [360, 800], [390, 844], [412, 915], [480, 900], [600, 1024], [768, 1024], [1024, 768], [1280, 800], [1440, 900]];
const SHOT = { en: [320, 390, 768, 1280, 1440], hi: [320, 390, 1280] };
const only = process.env.KAVACH_RESPONSIVE_ONLY; // for example "en-390-100"
const CONTAIN = `(() => {
  const root = document.querySelector('dialog[open]') ?? document.querySelector('#view-help:not([hidden])') ?? document.querySelector('#view-home') ?? document.body;
  const vw = document.documentElement.clientWidth; const bad = [];
  if (document.scrollingElement.scrollWidth > vw + 1) bad.push('page scrolls sideways ' + document.scrollingElement.scrollWidth + '>' + vw);
  const boxes = '.k-panel,.k-card,.k-pick,.k-btn,.k-actioncard,.k-resource,.k-factrow,.k-confirmbox,.k-chip,.k-notice,.k-identity,.k-stage,.k-plan,.k-progress,.k-alert,.k-draftoption,.k-draftdoc,.k-draftdoc__paper,.k-consent,.k-jumpnav,.k-external,.k-draftreview,.k-dialog,.k-nextstep';
  const name = (el) => el.tagName.toLowerCase() + '.' + [...el.classList].join('.');
  for (const box of root.querySelectorAll(boxes)) {
    if (!box.offsetParent && box.tagName !== 'DIALOG') continue; const b = box.getBoundingClientRect();
    for (const c of box.children) { if (!c.offsetParent || c.classList.contains('k-sr-only') || getComputedStyle(c).position === 'absolute') continue; const r = c.getBoundingClientRect(); if (r.width === 0) continue;
      if (r.right > b.right + 1.5 || r.left < b.left - 1.5) bad.push('child out of ' + name(box) + ': ' + name(c) + ' ' + Math.round(r.right - b.right)); }
  }
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
  while ((n = walker.nextNode())) { const el = n.parentElement; if (!n.textContent.trim() || !el.offsetParent || el.closest('.k-sr-only')) continue; const rg = document.createRange(); rg.selectNodeContents(n);
    for (const r of rg.getClientRects()) if (r.width && (r.right > vw + 1 || r.left < -1)) { bad.push('text beyond viewport: ' + n.textContent.trim().slice(0, 30)); break; } }
  for (const el of root.querySelectorAll('.k-btn, .k-chip, .k-pick, .k-stage__text, .k-identity__code, .k-amount, h1, h2, h3, h4, p, dd')) {
    if (!el.offsetParent || el.closest('.k-sr-only')) continue; const cs = getComputedStyle(el);
    if (['hidden', 'clip'].includes(cs.overflowY) && el.scrollHeight > el.clientHeight + 2) bad.push('clipped text: ' + name(el) + ' ' + el.textContent.trim().slice(0, 30));
    if (['hidden', 'clip'].includes(cs.overflowX) && el.scrollWidth > el.clientWidth + 2) bad.push('clipped text (x): ' + name(el) + ' ' + el.textContent.trim().slice(0, 30));
  }
  for (const a of root.querySelectorAll('.k-amount')) { if (!a.offsetParent) continue; const lh = parseFloat(getComputedStyle(a).lineHeight) || parseFloat(getComputedStyle(a).fontSize) * 1.2; if (a.getBoundingClientRect().height / lh > 1.9) bad.push('amount wraps: ' + a.textContent.trim()); }
  for (const t of root.querySelectorAll('.k-btn, label.k-pick, .k-resource a.k-btn, .k-jumpnav__link, .k-disclosure__button, input[type=text], input[type=date], input:not([type]), textarea, select')) { if (!t.offsetParent) continue; const r = t.getBoundingClientRect(); if (r.height < 43.5) bad.push('target under 44px: ' + name(t) + ' ' + Math.round(r.height)); }
  const buttons = [...root.querySelectorAll('.k-btn')].filter((b) => b.offsetParent).map((b) => b.getBoundingClientRect());
  for (let i = 0; i < buttons.length; i += 1) for (let j = i + 1; j < buttons.length; j += 1) { const a = buttons[i], b = buttons[j]; if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) bad.push('buttons overlap'); }
  const dlg = document.querySelector('dialog[open]');
  if (dlg) { const r = dlg.getBoundingClientRect(); if (r.left < 0 || r.top < 0 || r.right > vw + 1 || r.bottom > innerHeight + 1) bad.push('dialog outside the viewport'); if (r.left < 7 || vw - r.right < 7) bad.push('dialog has no side margin'); }
  return [...new Set(bad)].slice(0, 8);
})()`;

if (controlsBackend) R.check("backend started", await startBackend());
await launchChrome();
for (const lang of ["en", "hi"]) {
  for (const scale of [100, 200]) {
    for (const [w, h] of SIZES) {
      const tag = `${lang}-${w}${scale === 200 ? "-200" : ""}`;
      if (only && only !== `${lang}-${w}-${scale}`) continue;
      const p = await newPage({ width: w, height: h, mobile: w < 768, textScale: scale });
      const check = async (screen) => {
        await sleep(250);
        const bad = await p.ev(CONTAIN);
        R.check(`${screen} ${tag}`, bad.length === 0, bad.join(" ; "));
        if (scale === 100 && SHOT[lang].includes(w)) await p.fullShot(`r_${screen}_${lang}-${w}`);
      };
      const pv = (v) => p.clickFinder(`${H}.querySelector('input[value=${v}]').closest('label')`, v).then(() => sleep(120));
      const toggle = async (label) => {
        const found = await p.ev(`(() => { const b = [...${H}.querySelectorAll('.k-disclosure__button')].find(x => x.getAttribute('aria-expanded') === 'false' && x.textContent.trim() === ${JSON.stringify(label)}); if (!b) return false; b.click(); return true; })()`);
        if (found) await sleep(200);
      };
      try {
        await p.goto();
        if (lang === "hi") {
          await p.clickFinder("document.querySelector('.k-seg--dark .k-seg__button[lang=hi]')", "hi");
          await sleep(250);
        }
        await check("home");
        await p.clickFinder("document.querySelector('.k-help .k-btn')", "help");
        await sleep(400);
        await pv("made_by_customer");
        await check("status");
        await nextBtn(p);
        await pv("incorrect_amount");
        await pv("wrong_amount");
        await check("category");
        await nextBtn(p);
        await pv("yes");
        await pv("otp");
        await pv("upi_pin");
        await check("sensitive");
        await nextBtn(p);
        await p.fill("#incident-reported", "12,34,567.89");
        await p.fill("#incident-intended", "499");
        await pv("upi");
        await check("details");
        await nextBtn(p);
        await waitFor(p, onPlan);
        await check("plan");
        await p.clickFinder("document.querySelector('#plan-create')", "review");
        await sleep(300);
        await check("review");
        await p.clickFinder(`${H}.querySelector('.k-confirmbox input')`, "confirm");
        await p.clickFinder(`${H}.querySelector('.k-incident-review .k-btn--primary')`, "create");
        await waitFor(p, onOverview);
        for (const label of lang === "hi" ? ["दर्ज घटनाक्रम देखें", "आपने क्या बताया, देखें"] : ["Show recorded events", "Show what you reported"]) await toggle(label);
        await check("dashboard");
        await showTab(p, "protection");
        await check("protection");
        await showTab(p, "complaint");
        await check("complaintoptions");
        await p.clickFinder(`[...${C}.querySelectorAll('.k-draftoption')][0].querySelector('.k-btn')`, "standard draft");
        await waitFor(p, `!!${C}?.querySelector('.k-draftdoc')`);
        await toggle(lang === "hi" ? "कॉपी होने वाला पूरा पाठ दिखाएँ" : "Show the exact text to copy");
        await check("draft");
        await openDraftOptions(p);
        await p.clickFinder(`[...${C}.querySelectorAll('.k-draftoption')][1].querySelector('.k-btn')`, "open AI");
        await expectState(p, `!![...${C}.querySelectorAll('.k-draftoption')][1]?.querySelector('.k-consent input[type=checkbox]')`, "the AI consent box");
        await check("consent");
        await p.clickFinder(`[...${C}.querySelectorAll('.k-draftoption')][1].querySelector('.k-consent input[type=checkbox]')`, "consent");
        await p.clickFinder(`[...${C}.querySelectorAll('.k-draftoption')][1].querySelector('.k-consent .k-btn--primary')`, "prepare with AI");
        await sleep(300);
        await check("replacedialog");
        await p.clickFinder("[...document.querySelector('dialog[open]').querySelectorAll('.k-btn--secondary')][0]", "keep draft");
        await sleep(200);
        await showTab(p, "overview");
        await p.clickFinder(`[...${H}.querySelectorAll('.k-manage .k-btn--danger')][0]`, "close");
        await sleep(300);
        await check("closedialog");
        await p.clickFinder("[...document.querySelector('dialog[open]').querySelectorAll('.k-btn--danger')][0]", "confirm close");
        await waitFor(p, `document.querySelector('#view-help [data-status]')?.dataset.status === 'closed_by_customer'`);
        await check("closed");
        R.check(`console ${tag}`, p.logs.length === 0, JSON.stringify(p.logs));
      } catch (error) {
        R.check(`flow ${tag}`, false, String(error));
      }
      await p.close();
    }
  }
}

// Reduced motion: transitions are effectively off and in-page jumps do not animate.
const p = await newPage({ width: 390, height: 844, mobile: true });
await p.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
await p.goto();
const motion = await p.ev("(() => { const el = document.querySelector('.k-btn'); const d = getComputedStyle(el).transitionDuration.split(',').map(parseFloat); return { reduce: matchMedia('(prefers-reduced-motion: reduce)').matches, max: Math.max(...d) }; })()");
R.check("reduced motion: preference honoured, transitions at most 0.01 ms", motion.reduce && motion.max <= 0.00002, JSON.stringify(motion));
await p.close();

const failed = R.save();
await closeChrome();
await stopBackend();
process.exit(failed ? 1 : 0);
