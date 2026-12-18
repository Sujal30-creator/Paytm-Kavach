import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, it } from "node:test";
import {
  checkImageFile,
  checkMessage,
  countCharacters,
  counterState,
  formatFileSize,
  MAX_IMAGE_BYTES,
  MAX_TEXT_CHARS,
  sameSampleText,
  sampleMatchKey,
} from "./requestInput.ts";
import { findSample, SAMPLE_MESSAGES } from "./samples.ts";
describe("message validation", () => {
  it("rejects empty and whitespace-only input as empty", () => {
    assert.deepEqual(checkMessage(""), { ok: false, reason: "empty", characters: 0 });
    assert.equal(checkMessage("   \n\t ").ok, false);
  });
  it("accepts a normal message and counts its characters", () => {
    const check = checkMessage("Pay INR 499");
    assert.deepEqual(check, { ok: true, characters: 11 });
  });
  it("accepts exactly the limit and refuses one character more (never truncates)", () => {
    assert.equal(checkMessage("a".repeat(MAX_TEXT_CHARS)).ok, true);
    const over = checkMessage("a".repeat(MAX_TEXT_CHARS + 1));
    assert.deepEqual(over, { ok: false, reason: "too_long", characters: MAX_TEXT_CHARS + 1 });
  });
  it("counts Unicode code points as the backend does, so emoji and Devanagari are not double counted", () => {
    assert.equal(countCharacters("😀"), 1);
    assert.equal("😀".length, 2);
    assert.equal(countCharacters("बिजली"), 5);
    assert.equal(checkMessage("😀".repeat(MAX_TEXT_CHARS)).ok, true);
  });
  it("does not count the surrounding whitespace the backend trims away", () => {
    assert.equal(checkMessage(`  ${"a".repeat(MAX_TEXT_CHARS)}  `).ok, true);
  });
  it("counter state: normal, near the limit, over the limit", () => {
    assert.equal(counterState(10), "normal");
    assert.equal(counterState(3599), "normal");
    assert.equal(counterState(3600), "near");
    assert.equal(counterState(4000), "near");
    assert.equal(counterState(4001), "over");
  });
});
describe("screenshot validation", () => {
  it("requires a file", () => assert.deepEqual(checkImageFile(null), { ok: false, reason: "missing" }));
  it("accepts PNG, JPEG and WebP up to 5 MiB, including exactly 5 MiB", () => {
    for (const type of ["image/png", "image/jpeg", "image/webp"]) {
      assert.equal(checkImageFile({ type, size: 1000 }).ok, true);
    }
    assert.equal(checkImageFile({ type: "image/png", size: MAX_IMAGE_BYTES }).ok, true);
  });
  it("refuses one byte over 5 MiB", () => {
    assert.deepEqual(checkImageFile({ type: "image/png", size: MAX_IMAGE_BYTES + 1 }), { ok: false, reason: "size" });
  });
  it("refuses other types (GIF, PDF, SVG, unknown) and empty files", () => {
    for (const type of ["image/gif", "application/pdf", "image/svg+xml", ""]) {
      assert.deepEqual(checkImageFile({ type, size: 100 }), { ok: false, reason: "type" });
    }
    assert.deepEqual(checkImageFile({ type: "image/png", size: 0 }), { ok: false, reason: "empty_file" });
  });
  it("formats sizes in binary units", () => {
    assert.equal(formatFileSize(512), "512 B");
    assert.equal(formatFileSize(2048), "2 KiB");
    assert.equal(formatFileSize(1.5 * 1024 * 1024), "1.5 MiB");
    assert.equal(formatFileSize(5 * 1024 * 1024), "5.0 MiB");
  });
});
describe("sample recognition (mock mode matches exact catalogue text only)", () => {
  it("ignores case and spacing, as the backend does", () => {
    assert.equal(sameSampleText("Transfer either INR 500 or INR 1000.", "  transfer EITHER inr 500   or inr 1000. "), true);
    assert.equal(sampleMatchKey("a\u0301"), sampleMatchKey("\u00e1"));
  });
  it("does not recognise a changed word, digit or punctuation mark", () => {
    const original = "Transfer either INR 500 or INR 1000.";
    assert.equal(sameSampleText(original, "Transfer either INR 500 or INR 1001."), false);
    assert.equal(sameSampleText(original, "Transfer either INR 500 or INR 1000"), false);
    assert.equal(sameSampleText(original, "Send either INR 500 or INR 1000."), false);
  });
  it("lists unique samples with both languages and a lookup by id", () => {
    const ids = SAMPLE_MESSAGES.map((sample) => sample.id);
    assert.equal(new Set(ids).size, ids.length);
    for (const sample of SAMPLE_MESSAGES) {
      assert.ok(sample.label && sample.labelHi && sample.group && sample.groupHi && sample.text);
      assert.equal(findSample(sample.id)?.text, sample.text);
    }
    assert.equal(findSample("nope"), null);
    assert.equal(findSample(null), null);
  });
  it("covers the required sample kinds", () => {
    const ids = new Set(SAMPLE_MESSAGES.map((sample) => sample.id));
    for (const id of [
      "pay_electricity_499_pending",
      "pay_broadband_1950",
      "pay_gas_799_to_handle",
      "multiple_amounts_unambiguous",
      "multiple_amounts_ambiguous",
      "pay_confirmation_water",
      "hindi_financial",
      "hinglish_financial",
    ]) {
      assert.ok(ids.has(id), id);
    }
  });
  it("every sample text is exactly the text in docs/mock-fixture-catalogue.md (skipped when the docs are absent)", (t) => {
    const path = new URL("../../../docs/mock-fixture-catalogue.md", import.meta.url);
    if (!fs.existsSync(path)) return t.skip("catalogue not present in this copy");
    const catalogue = fs.readFileSync(path, "utf8").replace(/\r\n/g, "\n");
    for (const sample of SAMPLE_MESSAGES) {
      const heading = catalogue.indexOf(`### \`${sample.id}\``);
      assert.ok(heading >= 0, `${sample.id} is in the catalogue`);
      const section = catalogue.slice(heading, catalogue.indexOf("\n### ", heading + 5) === -1 ? undefined : catalogue.indexOf("\n### ", heading + 5));
      const match = /Message \(copy exactly\):\s*```text\n([\s\S]*?)\n```/.exec(section);
      assert.ok(match, `${sample.id} has a message`);
      assert.equal(sample.text, match[1], sample.id);
    }
  });
  it("suggested amounts are decimal strings, never numbers", () => {
    for (const sample of SAMPLE_MESSAGES) {
      if (sample.suggestedAmount !== undefined) assert.match(sample.suggestedAmount, /^\d+\.\d{2}$/);
    }
  });
});
