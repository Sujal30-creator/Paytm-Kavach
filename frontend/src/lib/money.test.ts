import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { formatIndianGrouping, formatMoneyDisplay, normalizeInrInput } from "./money.ts";

const accepted: Array<[string, string]> = [
  ["499", "499.00"],
  ["499.00", "499.00"],
  ["499.5", "499.50"],
  ["₹499", "499.00"],
  ["₹ 499.00", "499.00"],
  ["  499  ", "499.00"],
  ["1,500", "1500.00"],
  ["12,345.67", "12345.67"],
  ["1,00,000", "100000.00"],
  ["12,34,567.89", "1234567.89"],
  ["1,234,567", "1234567.00"],
  ["100,000", "100000.00"],
  ["0.01", "0.01"],
  ["0.5", "0.50"],
  ["10000000", "10000000.00"],
  ["1,00,00,000.00", "10000000.00"],
];

const rejected: Array<[string, string]> = [
  ["499,00", "grouping"],
  ["4,99", "grouping"],
  ["49,99", "grouping"],
  ["4,99,9", "grouping"],
  ["1,,000", "grouping"],
  ["1,2,3", "grouping"],
  [",500", "grouping"],
  ["1,50", "grouping"],
  ["1.234", "decimals"],
  ["499.", "decimals"],
  [".5", "decimals"],
  ["-499", "format"],
  ["+499", "format"],
  ["1e3", "format"],
  ["1E3", "format"],
  ["NaN", "format"],
  ["Infinity", "format"],
  ["abc", "format"],
  ["4 99", "format"],
  ["1.2.3", "format"],
  ["٤٩٩", "format"],
  ["0", "zero"],
  ["0.00", "zero"],
  ["0499", "leading_zero"],
  ["", "empty"],
  ["   ", "empty"],
  ["₹", "empty"],
  ["10000000.01", "too_large"],
  ["999999999999", "too_large"],
];

describe("normalizeInrInput accepts valid amounts", () => {
  for (const [input, expected] of accepted) {
    it(`${JSON.stringify(input)} -> ${expected}`, () => {
      const result = normalizeInrInput(input);
      assert.equal(result.ok, true);
      if (result.ok) assert.equal(result.normalized, expected);
    });
  }
});

describe("normalizeInrInput rejects malformed amounts and never reinterprets them", () => {
  for (const [input, reason] of rejected) {
    it(`${JSON.stringify(input)} -> ${reason}`, () => {
      const result = normalizeInrInput(input);
      assert.equal(result.ok, false);
      if (!result.ok) {
        assert.equal(result.reason, reason);
        assert.ok(result.error.length > 0);
      }
    });
  }
});

describe("the decimal-comma defect from the integration audit", () => {
  it("499,00 is rejected instead of becoming 49900.00", () => {
    const result = normalizeInrInput("499,00");
    assert.equal(result.ok, false);
  });
  it("no accepted input produces a value that differs from what was typed", () => {
    for (const [input, expected] of accepted) {
      const result = normalizeInrInput(input);
      assert.ok(result.ok);
      const typedDigits = input.replace(/[₹,\s]/g, "");
      const [whole, fraction = ""] = typedDigits.split(".");
      assert.equal(result.normalized, `${whole}.${fraction.padEnd(2, "0")}`, expected);
    }
  });
  it("always returns a decimal string, never a number", () => {
    const result = normalizeInrInput("1,500");
    assert.ok(result.ok);
    assert.equal(typeof result.normalized, "string");
    assert.match(result.normalized, /^\d+\.\d{2}$/);
  });
});

describe("display formatting", () => {
  it("uses Indian digit grouping", () => {
    assert.equal(formatIndianGrouping("4999.00"), "4,999");
    assert.equal(formatIndianGrouping("10800.00"), "10,800");
    assert.equal(formatIndianGrouping("1234567.89"), "12,34,567.89");
    assert.equal(formatMoneyDisplay("4500.00", "INR"), "₹4,500");
    assert.equal(formatMoneyDisplay("499.50", null), "₹499.50");
  });
});
