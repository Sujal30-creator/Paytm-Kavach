import type { Language, Outcome, RecipientStatus, Severity } from "./types";

export const OUTCOME_META: Record<
  Outcome,
  {
    badgeEn: string;
    badgeHi: string;
    symbol: string;
    containerClass: string;
    badgeClass: string;
  }
> = {
  no_detected_mismatch: {
    badgeEn: "No mismatch detected",
    badgeHi: "कोई अंतर नहीं मिला",
    symbol: "○",
    containerClass: "border-slate-300 bg-slate-50 text-slate-900",
    badgeClass: "border-slate-400 bg-white text-slate-800",
  },
  review_required: {
    badgeEn: "Review recommended",
    badgeHi: "समीक्षा आवश्यक",
    symbol: "!",
    containerClass: "border-amber-400 bg-amber-50 text-amber-950",
    badgeClass: "border-amber-600 bg-amber-100 text-amber-950",
  },
  strong_warning: {
    badgeEn: "Strong warning",
    badgeHi: "गंभीर चेतावनी",
    symbol: "▲",
    containerClass: "border-red-500 bg-red-50 text-red-950",
    badgeClass: "border-red-700 bg-red-100 text-red-950",
  },
  confirmation_required: {
    badgeEn: "Confirmation required",
    badgeHi: "राशि की पुष्टि आवश्यक",
    symbol: "?",
    containerClass: "border-blue-400 bg-blue-50 text-blue-950",
    badgeClass: "border-blue-600 bg-blue-100 text-blue-950",
  },
  insufficient_information: {
    badgeEn: "Insufficient information",
    badgeHi: "अधूरी जानकारी",
    symbol: "—",
    containerClass: "border-slate-300 bg-slate-50 text-slate-900",
    badgeClass: "border-slate-400 bg-slate-200 text-slate-800",
  },
};

export function labelRecipientStatus(status: RecipientStatus, lang: Language): string {
  const map: Record<RecipientStatus, { en: string; hi: string }> = {
    identifier_match: {
      en: "Matches synthetic demo directory entry",
      hi: "सिंथेटिक डेमो निर्देशिका प्रविष्टि से मेल खाता है",
    },
    name_only_match: {
      en: "Name matches demo entry (handle not confirmed)",
      hi: "केवल नाम मेल खाता है (हैंडल पुष्ट नहीं)",
    },
    mismatch: {
      en: "Recipient conflict — different from message",
      hi: "प्राप्तकर्ता अलग है — संदेश से मेल नहीं खाता",
    },
    unknown: {
      en: "Payee not in synthetic demo directory",
      hi: "प्राप्तकर्ता डेमो निर्देशिका में नहीं है",
    },
    not_comparable: {
      en: "Could not be compared",
      hi: "तुलना संभव नहीं",
    },
  };
  return map[status]?.[lang] ?? status;
}

export function labelAmountSource(source: string, lang: Language): string {
  const map: Record<string, { en: string; hi: string }> = {
    grounded_text: { en: "Found directly in message text", hi: "संदेश में सीधे मिली राशि" },
    ai_extracted: { en: "Read from image/words (unverified)", hi: "स्क्रीनशॉट/शब्दों से पढ़ी राशि" },
    customer_confirmed: { en: "Confirmed by you", hi: "आपके द्वारा पुष्ट" },
    customer_corrected: { en: "Corrected by you", hi: "आपके द्वारा संशोधित" },
  };
  return map[source]?.[lang] ?? source;
}

export function labelRole(role: string): string {
  const map: Record<string, string> = {
    requested: "Requested to pay",
    already_paid: "Already paid",
    total_due: "Total bill",
    minimum_due: "Minimum due",
    late_fee: "Late fee",
    discount: "Discount",
    reference: "Reference number",
    other: "Other amount",
    unclear: "Unclear role",
  };
  return map[role] ?? role.replace(/_/g, " ");
}

export function labelSeverity(severity: Severity): { text: string; symbol: string; className: string } {
  if (severity === "strong") {
    return {
      text: "Strong",
      symbol: "▲",
      className: "border-red-700 bg-red-100 text-red-950",
    };
  }
  if (severity === "review") {
    return {
      text: "Review",
      symbol: "!",
      className: "border-amber-700 bg-amber-100 text-amber-950",
    };
  }
  return {
    text: "Info",
    symbol: "i",
    className: "border-slate-500 bg-slate-100 text-slate-800",
  };
}

export function labelSignalCode(code: string): string {
  const map: Record<string, string> = {
    significant_overpayment: "Large overpayment",
    significant_underpayment: "Significant underpayment",
    amount_mismatch: "Amount difference",
    significant_customer_correction: "Large correction from extracted reading",
    recipient_mismatch: "Recipient conflict",
    recipient_unknown: "Unlisted recipient",
    recipient_not_comparable: "Recipient not comparable",
    amount_confirmation_required: "Amount confirmation needed",
    ambiguous_requested_amount: "Competing amounts found",
    completed_payment_context: "Message describes a completed payment",
    insufficient_payment_context: "No clear payment request",
    currency_mismatch: "Currency mismatch",
    urgency_present: "Urgency wording detected",
  };
  return map[code] ?? code.replace(/_/g, " ");
}

export function labelEnum(value: string): string {
  return value.replace(/_/g, " ");
}

const PURPOSE_HINDI: Record<string, string> = {
  "electricity bill": "बिजली बिल",
  "gas bill": "गैस बिल",
  "water bill": "पानी का बिल",
  "payment request": "भुगतान अनुरोध",
  "loan repayment": "ऋण वापसी",
};

/** The payment purpose read from a request, in the customer's language where a translation exists. */
export function labelPurpose(purpose: string, language: Language): string {
  if (language === "en") return purpose;
  return PURPOSE_HINDI[purpose.toLowerCase()] ?? purpose;
}
