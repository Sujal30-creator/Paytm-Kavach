import type { Money } from "./types";

/**
 * Money handling for the Kavach frontend.
 *
 * Amounts are canonical decimal strings ("4999.00"), never JavaScript numbers. Parsing and formatting use
 * string and BigInt arithmetic only. No floating point is involved anywhere in this file.
 */

/** Largest amount accepted, in paise. Equal to the backend default MAX_MONEY_AMOUNT (INR 10,000,000.00). */
const MAX_PAISE = BigInt("1000000000");

/** Why an amount was rejected. The interface layer turns each reason into English or Hindi text. */
export type MoneyInputReason =
  | "empty" //        nothing was entered
  | "format" //       not a number written in digits (letters, signs, exponent, stray characters)
  | "grouping" //     commas in the wrong places, for example 499,00 or 4,99 or 1,,000
  | "decimals" //     more than two digits after the decimal point, or a decimal point with no digits
  | "leading_zero" // an unnecessary leading zero, for example 0499
  | "zero" //         zero is not a payment
  | "too_large"; //   above the supported maximum

export interface ParsedMoneyResult {
  ok: true;
  normalized: Money;
}

export interface ParsedMoneyError {
  ok: false;
  reason: MoneyInputReason;
  /** English fallback text. Components should prefer the localised message for `reason`. */
  error: string;
}

const ENGLISH_MESSAGES: Record<MoneyInputReason, string> = {
  empty: "Enter an amount in INR.",
  format: "Enter the amount using digits only, for example 499 or 1,500.50.",
  grouping: "Commas must group digits in threes (1,500) or the Indian way (1,00,000). Check the amount.",
  decimals: "Use at most two digits after the decimal point, for example 499.50.",
  leading_zero: "Remove the extra zero at the start of the amount.",
  zero: "The amount must be greater than zero.",
  too_large: "The amount cannot exceed ₹1,00,00,000.00.",
};

// Optional rupee sign, optionally followed by spaces, then the number. Nothing else is allowed.
const RUPEE_PREFIX = /^₹\s*/;
// Digits only, or Western grouping (1,234,567) or Indian grouping (12,34,567). Nothing else.
const PLAIN_INTEGER = /^\d+$/;
const WESTERN_GROUPING = /^\d{1,3}(?:,\d{3})+$/;
const INDIAN_GROUPING = /^\d{1,2}(?:,\d{2})*,\d{3}$/;
const DECIMAL_PART = /^\d{1,2}$/;

function reject(reason: MoneyInputReason): ParsedMoneyError {
  return { ok: false, reason, error: ENGLISH_MESSAGES[reason] };
}

/**
 * Validate a typed or pasted INR amount and return it as a canonical decimal string with two decimals.
 *
 * Accepted: 499, 499.5, 499.00, ₹499, ₹ 499.00, 1,500, 12,345.67, 1,00,000, 12,34,567.89.
 * Rejected, with a reason and never reinterpreted: 499,00, 4,99, 49,99, 1,,000, 1,2,3, 1.234, -499, +499, 1e3, 0,
 * NaN, Infinity, an empty value, a decimal point without digits (499. and .5).
 *
 * Commas are checked against the grouping rules BEFORE they are removed, so a decimal comma such as 499,00 can
 * never silently become 49900.
 */
export function normalizeInrInput(raw: string): ParsedMoneyResult | ParsedMoneyError {
  const trimmed = raw.trim();
  if (!trimmed) return reject("empty");

  const withoutRupee = trimmed.replace(RUPEE_PREFIX, "");
  if (!withoutRupee) return reject("empty");

  const pointCount = withoutRupee.split(".").length - 1;
  if (pointCount > 1) return reject("format");
  const [integerPart, fractionPart] = withoutRupee.split(".");

  if (!/^[\d,]+$/.test(integerPart)) {
    // A decimal point with nothing before it (".5"), a sign, a letter, an exponent or any other character.
    return reject(integerPart === "" && fractionPart !== undefined ? "decimals" : "format");
  }
  if (fractionPart !== undefined && !/^\d*$/.test(fractionPart)) return reject("format");

  let digits: string;
  if (integerPart.includes(",")) {
    const grouped = WESTERN_GROUPING.test(integerPart) || INDIAN_GROUPING.test(integerPart);
    if (!grouped) return reject("grouping");
    digits = integerPart.replace(/,/g, "");
  } else if (PLAIN_INTEGER.test(integerPart)) {
    digits = integerPart;
  } else {
    return reject("format");
  }

  if (fractionPart !== undefined && !DECIMAL_PART.test(fractionPart)) return reject("decimals");
  if (digits.length > 1 && digits.startsWith("0")) return reject("leading_zero");

  const paise = BigInt(digits + (fractionPart ?? "").padEnd(2, "0"));
  if (paise <= BigInt(0)) return reject("zero");
  if (paise > MAX_PAISE) return reject("too_large");

  return { ok: true, normalized: formatPaise(paise) };
}

/** Canonical decimal string from an integer number of paise. */
function formatPaise(paise: bigint): Money {
  const text = paise.toString().padStart(3, "0");
  return `${text.slice(0, -2)}.${text.slice(-2)}`;
}

/** Format an Indian decimal string with Indian digit grouping (3-2-2) without float conversion. */
export function formatIndianGrouping(amount: Money): string {
  const trimmed = amount.trim();
  const negative = trimmed.startsWith("-");
  const unsigned = negative ? trimmed.slice(1) : trimmed;
  const [integerRaw, fractionPart] = unsigned.split(".");
  const integerPart = integerRaw || "0";
  let grouped = integerPart;
  if (integerPart.length > 3) {
    const lastThree = integerPart.slice(-3);
    const rest = integerPart.slice(0, -3);
    grouped = `${rest.replace(/\B(?=(\d{2})+(?!\d))/g, ",")},${lastThree}`;
  }
  const prefix = negative ? "-" : "";
  if (!fractionPart || fractionPart === "00") return `${prefix}${grouped}`;
  return `${prefix}${grouped}.${fractionPart}`;
}

export function formatMoneyDisplay(amount: Money, currency: string | null = "INR"): string {
  const grouped = formatIndianGrouping(amount);
  if (currency === "INR" || currency === null) return `₹${grouped}`;
  return `${currency} ${grouped}`;
}
