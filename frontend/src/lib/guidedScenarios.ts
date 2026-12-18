import type { SimulatedActionKind } from "./protectionCheckTypes";
import type { Language } from "./types";

/**
 * Guided demonstration scenarios for the home screen. Each one only prepares synthetic input for the normal journey:
 *
 * - a text scenario fills in a catalogue sample message (the mock backend recognises only catalogue text);
 * - the screenshot scenario loads a synthetic catalogue screenshot through the normal image upload;
 * - the checkout values (amount, recipient, synthetic profile, payment action) are a *suggestion* the customer
 *   applies with an explicit button press at the payment step.
 *
 * No result is stored here. Every warning comes from the real analysis, assessment and local checks. Nothing is
 * paid, no incident is created and nothing is sent to an external AI service in demo mode.
 */

export type ScenarioIcon = "amount" | "pressure" | "chart" | "recipient" | "refund" | "screenshot" | "help";

export interface ScenarioCheckout {
  /** Decimal string, applied to the amount field only when the customer presses "Use this suggestion". */
  amount: string;
  merchantId?: string;
  /** A typed payment handle (synthetic). */
  handle?: string;
  profileId?: string;
  action?: SimulatedActionKind;
}

export type ScenarioStart =
  | { kind: "text"; sampleId: string; checkout: ScenarioCheckout }
  | { kind: "image"; imagePath: string; fileName: string; checkout: ScenarioCheckout }
  | { kind: "simulator" }
  | { kind: "help" };

export interface GuidedScenario {
  id: string;
  icon: ScenarioIcon;
  featured: boolean;
  start: ScenarioStart;
  copy: Record<Language, { title: string; body: string; action: string; tag: string }>;
}

export const GUIDED_SCENARIOS: GuidedScenario[] = [
  {
    id: "wrong_amount",
    icon: "amount",
    featured: true,
    start: {
      kind: "text",
      sampleId: "pay_electricity_499_pending",
      checkout: { amount: "4999.00", merchantId: "mch_sunrise_power" },
    },
    copy: {
      en: { title: "Wrong payment amount", body: "A ₹499 bill, but ₹4,999 is entered on the payment screen.", action: "Try this scenario", tag: "Message" },
      hi: { title: "गलत भुगतान राशि", body: "बिल ₹499 का है, पर भुगतान स्क्रीन पर ₹4,999 दर्ज है।", action: "यह स्थिति आज़माएँ", tag: "संदेश" },
    },
  },
  {
    id: "suspicious_refund",
    icon: "refund",
    featured: true,
    start: {
      kind: "text",
      sampleId: "pay_refund_collect_2000",
      checkout: { amount: "2000.00", action: "approve_collect_debit" },
    },
    copy: {
      en: { title: "A suspicious refund", body: "Check a request that asks you to approve a payment to receive money.", action: "Try this scenario", tag: "Message" },
      hi: { title: "संदिग्ध रिफंड", body: "ऐसे अनुरोध की जाँच करें जो पैसे पाने के लिए भुगतान मंज़ूर करने को कहता है।", action: "यह स्थिति आज़माएँ", tag: "संदेश" },
    },
  },
  {
    id: "pressure",
    icon: "pressure",
    featured: true,
    start: { kind: "text", sampleId: "urgent_electricity_bill_499", checkout: { amount: "499.00" } },
    copy: {
      en: { title: "Pressure to pay now", body: "A bill that threatens to cut your power today.", action: "Try this scenario", tag: "Message" },
      hi: { title: "तुरंत भुगतान का दबाव", body: "एक बिल जो आज ही बिजली काटने की धमकी देता है।", action: "यह स्थिति आज़माएँ", tag: "संदेश" },
    },
  },
  {
    id: "lookalike",
    icon: "recipient",
    featured: true,
    start: {
      kind: "text",
      sampleId: "pay_electricity_499_pending",
      checkout: { amount: "499.00", handle: "sunrlse.power@kavachdemo" },
    },
    copy: {
      en: { title: "A lookalike recipient", body: "Pay the right amount to a handle that is spelled almost the same.", action: "Try this scenario", tag: "Message" },
      hi: { title: "मिलता-जुलता प्राप्तकर्ता", body: "सही राशि, पर लगभग एक जैसी वर्तनी वाले हैंडल को भुगतान।", action: "यह स्थिति आज़माएँ", tag: "संदेश" },
    },
  },
  {
    id: "unusual_bill",
    icon: "chart",
    featured: false,
    start: { kind: "simulator" },
    copy: {
      en: { title: "An unusual monthly bill", body: "Compare a payment with a synthetic customer's past payments.", action: "Open the simulator", tag: "Synthetic profile" },
      hi: { title: "असामान्य मासिक बिल", body: "एक भुगतान की तुलना सिंथेटिक ग्राहक के पिछले भुगतानों से करें।", action: "सिम्युलेटर खोलें", tag: "सिंथेटिक प्रोफ़ाइल" },
    },
  },
  {
    id: "hindi_screenshot",
    icon: "screenshot",
    featured: false,
    start: {
      kind: "image",
      imagePath: "/demo/hi_electricity_1200.png",
      fileName: "synthetic-hindi-electricity-bill.png",
      checkout: { amount: "12000.00" },
    },
    copy: {
      en: { title: "A Hindi electricity bill", body: "Check a synthetic Hindi bill screenshot and confirm the amount it asks for.", action: "Try this scenario", tag: "Screenshot" },
      hi: { title: "हिन्दी बिजली बिल", body: "एक काल्पनिक हिन्दी बिल के स्क्रीनशॉट की जाँच करें और उसमें माँगी गई राशि की पुष्टि करें।", action: "यह स्थिति आज़माएँ", tag: "स्क्रीनशॉट" },
    },
  },
  {
    id: "already_paid",
    icon: "help",
    featured: false,
    start: { kind: "help" },
    copy: {
      en: { title: "Already paid?", body: "Get step-by-step guidance and prepare a complaint draft.", action: "Get help", tag: "Help" },
      hi: { title: "पहले ही भुगतान कर दिया?", body: "कदम-दर-कदम मार्गदर्शन पाएँ और शिकायत का मसौदा तैयार करें।", action: "मदद लें", tag: "मदद" },
    },
  },
];

export function findScenario(id: string | null | undefined): GuidedScenario | null {
  return GUIDED_SCENARIOS.find((scenario) => scenario.id === id) ?? null;
}

/** The checkout suggestion of a payment scenario, or null for the simulator and help scenarios. */
export function scenarioCheckout(scenario: GuidedScenario | null): ScenarioCheckout | null {
  if (!scenario) return null;
  return scenario.start.kind === "text" || scenario.start.kind === "image" ? scenario.start.checkout : null;
}

export const SCENARIO_COPY: Record<
  Language,
  {
    heading: string;
    lead: string;
    viewAll: (count: number) => string;
    showFewer: string;
    note: string;
    suggestionLead: string;
    profile: (name: string) => string;
    action: (label: string) => string;
    replaceTitle: string;
    replaceBody: string;
    replaceConfirm: string;
    replaceCancel: string;
    imageLoading: string;
    imageFailed: string;
  }
> = {
  en: {
    heading: "Explore Kavach with sample scenarios",
    lead: "Try a situation and see how Kavach can help.",
    viewAll: (count) => `View all ${count} scenarios`,
    showFewer: "Show fewer scenarios",
    note: "Synthetic examples. You still run each check yourself; nothing is paid.",
    suggestionLead: "This scenario suggests the payment below. Nothing is filled in until you choose it.",
    profile: (name) => `Synthetic profile: ${name}`,
    action: (label) => `Payment action: ${label}`,
    replaceTitle: "Replace what you entered?",
    replaceBody: "The scenario's suggestion will replace the amount, recipient and options you entered. Nothing is paid.",
    replaceConfirm: "Use the suggestion",
    replaceCancel: "Keep my entries",
    imageLoading: "Loading the synthetic screenshot…",
    imageFailed: "The synthetic screenshot could not be loaded. You can upload one yourself.",
  },
  hi: {
    heading: "उदाहरण स्थितियों के साथ कवच को जानें",
    lead: "कोई स्थिति आज़माएँ और देखें कि कवच कैसे मदद कर सकता है।",
    viewAll: (count) => `सभी ${count} स्थितियाँ देखें`,
    showFewer: "कम स्थितियाँ दिखाएँ",
    note: "काल्पनिक उदाहरण। हर जाँच आप स्वयं चलाते हैं; कोई भुगतान नहीं होता।",
    suggestionLead: "यह स्थिति नीचे दिया भुगतान सुझाती है। जब तक आप इसे नहीं चुनते, कुछ नहीं भरा जाता।",
    profile: (name) => `सिंथेटिक प्रोफ़ाइल: ${name}`,
    action: (label) => `भुगतान कार्रवाई: ${label}`,
    replaceTitle: "आपकी दर्ज जानकारी बदलें?",
    replaceBody: "स्थिति का सुझाव आपकी दर्ज राशि, प्राप्तकर्ता और विकल्पों की जगह ले लेगा। कोई भुगतान नहीं होगा।",
    replaceConfirm: "सुझाव उपयोग करें",
    replaceCancel: "मेरी प्रविष्टियाँ रखें",
    imageLoading: "काल्पनिक स्क्रीनशॉट लोड हो रहा है…",
    imageFailed: "काल्पनिक स्क्रीनशॉट लोड नहीं हो सका। आप स्वयं एक अपलोड कर सकते हैं।",
  },
};
