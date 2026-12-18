import type { AnomalyConcernLevel, AnomalyMethod } from "./anomalyTypes";
import type { Language } from "./types";

export interface AnomalyCopy {
  pickerTitle: string;
  pickerLead: string;
  noneOption: string;
  noneHint: string;
  loadingProfiles: string;
  profilesFailed: string;
  retryProfiles: string;
  demoFillButton: string;
  historyHeading: (count: number) => string;
  panelTitle: string;
  concernLabel: Record<AnomalyConcernLevel, string>;
  insufficientLabel: string;
  mismatchSummaryLabel: string;
  mismatchNone: string;
  mismatchPresent: string;
  anomalySummaryLabel: string;
  methodLabel: Record<AnomalyMethod, string>;
  baselineHeading: string;
  medianLabel: string;
  rangeLabel: string;
  madLabel: string;
  ratioLabel: string;
  indicatorsHeading: string;
  featuresHeading: string;
  syntheticNote: string;
  homeCardTitle: string;
  homeCardBody: string;
  homeCardAction: string;
  simulatorTitle: string;
  simulatorLead: string;
  simulatorRun: string;
  simulatorRunning: string;
  simulatorAmountLabel: string;
  simulatorMerchantLabel: string;
  simulatorLoadScenario: string;
  simulatorSimulatedRequest: string;
}

const en: AnomalyCopy = {
  pickerTitle: "Choose a synthetic customer profile (optional)",
  pickerLead: "Compare this payment with the usual payments of a synthetic (invented) demonstration customer.",
  noneOption: "No profile selected (amount & recipient check only)",
  noneHint: "Select a synthetic persona to include personalised behavioural anomaly checks.",
  loadingProfiles: "Loading synthetic profiles…",
  profilesFailed: "Could not load synthetic profiles.",
  retryProfiles: "Try again",
  demoFillButton: "Load ₹12,000 electricity anomaly scenario",
  historyHeading: (count: number) => `Recent synthetic history (${count} recorded transactions)`,
  panelTitle: "Personalised behavioural check",
  concernLabel: {
    HIGH: "High",
    MEDIUM: "Medium",
    NONE: "Normal",
  },
  insufficientLabel: "Insufficient history",
  mismatchSummaryLabel: "Amount mismatch",
  mismatchNone: "None",
  mismatchPresent: "Detected",
  anomalySummaryLabel: "Personalised anomaly",
  methodLabel: {
    isolation_forest_and_baseline: "How it was checked: compared with past payments, plus a pattern model (Isolation Forest)",
    statistical_baseline: "How it was checked: compared with past payments (typical value and variation)",
    insufficient_history: "Insufficient history (< 3 transactions)",
  },
  baselineHeading: "Historical baseline",
  medianLabel: "Typical payment (middle value)",
  rangeLabel: "Recent range",
  madLabel: "Typical variation",
  ratioLabel: "Times the typical payment",
  indicatorsHeading: "Deviation indicators",
  featuresHeading: "Behavioural features evaluated",
  syntheticNote:
    "Demonstration only using synthetic customer histories. A future Paytm integration could use authorised transaction history for personalised protection.",
  homeCardTitle: "Personalised anomaly detection",
  homeCardBody:
    "See how Kavach flags an unusual ₹12,000 electricity payment against a customer's ₹480–₹550 history even when there is no bill mismatch.",
  homeCardAction: "Try personalised anomaly demo",
  simulatorTitle: "Personalised payment anomaly check",
  simulatorLead:
    "See how Kavach points out payments that differ sharply from a synthetic customer's usual pattern.",
  simulatorRun: "Check behavioural anomaly",
  simulatorRunning: "Checking pattern…",
  simulatorAmountLabel: "Payment amount (INR)",
  simulatorMerchantLabel: "Recipient",
  simulatorLoadScenario: "Reset to ₹12,000 electricity scenario",
  simulatorSimulatedRequest: "Simulated bill & entered payment both match at ₹12,000 to Sunrise Power Ltd (no amount mismatch).",
};

const hi: AnomalyCopy = {
  pickerTitle: "सिंथेटिक ग्राहक प्रोफ़ाइल चुनें (वैकल्पिक)",
  pickerLead: "इस भुगतान की तुलना एक सिंथेटिक (काल्पनिक) प्रदर्शन ग्राहक के सामान्य भुगतानों से करें।",
  noneOption: "कोई प्रोफ़ाइल नहीं चुनी (केवल राशि और प्राप्तकर्ता जाँच)",
  noneHint: "व्यक्तिगत व्यवहार विचलन जाँच जोड़ने के लिए एक सिंथेटिक प्रोफ़ाइल चुनें।",
  loadingProfiles: "सिंथेटिक प्रोफ़ाइल लोड हो रहे हैं…",
  profilesFailed: "सिंथेटिक प्रोफ़ाइल लोड नहीं हो सके।",
  retryProfiles: "फिर से प्रयास करें",
  demoFillButton: "₹12,000 बिजली बिल विचलन डेमो भरें",
  historyHeading: (count: number) => `हाल का सिंथेटिक इतिहास (कुल ${count} भुगतान)`,
  panelTitle: "व्यक्तिगत व्यवहार जाँच",
  concernLabel: {
    HIGH: "उच्च",
    MEDIUM: "मध्यम",
    NONE: "सामान्य",
  },
  insufficientLabel: "अपर्याप्त इतिहास",
  mismatchSummaryLabel: "राशि अंतर",
  mismatchNone: "कोई नहीं",
  mismatchPresent: "मिला",
  anomalySummaryLabel: "व्यक्तिगत विचलन",
  methodLabel: {
    isolation_forest_and_baseline: "जाँच कैसे हुई: पिछले भुगतानों से तुलना और एक पैटर्न मॉडल (Isolation Forest)",
    statistical_baseline: "जाँच कैसे हुई: पिछले भुगतानों से तुलना (सामान्य मान और उतार-चढ़ाव)",
    insufficient_history: "अपर्याप्त इतिहास (3 से कम भुगतान)",
  },
  baselineHeading: "ऐतिहासिक आधार रेखा",
  medianLabel: "सामान्य भुगतान (बीच का मान)",
  rangeLabel: "हाल की सीमा",
  madLabel: "सामान्य उतार-चढ़ाव",
  ratioLabel: "सामान्य भुगतान का कितना गुना",
  indicatorsHeading: "विचलन संकेतक",
  featuresHeading: "जाँची गई व्यवहार विशेषताएँ",
  syntheticNote:
    "यह केवल सिंथेटिक ग्राहक इतिहास का प्रदर्शन है। भविष्य में Paytm एकीकरण अधिकृत लेन-देन इतिहास से व्यक्तिगत सुरक्षा दे सकता है।",
  homeCardTitle: "व्यक्तिगत भुगतान विचलन पहचान",
  homeCardBody:
    "देखें कि जब बिल में कोई अंतर न हो, तब भी कवच ₹480–₹550 के इतिहास के मुकाबले ₹12,000 के असामान्य बिजली भुगतान को कैसे चिह्नित करता है।",
  homeCardAction: "व्यक्तिगत विचलन डेमो देखें",
  simulatorTitle: "व्यक्तिगत भुगतान विचलन जाँच",
  simulatorLead:
    "देखें कि कवच सिंथेटिक ग्राहक के सामान्य पैटर्न से बहुत अलग भुगतान को कैसे दिखाता है।",
  simulatorRun: "व्यवहार विचलन जाँचें",
  simulatorRunning: "पैटर्न जाँचा जा रहा है…",
  simulatorAmountLabel: "भुगतान राशि (INR)",
  simulatorMerchantLabel: "प्राप्तकर्ता",
  simulatorLoadScenario: "₹12,000 बिजली बिल परिदृश्य पर रीसेट करें",
  simulatorSimulatedRequest: "अनुरोधित बिल और दर्ज भुगतान दोनों Sunrise Power Ltd को ₹12,000 हैं (कोई राशि अंतर नहीं)।",
};

export const ANOMALY_COPY: Record<Language, AnomalyCopy> = { en, hi };
