import assert from "node:assert/strict";
import test from "node:test";
import { suggestFacts, conflicts } from "./saathi.ts";
import { EMPTY_INTAKE } from "./incidentFacts.ts";
const amounts = {
  paymentStatus: "made_by_customer",
  category: "incorrect_amount",
  reportedAmount: "4999.00",
  intendedAmount: "499.00",
} as const;
for (const phrase of [
  "I paid ₹4,999 instead of ₹499.",
  "I meant to pay 499 but I paid 4999",
  "Maine galti se ₹499 ki jagah ₹4,999 bhej diye",
  "मैंने ४९९ की जगह ४९९९ भेज दिए।",
])
  test(phrase, () => assert.deepEqual(suggestFacts(phrase), amounts));
test("preserve fractional money as strings", () =>
  assert.deepEqual(suggestFacts("I paid 500.75 instead of 499.50"), {
    ...amounts,
    intendedAmount: "499.50",
    reportedAmount: "500.75",
  }));
test("wrong amount without figures", () =>
  assert.deepEqual(suggestFacts("Maine galti se zyada paise bhej diye"), {
    paymentStatus: "made_by_customer",
    category: "incorrect_amount",
  }));
test("no invented status or sensitive answer", () => {
  assert.deepEqual(suggestFacts("I shared an OTP"), { category: "sensitive_information_shared" });
  assert.deepEqual(suggestFacts("wrong amount"), { category: "incorrect_amount" });
  assert.equal(suggestFacts("my OTP is 123456"), "private");
});
test("explicit status", () => {
  assert.deepEqual(suggestFacts("I haven't paid yet"), { paymentStatus: "not_made" });
  assert.deepEqual(suggestFacts("I am not sure"), { paymentStatus: "unknown" });
  assert.deepEqual(suggestFacts("Money was debited without my permission"), {
    paymentStatus: "made_without_customer_authorisation",
    category: "unauthorised_transaction",
  });
});
test("ambiguous, mixed, negated and action statements never apply", () => {
  for (const s of [
    "I did not pay twice",
    "I paid twice?",
    "paid 499 4999",
    "I paid twice but got refunded",
    "send complaint",
    "yes",
    "I paid 4999 instead of 499 and 123",
    "I paid 499,00 instead of 499",
    "I paid 499 instead of 499",
  ])
    assert.equal(typeof suggestFacts(s), "string");
});
test("prior facts are protected", () => {
  assert(!conflicts(EMPTY_INTAKE, amounts));
  assert(conflicts({ ...EMPTY_INTAKE, reportedAmount: "900" }, amounts));
  assert(conflicts({ ...EMPTY_INTAKE, paymentStatus: "not_made" }, amounts));
});
test("a duplicate debit alone does not establish who paid", () => {
  for (const s of ["I was charged twice", "दो बार पैसे कट गए", "paise do baar kat gaye"])
    assert.deepEqual(suggestFacts(s), { category: "duplicate_payment" });
});
test("recognise explicit duplicate and recipient descriptions", () => {
  for (const s of [
    "Maine galat number pe paise bhej diye",
    "मैंने गलत नंबर पर पैसे भेज दिए",
    "I sent money to the wrong account",
  ])
    assert.deepEqual(suggestFacts(s), { category: "incorrect_recipient", paymentStatus: "made_by_customer" });
  assert.deepEqual(suggestFacts("I paid twice by mistake"), {
    category: "duplicate_payment",
    paymentStatus: "made_by_customer",
  });
});
test("keep the intended and actual roles in Hindi and Hinglish", () => {
  for (const s of ["Mujhe 499 dene the lekin 4999 de diye", "मुझे ४९९ देने थे लेकिन ४९९९ दे दिए"])
    assert.deepEqual(suggestFacts(s), amounts);
});
test("uncertainty is not an authorisation decision", () => {
  assert.deepEqual(suggestFacts("I don’t recognise this transaction"), { paymentStatus: "unknown" });
  for (const s of [
    "Was I charged twice?",
    "I was charged twice and then refunded",
    "I never sent money to the wrong account",
  ])
    assert.equal(suggestFacts(s), "unclear");
});
