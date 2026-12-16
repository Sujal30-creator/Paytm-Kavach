import type { Money } from "./types";

const MAX_PAISE = BigInt("1000000000"); // 10,000,000.00 INR in paise
const DECIMAL_INPUT_RE = /^\d+(?:\.\d{1,2})?$/;

export interface ParsedMoneyResult {
  ok: true;
  normalized: Money;
}

export interface ParsedMoneyError {
  ok: false;
  error: string;
}

/**
 * Validate and normalize a user-entered INR amount string without using floating point.
 * Accepts positive amounts with up to two decimal places, up to 10,000,000.00 INR.
 */
export function normalizeInrInput(raw: string): ParsedMoneyResult | ParsedMoneyError {
  const cleaned = raw.trim().replace(/,/g, "");
  if (!cleaned) {
    return { ok: false, error: "Enter an amount in INR." };
  }
  if (!DECIMAL_INPUT_RE.test(cleaned)) {
    return {
      ok: false,
      error: "Enter a positive amount with up to two decimal places (for example 499 or 499.00).",
    };
  }

  const [wholeRaw, fracRaw = ""] = cleaned.split(".");
  const whole = wholeRaw.replace(/^0+(?=\d)/, "");
  const frac = fracRaw.padEnd(2, "0");
  const paise = BigInt(whole + frac);

  if (paise <= BigInt(0)) {
    return { ok: false, error: "Amount must be greater than zero." };
  }
  if (paise > MAX_PAISE) {
    return { ok: false, error: "Amount cannot exceed ₹1,00,00,000.00." };
  }

  return { ok: true, normalized: `${whole}.${frac}` };
}

/**
 * Format an Indian decimal string with Indian digit grouping (3-2-2) without float conversion.
 */
export function formatIndianGrouping(amount: Money): string {
  const trimmed = amount.trim();
  const negative = trimmed.startsWith("-");
  const unsigned = negative ? trimmed.slice(1) : trimmed;
  const [intPartRaw, fracPart] = unsigned.split(".");
  const intPart = intPartRaw || "0";

  let grouped = intPart;
  if (intPart.length > 3) {
    const lastThree = intPart.slice(-3);
    const rest = intPart.slice(0, -3);
    const restGrouped = rest.replace(/\B(?=(\d{2})+(?!\d))/g, ",");
    grouped = `${restGrouped},${lastThree}`;
  }

  const prefix = negative ? "-" : "";
  if (!fracPart || fracPart === "00") {
    return `${prefix}${grouped}`;
  }
  return `${prefix}${grouped}.${fracPart}`;
}

export function formatMoneyDisplay(amount: Money, currency: string | null = "INR"): string {
  const grouped = formatIndianGrouping(amount);
  if (currency === "INR" || currency === null) {
    return `₹${grouped}`;
  }
  return `${currency} ${grouped}`;
}
