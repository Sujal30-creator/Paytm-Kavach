import type { Language } from "./types";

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
