import type { Language, ScamConcernLevel, SignalStrength } from "./types";

export interface ScamCopy {
  title: string;
  subtitle: string;
  concernBadge: Record<ScamConcernLevel, string>;
  headline: Record<ScamConcernLevel, string>;
  noneBody: string;
  techniquesHeading: string;
  categoriesHeading: string;
  evidencePrefix: string;
  actionHeading: string;
  disclaimer: string;
  strengthLabel: Record<SignalStrength, string>;
  techniques: Record<string, string>;
  categories: Record<string, string>;
  actionsHi: Record<string, string>;
  semanticHeading: string;
  semanticSubtitle: string;
  semanticPatternPrefix: string;
  semanticCharacteristicsHeading: string;
  semanticCuesPrefix: string;
  semanticGuidanceHeading: string;
  semanticMatchLabel: Record<SignalStrength, string>;
}

const en: ScamCopy = {
  title: "Social engineering & scam pattern check",
  subtitle: "A local check of the message wording for common pressure tactics. It runs on this server, not an external AI.",
  concernBadge: {
    HIGH: "High concern",
    MEDIUM: "Moderate concern",
    NONE: "No patterns flagged",
  },
  headline: {
    HIGH: "Persuasion or pressure tactics detected",
    MEDIUM: "Possible scam pattern detected",
    NONE: "No social-engineering patterns flagged",
  },
  noneBody:
    "The local classifier did not detect known urgency, threat, or impersonation patterns in this message. Still check amounts and recipient details before paying.",
  techniquesHeading: "Manipulation tactics",
  categoriesHeading: "Recognised scenario patterns",
  evidencePrefix: "Matched cues:",
  actionHeading: "Suggested precaution",
  disclaimer: "Local wording check only. It is not a final verdict on whether a message is authentic.",
  strengthLabel: {
    low: "Low signal",
    medium: "Medium signal",
    high: "Strong signal",
  },
  techniques: {
    URGENCY: "Artificial urgency",
    THREAT: "Threat or penalty pressure",
    IMPERSONATION: "Authority or brand impersonation",
    SECRECY: "Request for secrecy / avoiding official support",
    REWARD_BAIT: "Prize, refund, or cashback lure",
    CREDENTIAL_REQUEST: "Sensitive credential request (OTP / PIN / CVV)",
    ADVANCE_FEE: "Upfront fee demanded to unlock money",
    PRESSURE_TO_PAY: "Pressure to pay immediately",
  },
  categories: {
    fake_kyc_update: "Fake KYC / account block scam",
    electricity_disconnection: "Electricity disconnection scare",
    fake_refund: "Fake tax or payment refund",
    cashback_and_rewards: "Cashback or prize bait",
    job_and_task_scam: "Job / task fee scam",
    fake_customer_support: "Fake customer support",
    government_impersonation: "Government / legal impersonation",
    investment_manipulation: "Fixed-return investment pitch",
    fake_delivery_charges: "Fake parcel / delivery fee",
    emergency_money_request: "Emergency money request",
  },
  actionsHi: {},
  semanticHeading: "This resembles a known scam pattern",
  semanticSubtitle: "Compared with a small library of known scam message patterns by word similarity. A resemblance is not proof.",
  semanticPatternPrefix: "Pattern — ",
  semanticCharacteristicsHeading: "Common characteristics:",
  semanticCuesPrefix: "Similar ideas:",
  semanticGuidanceHeading: "Recommended check",
  semanticMatchLabel: {
    low: "Slight resemblance",
    medium: "Some resemblance",
    high: "Close resemblance",
  },
};

const hi: ScamCopy = {
  title: "सोशल इंजीनियरिंग और धोखाधड़ी पैटर्न जाँच",
  subtitle: "संदेश के शब्दों में दबाव या भ्रामक तरीकों की जाँच करने वाला स्थानीय ML मॉडल।",
  concernBadge: {
    HIGH: "उच्च सतर्कता",
    MEDIUM: "मध्यम सतर्कता",
    NONE: "कोई पैटर्न नहीं मिला",
  },
  headline: {
    HIGH: "दबाव या सोशल इंजीनियरिंग के संकेत मिले",
    MEDIUM: "संभावित धोखाधड़ी पैटर्न मिला",
    NONE: "कोई सोशल-इंजीनियरिंग पैटर्न नहीं मिला",
  },
  noneBody:
    "स्थानीय मॉडल को इस संदेश में जल्दबाज़ी, धमकी या नकल के ज्ञात संकेत नहीं मिले। फिर भी भुगतान से पहले राशि और प्राप्तकर्ता ज़रूर जाँचें।",
  techniquesHeading: "दबाव बनाने के तरीके",
  categoriesHeading: "पहचाने गए संदिग्ध पैटर्न",
  evidencePrefix: "मुख्य शब्द संकेत:",
  actionHeading: "सुझाई गई सावधानी",
  disclaimer: "यह केवल संदेश के शब्दों की स्थानीय जाँच है, अंतिम निर्णय नहीं।",
  strengthLabel: {
    low: "हल्का संकेत",
    medium: "मध्यम संकेत",
    high: "मज़बूत संकेत",
  },
  techniques: {
    URGENCY: "कृत्रिम जल्दबाज़ी",
    THREAT: "धमकी या जुर्माने का डर",
    IMPERSONATION: "संस्था या अधिकारी की नकल",
    SECRECY: "बात छिपाने या आधिकारिक सहायता से बचने का दबाव",
    REWARD_BAIT: "इनाम, रिफंड या कैशबैक का लालच",
    CREDENTIAL_REQUEST: "संवेदनशील जानकारी (OTP / PIN / CVV) की माँग",
    ADVANCE_FEE: "पैसे पाने के लिए पहले शुल्क की माँग",
    PRESSURE_TO_PAY: "तुरंत भुगतान करने का दबाव",
  },
  categories: {
    fake_kyc_update: "नकली KYC / खाता बंद करने का डर",
    electricity_disconnection: "बिजली कनेक्शन काटने की धमकी",
    fake_refund: "नकली रिफंड का लालच",
    cashback_and_rewards: "नकली कैशबैक या इनाम",
    job_and_task_scam: "नौकरी / टास्क शुल्क धोखाधड़ी",
    fake_customer_support: "नकली कस्टमर सपोर्ट",
    government_impersonation: "सरकारी या कानूनी अधिकारी की नकल",
    investment_manipulation: "पक्के मुनाफे वाले निवेश का झांसा",
    fake_delivery_charges: "नकली पार्सल / डिलीवरी शुल्क",
    emergency_money_request: "आपातकालीन पैसे की माँग",
  },
  actionsHi: {
    "Do not share OTPs, PINs, CVVs or passwords with anyone asking for payment.":
      "भुगतान माँगने वाले किसी भी व्यक्ति के साथ OTP, PIN, CVV या पासवर्ड साझा न करें।",
    "Be cautious of any request to keep a payment secret or avoid official channels.":
      "भुगतान को गुप्त रखने या आधिकारिक चैनल से दूर रहने के किसी भी अनुरोध से सावधान रहें।",
    "Verify the sender's identity through the official website or app before proceeding.":
      "आगे बढ़ने से पहले आधिकारिक वेबसाइट या ऐप से भेजने वाले की पहचान की जाँच करें।",
    "Check the status of your account or service through the official provider's app or helpline before making any payment.":
      "कोई भी भुगतान करने से पहले सेवा प्रदाता के आधिकारिक ऐप या हेल्पलाइन पर अपने खाते की स्थिति जाँचें।",
    "Legitimate services do not charge fees upfront to release refunds or winnings.":
      "असली सेवाएँ रिफंड या इनाम जारी करने के लिए पहले से शुल्क नहीं लेतीं।",
    "Take a moment to verify the request through official channels before paying.":
      "भुगतान करने से पहले आधिकारिक चैनलों के माध्यम से अनुरोध की जाँच करें।",
    "Verify any prize or cashback claim through the official service's website or helpline.":
      "किसी भी इनाम या कैशबैक दावे की जाँच आधिकारिक वेबसाइट या हेल्पलाइन से करें।",
    "Do not make a payment under pressure. Verify first through official channels.":
      "दबाव में आकर भुगतान न करें। पहले आधिकारिक चैनलों से जाँच करें।",
  },
  semanticHeading: "यह एक ज्ञात धोखाधड़ी पैटर्न से मिलता-जुलता है",
  semanticSubtitle: "ज्ञात धोखाधड़ी संदेशों के छोटे संग्रह से शब्दों की समानता के आधार पर तुलना। समानता प्रमाण नहीं है।",
  semanticPatternPrefix: "पैटर्न — ",
  semanticCharacteristicsHeading: "सामान्य लक्षण:",
  semanticCuesPrefix: "मिलते-जुलते विचार:",
  semanticGuidanceHeading: "सुझाई गई जाँच",
  semanticMatchLabel: {
    low: "थोड़ी समानता",
    medium: "कुछ समानता",
    high: "काफ़ी मिलता-जुलता",
  },
};

export const SCAM_COPY: Record<Language, ScamCopy> = { en, hi };
