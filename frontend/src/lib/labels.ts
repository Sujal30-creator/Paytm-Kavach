import type { Language } from "./types";

const PURPOSE_HINDI: Record<string, string> = {
  "electricity bill": "बिजली बिल",
  "gas bill": "गैस बिल",
  "water bill": "पानी का बिल",
  "broadband bill": "ब्रॉडबैंड बिल",
  "payment request": "भुगतान अनुरोध",
  "loan repayment": "ऋण वापसी",
  "kyc update fee": "KYC अपडेट शुल्क",
  "membership renewal": "सदस्यता नवीनीकरण",
  "order payment": "ऑर्डर भुगतान",
  "refund (customer asked to approve a collect request)": "रिफंड (कलेक्ट अनुरोध स्वीकार करने को कहा गया)",
  "remaining bill balance": "बाकी बिल राशि",
  "term fee": "टर्म शुल्क",
};

/** The payment purpose read from a request, in the customer's language where a translation exists. */
export function labelPurpose(purpose: string, language: Language): string {
  if (language === "en") return purpose;
  return PURPOSE_HINDI[purpose.toLowerCase()] ?? purpose;
}
