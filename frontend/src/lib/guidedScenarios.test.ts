import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import { describe, it } from "node:test";
import { findScenario, GUIDED_SCENARIOS, SCENARIO_COPY, scenarioCheckout } from "./guidedScenarios.ts";
import { findSample } from "./samples.ts";

const REPO = new URL("../../../", import.meta.url);
const read = (path: string) => fs.readFileSync(new URL(path, REPO));
const catalogue = read("docs/mock-fixture-catalogue.md").toString("utf8");
const merchants = JSON.parse(read("backend/app/core/synthetic_merchants.json").toString("utf8")).merchants as { merchant_id: string }[];

describe("guided scenarios", () => {
  it("lists the seven scenarios with unique ids, four featured", () => {
    const ids = GUIDED_SCENARIOS.map((s) => s.id);
    assert.equal(new Set(ids).size, ids.length);
    assert.deepEqual(ids.sort(), ["already_paid", "hindi_screenshot", "lookalike", "pressure", "suspicious_refund", "unusual_bill", "wrong_amount"]);
    assert.equal(GUIDED_SCENARIOS.filter((s) => s.featured).length, 4);
  });

  it("every text scenario uses a catalogue sample, unchanged, so the real mock pipeline recognises it", () => {
    for (const scenario of GUIDED_SCENARIOS) {
      if (scenario.start.kind !== "text") continue;
      const sample = findSample(scenario.start.sampleId);
      assert.ok(sample, scenario.id);
      assert.ok(catalogue.includes(`### \`${scenario.start.sampleId}\``), scenario.id);
      assert.ok(catalogue.includes(sample.text), `${scenario.id}: sample text is the catalogue text`);
    }
  });

  it("the screenshot scenario ships the exact synthetic catalogue image (same SHA-256)", () => {
    const scenario = findScenario("hindi_screenshot");
    assert.ok(scenario && scenario.start.kind === "image");
    const shipped = fs.readFileSync(new URL(`../../public${scenario.start.imagePath}`, import.meta.url));
    const fixture = read("backend/tests/ai/eval/images/hi_electricity_1200.png");
    const sha = (b: Buffer) => crypto.createHash("sha256").update(b).digest("hex");
    assert.equal(sha(shipped), sha(fixture));
    assert.ok(catalogue.includes(sha(fixture)) || catalogue.includes("image_hi_electricity_1200"));
  });

  it("checkout suggestions use decimal strings and existing synthetic merchants", () => {
    for (const scenario of GUIDED_SCENARIOS) {
      const checkout = scenarioCheckout(scenario);
      if (!checkout) continue;
      assert.match(checkout.amount, /^\d+\.\d{2}$/, scenario.id);
      if (checkout.merchantId) assert.ok(merchants.some((m) => m.merchant_id === checkout.merchantId), scenario.id);
      if (checkout.handle) assert.match(checkout.handle, /@kavachdemo$/);
    }
  });

  it("prepares the documented journeys", () => {
    assert.deepEqual(scenarioCheckout(findScenario("wrong_amount")), { amount: "4999.00", merchantId: "mch_sunrise_power" });
    assert.equal(findScenario("extra_zero"), null);
    assert.deepEqual(scenarioCheckout(findScenario("suspicious_refund")), { amount: "2000.00", action: "approve_collect_debit" });
    const refund = findScenario("suspicious_refund")!.start;
    assert.ok(refund.kind === "text" && refund.sampleId === "pay_refund_collect_2000");
    assert.deepEqual(scenarioCheckout(findScenario("lookalike")), { amount: "499.00", handle: "sunrlse.power@kavachdemo" });
    assert.deepEqual(scenarioCheckout(findScenario("hindi_screenshot")), { amount: "12000.00" });
    assert.equal(findScenario("unusual_bill")?.start.kind, "simulator");
    assert.equal(findScenario("already_paid")?.start.kind, "help");
    assert.equal(scenarioCheckout(findScenario("already_paid")), null);
    assert.equal(findScenario("nope"), null);
    assert.equal(findScenario(null), null);
  });

  it("contains no precomputed outcome: no result amounts, warnings or verdicts", () => {
    const text = JSON.stringify(GUIDED_SCENARIOS);
    for (const banned of ["4500", "4,500", "10800", "10,800", "outcome", "strong_warning", "HIGH", "fraud", "verified", "safe"]) {
      assert.ok(!text.includes(banned), banned);
    }
  });

  it("has complete English and Hindi copy", () => {
    for (const scenario of GUIDED_SCENARIOS) {
      for (const lang of ["en", "hi"] as const) {
        const c = scenario.copy[lang];
        assert.ok(c.title && c.body && c.action && c.tag, `${scenario.id} ${lang}`);
      }
      assert.match(scenario.copy.hi.title, /[\u0900-\u097F]/);
    }
    assert.deepEqual(Object.keys(SCENARIO_COPY.en).sort(), Object.keys(SCENARIO_COPY.hi).sort());
    for (const value of Object.values(SCENARIO_COPY.hi)) {
      const text = typeof value === "function" ? (value as (x: never) => string)("x" as never) : value;
      assert.match(text, /[\u0900-\u097F]/);
    }
  });
});

describe("guided scenario wording (6F.2)", () => {
  it("names the ₹499 vs ₹4,999 scenario as a wrong amount, not an extra zero", () => {
    const s = findScenario("wrong_amount")!;
    assert.equal(s.copy.en.title, "Wrong payment amount");
    assert.equal(s.copy.hi.title, "गलत भुगतान राशि");
    assert.ok(s.featured);
    const all = JSON.stringify(GUIDED_SCENARIOS) + JSON.stringify(SCENARIO_COPY);
    assert.ok(!/extra zero|अतिरिक्त शून्य/i.test(all));
    // The description states the two amounts exactly as given; it does not describe the change as a digit.
    assert.ok(s.copy.en.body.includes("₹499") && s.copy.en.body.includes("₹4,999"));
    assert.ok(s.copy.hi.body.includes("₹499") && s.copy.hi.body.includes("₹4,999"));
  });

  it("the toggle states the full count and offers a collapse label in both languages", () => {
    assert.equal(SCENARIO_COPY.en.viewAll(GUIDED_SCENARIOS.length), "View all 7 scenarios");
    assert.equal(SCENARIO_COPY.hi.viewAll(GUIDED_SCENARIOS.length), "सभी 7 स्थितियाँ देखें");
    assert.equal(SCENARIO_COPY.en.showFewer, "Show fewer scenarios");
    assert.match(SCENARIO_COPY.hi.showFewer, /[\u0900-\u097F]/);
  });
});
