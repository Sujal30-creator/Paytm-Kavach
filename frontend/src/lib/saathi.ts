import { normalizeInrInput } from "./money.ts";
import type { IntakeState } from "./incidentFacts.ts";
import type { PaymentStatus, IncidentCategory } from "./incidentTypes.ts";

export type Suggestion = {
  paymentStatus?: PaymentStatus;
  category?: IncidentCategory;
  intendedAmount?: string;
  reportedAmount?: string;
};
type Reply = Suggestion | "private" | "unclear" | "amounts";
const paid = "made_by_customer";
const patterns: [RegExp, Suggestion][] = [
  [
    /^(?:i (?:paid|sent) (?:the money )?to the wrong (?:person|account|upi id)|maine galat number (?:par|pe) paise bhej diye|मैंने गलत नंबर पर पैसे भेज दिए)$/u,
    { paymentStatus: paid, category: "incorrect_recipient" },
  ],
  [
    /^(?:i (?:paid|sent money) (?:two times|twice by mistake)|maine (?:do|2) baar payment kar di|मैंने दो बार पैसे भेज दिए)$/u,
    { paymentStatus: paid, category: "duplicate_payment" },
  ],
  [/^(?:i was charged twice|paise do baar kat gaye|दो बार पैसे कट गए)$/u, { category: "duplicate_payment" }],
  [
    /^(?:i don't recognise this transaction|i don't recognize this transaction|मुझे यह लेनदेन याद नहीं है)$/u,
    { paymentStatus: "unknown" },
  ],
  [
    /^(?:i (?:have |had )?(?:already )?(?:paid|made (?:a |the )?payment)(?: already)?|maine (?:payment kar di(?:ya)?|paise bhej diye)|मैंने (?:भुगतान कर दिया|भुगतान किया|पैसे भेज दिए))$/,
    { paymentStatus: paid },
  ],
  [
    /^(?:i (?:haven't paid|have not paid|didn't pay|did not pay)(?: yet)?|(?:maine )?(?:abhi )?(?:payment|pay) nahi ki(?:ya)?|मैंने (?:अभी )?भुगतान नहीं किया)$/,
    { paymentStatus: "not_made" },
  ],
  [/^(?:i(?:'m| am) (?:not sure|unsure)(?: if i paid)?|pata nahi|मुझे नहीं पता)$/, { paymentStatus: "unknown" }],
  [
    /^(?:(?:money was |my account was )?debited without my (?:permission|authorisation|authorization)|i did not authori[sz]e (?:this|the) payment|mere bina permission ke paise kat gaye|मेरी अनुमति के बिना पैसे कट गए)$/,
    { paymentStatus: "made_without_customer_authorisation", category: "unauthorised_transaction" },
  ],
  [
    /^(?:i (?:accidentally )?(?:paid|sent) (?:too much|extra(?: money)?|the wrong amount|too little)|maine (?:galti se )?(?:zyada|jyada|kam|galat) paise bhej diye|मैंने (?:गलती से )?(?:ज़्यादा|ज्यादा|कम|गलत) पैसे भेज दिए)$/,
    { paymentStatus: paid, category: "incorrect_amount" },
  ],
  [
    /^(?:i (?:accidentally )?(?:paid|sent money to) (?:the )?wrong (?:person|recipient|account)|maine galat (?:aadmi|insaan|account) (?:ko|mein) paise bhej diye|मैंने गलत (?:व्यक्ति को|खाते में) पैसे भेज दिए)$/,
    { paymentStatus: paid, category: "incorrect_recipient" },
  ],
  [
    /^(?:i (?:accidentally )?paid twice|maine do baar (?:payment ki|paise bheje)|मैंने दो बार भुगतान किया)$/,
    { paymentStatus: paid, category: "duplicate_payment" },
  ],
  [
    /^(?:i (?:got|received) a suspicious payment request|suspicious payment request|मुझे संदिग्ध भुगतान अनुरोध मिला)$/,
    { category: "suspicious_payment_request" },
  ],
  [
    /^(?:i shared (?:an? |my )?(?:otp|pin|password)|maine otp share kiya|मैंने ओटीपी साझा किया)$/,
    { category: "sensitive_information_shared" },
  ],
  [/^(?:wrong amount|galat rakam|गलत राशि)$/, { category: "incorrect_amount" }],
  [/^(?:wrong recipient|galat recipient|गलत प्राप्तकर्ता)$/, { category: "incorrect_recipient" }],
  [/^(?:duplicate payment|दो बार भुगतान)$/, { category: "duplicate_payment" }],
];
const amount = String.raw`(?:₹|rs\.?|inr)?\s*([0-9][0-9,.]*)(?:\s*(?:rupees|rupaye|रुपये))?`;
const english = new RegExp(`^i (?:accidentally )?(?:paid|sent) ${amount} instead of ${amount}$`);
const reverse = new RegExp(`^(?:i (?:meant|intended) to pay ${amount} but (?:i )?paid ${amount})$`);
const planned = new RegExp(`^(?:mujhe|मुझे) ${amount} (?:dene the|देने थे) (?:lekin|लेकिन) ${amount} (?:de diye|दे दिए)$`);
const hindi = new RegExp(
  `^(?:maine|मैंने) (?:galti se |गलती से )?${amount} (?:ki jagah|की जगह|ke badle|के बदले) ${amount} (?:bhej diye|pay kiye|भेज दिए|दिए|का भुगतान किया)$`,
);

// Match a full statement only. Do not classify fragments of contradictions or questions.
export function suggestFacts(raw: string): Reply {
  const s = raw
    .normalize("NFC")
    .toLowerCase()
    .trim()
    .replace(/[’]/g, "'")
    .replace(/[०-९]/gu, (c) => String(c.charCodeAt(0) - 2406))
    .replace(/\s+/gu, " ")
    .replace(/[।!]$|(?<!\.)\.$/u, "");
  if (!s || s.length > 250) return "unclear";
  if (/@|\d{9}|(?:otp|pin|password|card|ओटीपी|पिन|पासवर्ड)/u.test(s) && /\d|@/.test(s)) return "private";
  const firstPaid = english.exec(s);
  const pair = firstPaid ?? reverse.exec(s) ?? hindi.exec(s) ?? planned.exec(s);
  if (pair) {
    const intended = normalizeInrInput(pair[firstPaid ? 2 : 1]);
    const reported = normalizeInrInput(pair[firstPaid ? 1 : 2]);
    if (!intended.ok || !reported.ok || intended.normalized === reported.normalized) return "amounts";
    return {
      paymentStatus: paid,
      category: "incorrect_amount",
      intendedAmount: intended.normalized,
      reportedAmount: reported.normalized,
    };
  }
  return patterns.find(([pattern]) => pattern.test(s))?.[1] ?? "unclear";
}

// Never replace a prior answer. Existing observations take precedence.
export function conflicts(state: IntakeState, proposal: Suggestion): boolean {
  return (Object.keys(proposal) as (keyof Suggestion)[]).some((k) => Boolean(state[k]) && state[k] !== proposal[k]);
}
