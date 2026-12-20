import test from "node:test";
import assert from "node:assert/strict";
import { helpChoice } from "./helpChoice.ts";
const labels = ["I paid", "I did not pay", "Unsure"];
test("spoken numbers and exact labels", () => {
  for (const phrase of ["option two", "२", "विकल्प दो", "2.", "I did not pay"]) {
    assert.equal(helpChoice(phrase, labels), 1);
  }
  assert.equal(helpChoice("हाँ।", ["हाँ", "नहीं"]), 0);
});
test("no selection from ambiguous speech or action commands", () => {
  for (const phrase of ["", "0", "4", "one or two", "don't choose two", "send", "close", "I paid 2000"]) {
    assert.equal(helpChoice(phrase, labels), null);
  }
  assert.equal(helpChoice("yes", ["Yes", "Yes"]), null);
});
