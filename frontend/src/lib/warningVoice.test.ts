import { it } from "node:test";
import assert from "node:assert/strict";
import { warningVoice } from "./warningVoice.ts";

const en = {lang: "en-IN", localService: true};
const hi = {lang: "hi_IN", localService: true};
it("prefers an installed Hindi voice over English and remote Hindi", () => {
  assert.equal(warningVoice([en, {lang:"hi-IN",localService:false}, hi], "hi"), hi);
});
it("never substitutes English for Hindi", () => {
  assert.equal(warningVoice([en], "hi"), undefined);
  assert.equal(warningVoice([], "hi"), undefined);
});
it("switches back to English", () => assert.equal(warningVoice([hi,en], "en"), en));
