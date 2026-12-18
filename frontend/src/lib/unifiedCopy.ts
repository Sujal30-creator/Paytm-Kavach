import type { CheckKey } from "./unifiedAssessmentView";
import type { Language } from "./types";

/** Copy for the unified result: summary, explanations, check status, chart and the demo dialog. */
export interface UnifiedCopy {
  directionHeadline: string;
  advisoryHeadline: string;
  advisoryBadge: string;
  directionBadge: string;
  leadReason: {
    direction_conflict: (expected: string, proposed: string) => string;
    lookalike_recipient: (selected: string, reference: string) => string;
    unusual_amount: (typical: string, proposed: string) => string;
    message_pressure: string;
  };
  notAccusation: string;
  alsoReview: string;
  deterministicHeading: string;
  /** Shown under "Could not compare" only when comparisonContext is "direction_not_comparable". */
  directionNotComparable: string;
  findingsHeading: string;
  findingsLead: string;
  levelLabel: { high: string; review: string };
  titles: {
    direction_conflict: string;
    lookalike_recipient: string;
    unusual_amount: string;
    message_pressure: string;
  };
  direction: { expected: string; proposed: string; reason: string; next: string };
  lookalike: {
    expected: string;
    selected: string;
    reason: (reference: string) => string;
    edits: (n: number) => string;
    next: string;
  };
  unusual: {
    reason: (typical: string, count: number, proposed: string) => string;
    ratio: (ratio: string) => string;
    weakBaseline: string;
    next: string;
  };
  message: {
    reason: string;
    evidence: string;
    pattern: (title: string) => string;
    next: string;
  };
  checksHeading: string;
  checkName: Record<CheckKey, string>;
  checkState: { clear: string; raised: string; unavailable: string; pending: string };
  unavailableNote: string;
  reassuranceReplaced: string;
  syntheticDisclosure: string;
  chart: {
    title: string;
    pastRange: string;
    typical: string;
    proposed: string;
    scaleNote: string;
    summary: (min: string, max: string, typical: string, proposed: string) => string;
  };
  amountChip: { not_compared: string; match: string; differ: string };
  medianExplained: string;
  demoDialog: { title: string; body: string; confirm: string; cancel: string };
  profileFacts: string[];
}

const en: UnifiedCopy = {
  directionHeadline: "You expected to receive money, but this would send money",
  advisoryHeadline: "Review this payment before you continue",
  advisoryBadge: "Review needed",
  directionBadge: "Direction conflict",
  leadReason: {
    direction_conflict: (expected, proposed) => `You expected: ${expected}. The selected action: ${proposed}.`,
    lookalike_recipient: (selected, reference) =>
      `The recipient "${selected}" is spelled like "${reference}" but is not the same.`,
    unusual_amount: (typical, proposed) =>
      `This payment of ${proposed} is far above this profile's typical payment of ${typical}.`,
    message_pressure: "The message uses pressure or wording common in payment scams.",
  },
  notAccusation: "This is a reason to check, not proof of fraud. Kavach does not block or make payments.",
  alsoReview: "Also review:",
  deterministicHeading: "Amount and recipient check",
  directionNotComparable:
    "Why there is no amount comparison: the message offers money to you, but the selected action would send money from you. These are not the same type of payment, so there is no requested payment to compare the amount with. The direction warning above is the main point to review.",
  findingsHeading: "Why Kavach is asking you to review this",
  findingsLead: "Each point below comes from the message and payment details you provided.",
  levelLabel: { high: "Important", review: "Worth checking" },
  titles: {
    direction_conflict: "Payment direction mismatch",
    lookalike_recipient: "Possible lookalike recipient",
    unusual_amount: "Unusual payment for this profile",
    message_pressure: "Pressure or scam-like wording in the message",
  },
  direction: {
    expected: "You expected",
    proposed: "The selected action",
    reason: "The selected action would authorise an outgoing payment.",
    next: "Receiving money never needs your UPI PIN or an approved request. Do not approve it.",
  },
  lookalike: {
    expected: "Expected",
    selected: "Selected",
    reason: (reference) =>
      `The spelling is close to "${reference}". Kavach cannot confirm who either recipient is.`,
    edits: (n) => (n === 1 ? "1 character different" : `${n} characters different`),
    next: "Check the payee name and handle in the official app before paying.",
  },
  unusual: {
    reason: (typical, count, proposed) =>
      `This synthetic profile usually pays around ${typical} (the middle value of ${count} similar past payments). This payment is ${proposed}.`,
    ratio: (ratio) => `About ${ratio} times the typical payment.`,
    weakBaseline: "This profile has no similar past payments, so it is compared with all its payments.",
    next: "Check whether the bill includes extra dues or a typing mistake.",
  },
  message: {
    reason: "Payment scams often use these tactics to rush a decision.",
    evidence: "Words from the message:",
    pattern: (title) => `Resembles a known scam pattern: ${title}`,
    next: "Check the request through the official app, website or helpline before paying.",
  },
  checksHeading: "Checks on this payment",
  checkName: {
    message: "Message wording",
    anomaly: "Personal payment pattern",
    impersonation: "Recipient spelling",
    intent: "Payment direction",
  },
  checkState: {
    clear: "No concern found",
    raised: "Concern found, see above",
    unavailable: "Unavailable",
    pending: "Checking…",
  },
  unavailableNote: "Some additional checks were unavailable. Review the payment details carefully.",
  reassuranceReplaced:
    "The amount and recipient match the request, but other checks found points to review below.",
  syntheticDisclosure: "Based on a synthetic demonstration profile.",
  chart: {
    title: "This payment compared with past payments",
    pastRange: "Past range",
    typical: "Typical payment",
    proposed: "This payment",
    scaleNote: "Bar lengths are to scale, from ₹0.",
    summary: (min, max, typical, proposed) =>
      `Past payments ranged from ${min} to ${max}, with a typical payment of ${typical}. This payment is ${proposed}.`,
  },
  amountChip: {
    not_compared: "Amounts not compared",
    match: "Amounts match the request",
    differ: "Amounts differ from the request",
  },
  medianExplained: "Typical payment means the middle value: half of the past payments were lower and half higher.",
  demoDialog: {
    title: "Replace the payment you entered?",
    body: "The demonstration fills in ₹12,000 to Sunrise Power Ltd and the household profile. Your current entries will be replaced. Nothing is paid.",
    confirm: "Use the demonstration",
    cancel: "Keep my entries",
  },
  profileFacts: [
    "Profiles contain synthetic transactions only.",
    "No real Paytm account is connected.",
    "Choosing a profile adds demonstration context to the check. No money moves.",
  ],
};

const hi: UnifiedCopy = {
  directionHeadline: "आप पैसे पाने की उम्मीद कर रहे थे, पर इससे पैसे आपके खाते से जाएँगे",
  advisoryHeadline: "आगे बढ़ने से पहले इस भुगतान को जाँचें",
  advisoryBadge: "जाँच ज़रूरी",
  directionBadge: "दिशा में टकराव",
  leadReason: {
    direction_conflict: (expected, proposed) => `आपकी उम्मीद: ${expected}। चुनी गई कार्रवाई: ${proposed}।`,
    lookalike_recipient: (selected, reference) =>
      `प्राप्तकर्ता "${selected}" की वर्तनी "${reference}" जैसी है, पर दोनों एक नहीं हैं।`,
    unusual_amount: (typical, proposed) =>
      `यह ${proposed} का भुगतान इस प्रोफ़ाइल के सामान्य भुगतान ${typical} से बहुत ज़्यादा है।`,
    message_pressure: "संदेश में दबाव या भुगतान धोखाधड़ी जैसे शब्द हैं।",
  },
  notAccusation: "यह जाँचने का कारण है, धोखाधड़ी का प्रमाण नहीं। कवच कोई भुगतान न रोकता है, न करता है।",
  alsoReview: "यह भी देखें:",
  deterministicHeading: "राशि और प्राप्तकर्ता की जाँच",
  directionNotComparable:
    "राशि की तुलना क्यों नहीं हुई: संदेश आपको पैसे देने की बात करता है, पर चुनी गई कार्रवाई से पैसे आपके खाते से जाएँगे। ये एक ही तरह के भुगतान नहीं हैं, इसलिए राशि की तुलना के लिए कोई माँगा गया भुगतान नहीं है। ऊपर दी गई दिशा की चेतावनी ही देखने वाली मुख्य बात है।",
  findingsHeading: "कवच आपसे यह जाँच क्यों करवा रहा है",
  findingsLead: "नीचे का हर बिंदु आपके दिए संदेश और भुगतान विवरण से है।",
  levelLabel: { high: "ज़रूरी", review: "देखने योग्य" },
  titles: {
    direction_conflict: "भुगतान की दिशा मेल नहीं खाती",
    lookalike_recipient: "मिलते-जुलते नाम वाला प्राप्तकर्ता",
    unusual_amount: "इस प्रोफ़ाइल के लिए असामान्य भुगतान",
    message_pressure: "संदेश में दबाव या धोखाधड़ी जैसे शब्द",
  },
  direction: {
    expected: "आपकी उम्मीद",
    proposed: "चुनी गई कार्रवाई",
    reason: "चुनी गई कार्रवाई आपके खाते से पैसे भेजने की अनुमति देगी।",
    next: "पैसे पाने के लिए कभी UPI पिन डालने या अनुरोध मंज़ूर करने की ज़रूरत नहीं होती। इसे मंज़ूर न करें।",
  },
  lookalike: {
    expected: "अपेक्षित",
    selected: "चुना गया",
    reason: (reference) => `वर्तनी "${reference}" के करीब है। कवच किसी भी प्राप्तकर्ता की पहचान की पुष्टि नहीं कर सकता।`,
    edits: (n) => `${n} अक्षर का अंतर`,
    next: "भुगतान से पहले आधिकारिक ऐप में प्राप्तकर्ता का नाम और हैंडल जाँचें।",
  },
  unusual: {
    reason: (typical, count, proposed) =>
      `यह सिंथेटिक प्रोफ़ाइल आमतौर पर लगभग ${typical} देती है (${count} मिलते-जुलते पिछले भुगतानों का बीच का मान)। यह भुगतान ${proposed} है।`,
    ratio: (ratio) => `सामान्य भुगतान का लगभग ${ratio} गुना।`,
    weakBaseline: "इस प्रोफ़ाइल में ऐसे पिछले भुगतान नहीं हैं, इसलिए तुलना सभी भुगतानों से की गई है।",
    next: "जाँचें कि बिल में अतिरिक्त बकाया या टाइपिंग की गलती तो नहीं है।",
  },
  message: {
    reason: "भुगतान धोखाधड़ी में अक्सर जल्दी फ़ैसला करवाने के लिए ऐसे तरीके अपनाए जाते हैं।",
    evidence: "संदेश के शब्द:",
    pattern: (title) => `एक ज्ञात धोखाधड़ी पैटर्न से मिलता-जुलता: ${title}`,
    next: "भुगतान से पहले आधिकारिक ऐप, वेबसाइट या हेल्पलाइन से अनुरोध की जाँच करें।",
  },
  checksHeading: "इस भुगतान पर की गई जाँचें",
  checkName: {
    message: "संदेश के शब्द",
    anomaly: "व्यक्तिगत भुगतान पैटर्न",
    impersonation: "प्राप्तकर्ता की वर्तनी",
    intent: "भुगतान की दिशा",
  },
  checkState: {
    clear: "कोई चिंता नहीं मिली",
    raised: "चिंता मिली, ऊपर देखें",
    unavailable: "उपलब्ध नहीं",
    pending: "जाँच हो रही है…",
  },
  unavailableNote: "कुछ अतिरिक्त जाँचें उपलब्ध नहीं थीं। भुगतान का विवरण ध्यान से जाँचें।",
  reassuranceReplaced: "राशि और प्राप्तकर्ता अनुरोध से मेल खाते हैं, पर दूसरी जाँचों में नीचे दिए बिंदु देखने योग्य हैं।",
  syntheticDisclosure: "एक सिंथेटिक (काल्पनिक) प्रदर्शन प्रोफ़ाइल पर आधारित।",
  chart: {
    title: "यह भुगतान पिछले भुगतानों की तुलना में",
    pastRange: "पिछली सीमा",
    typical: "सामान्य भुगतान",
    proposed: "यह भुगतान",
    scaleNote: "पट्टियों की लंबाई ₹0 से अनुपात में है।",
    summary: (min, max, typical, proposed) =>
      `पिछले भुगतान ${min} से ${max} के बीच थे, सामान्य भुगतान ${typical}। यह भुगतान ${proposed} है।`,
  },
  amountChip: {
    not_compared: "राशियों की तुलना नहीं हुई",
    match: "राशि अनुरोध से मेल खाती है",
    differ: "राशि अनुरोध से अलग है",
  },
  medianExplained: "सामान्य भुगतान यानी बीच का मान: आधे पिछले भुगतान इससे कम और आधे ज़्यादा थे।",
  demoDialog: {
    title: "आपका दर्ज भुगतान बदलें?",
    body: "प्रदर्शन में Sunrise Power Ltd को ₹12,000 और घरेलू प्रोफ़ाइल भरे जाएँगे। आपकी अभी की प्रविष्टियाँ बदल जाएँगी। कोई भुगतान नहीं होगा।",
    confirm: "प्रदर्शन भरें",
    cancel: "मेरी प्रविष्टियाँ रखें",
  },
  profileFacts: [
    "प्रोफ़ाइल में केवल सिंथेटिक (काल्पनिक) लेन-देन हैं।",
    "कोई असली Paytm खाता जुड़ा नहीं है।",
    "प्रोफ़ाइल चुनने से जाँच को प्रदर्शन का संदर्भ मिलता है। कोई पैसा नहीं जाता।",
  ],
};

export const UNIFIED_COPY: Record<Language, UnifiedCopy> = { en, hi };
