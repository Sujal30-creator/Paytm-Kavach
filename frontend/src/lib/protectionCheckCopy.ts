import type { Language } from "./types";

interface ProtectionCheckCopy {
  checkoutActionLegend: string;
  checkoutActionLead: string;
  actionOptions: {
    pay_debit: { title: string; hint: string };
    approve_collect_debit: { title: string; hint: string };
    check_only: { title: string; hint: string };
  };
  impersonation: {
    kicker: string;
    expectedLabel: string;
    selectedLabel: string;
    referenceFallback: string;
    techniquesLabel: string;
    editsLabel: (edits: number) => string;
    verifyNote: string;
    techniqueLabels: Record<string, string>;
  };
  intent: {
    kicker: string;
    expectedActionLabel: string;
    proposedActionLabel: string;
    detectedIntentLabel: string;
    mismatchBadge: string;
    consistentBadge: string;
    uncertainBadge: string;
    intentNames: Record<string, string>;
  };
  simulator: {
    tabAnomaly: string;
    tabImpersonation: string;
    tabIntent: string;
    impersonationTitle: string;
    impersonationLead: string;
    expectedRecipientLabel: string;
    selectedRecipientLabel: string;
    runImpersonationCheck: string;
    presetsLabel: string;
    intentTitle: string;
    intentLead: string;
    messageTextLabel: string;
    amountLabel: string;
    simulatedActionLabel: string;
    runIntentCheck: string;
  };
}

export const PROTECTION_CHECK_COPY: Record<Language, ProtectionCheckCopy> = {
  en: {
    checkoutActionLegend: "Simulated payment action",
    checkoutActionLead:
      "Select what this simulated flow asks you to authorise so Kavach can check whether it matches what you expect.",
    actionOptions: {
      pay_debit: {
        title: "Pay / send money now",
        hint: "Outgoing debit from your account (e.g. entering UPI PIN or scanning a payment QR).",
      },
      approve_collect_debit: {
        title: "Approve collect request / enter UPI PIN",
        hint: "Approving a collect request authorises an outgoing debit from your account.",
      },
      check_only: {
        title: "Check details only (no payment action selected)",
        hint: "Does not specify whether money would leave your account.",
      },
    },
    impersonation: {
      kicker: "Recipient spelling check",
      expectedLabel: "Expected recipient",
      selectedLabel: "Selected recipient",
      referenceFallback: "Known directory name",
      techniquesLabel: "Similarity signals",
      editsLabel: (edits: number) => `${edits} character edit${edits === 1 ? "" : "s"} apart`,
      verifyNote: "Presented as a reason to double-check spelling and handle, not proof of impersonation.",
      techniqueLabels: {
        unicode_confusable: "Visually confusable letters or digits (homoglyphs / lookalikes)",
        levenshtein_close: "Small character edit distance",
        jaro_winkler_similar: "High Jaro-Winkler string similarity",
        char_ngram_similar: "High character n-gram overlap",
      },
    },
    intent: {
      kicker: "Money direction & collect-request check",
      expectedActionLabel: "Expected action",
      proposedActionLabel: "Proposed action",
      detectedIntentLabel: "Detected message intent",
      mismatchBadge: "Intent mismatch",
      consistentBadge: "Direction consistent",
      uncertainBadge: "Review direction",
      intentNames: {
        PAY: "Pay / settle bill",
        RECEIVE: "Receive money",
        REFUND: "Receive refund",
        CASHBACK: "Receive cashback / reward",
        COLLECT: "Collect request",
        VERIFY: "Verify details",
        UNKNOWN: "Unclear intent",
      },
    },
    simulator: {
      tabAnomaly: "Personalised anomaly",
      tabImpersonation: "Lookalike recipient",
      tabIntent: "Collect-request & intent",
      impersonationTitle: "Recipient Impersonation & Lookalike Detection",
      impersonationLead:
        "Detects visually similar spellings, homoglyphs (such as I vs l or Cyrillic/digit lookalikes), and near-matches against expected recipients or the synthetic merchant directory.",
      expectedRecipientLabel: "Expected recipient / merchant",
      selectedRecipientLabel: "Selected recipient or handle to check",
      runImpersonationCheck: "Check for lookalike recipient",
      presetsLabel: "Try PDF benchmark examples",
      intentTitle: "Payment Intent & Collect-Request Detection",
      intentLead:
        "Detects mismatches when a message promises incoming money (such as a refund or marketplace sale) while the simulated action would authorise an outgoing debit.",
      messageTextLabel: "Incoming message or claim",
      amountLabel: "Amount (INR)",
      simulatedActionLabel: "Simulated payment action",
      runIntentCheck: "Check payment intent direction",
    },
  },
  hi: {
    checkoutActionLegend: "सिम्युलेटेड भुगतान कार्रवाई",
    checkoutActionLead:
      "चुनें कि यह सिम्युलेटेड प्रक्रिया आपसे क्या स्वीकृत करने को कह रही है ताकि कवच जाँच सके कि यह आपकी अपेक्षा से मेल खाती है या नहीं।",
    actionOptions: {
      pay_debit: {
        title: "अभी भुगतान / पैसे भेजें",
        hint: "आपके खाते से पैसे कटने वाली निकासी (जैसे UPI पिन डालना या पेमेंट QR स्कैन करना)।",
      },
      approve_collect_debit: {
        title: "कलेक्ट अनुरोध स्वीकार करें / UPI पिन डालें",
        hint: "कलेक्ट अनुरोध स्वीकार करने से आपके खाते से पैसे बाहर जाने की अनुमति मिलती है।",
      },
      check_only: {
        title: "केवल विवरण जाँचें (कोई भुगतान कार्रवाई नहीं चुनी गई)",
        hint: "इससे यह स्पष्ट नहीं होता कि खाते से पैसे कटेंगे या नहीं।",
      },
    },
    impersonation: {
      kicker: "प्राप्तकर्ता वर्तनी जाँच",
      expectedLabel: "अपेक्षित प्राप्तकर्ता",
      selectedLabel: "चयनित प्राप्तकर्ता",
      referenceFallback: "परिचित निर्देशिका नाम",
      techniquesLabel: "समानता संकेत",
      editsLabel: (edits: number) => `${edits} अक्षर का अंतर`,
      verifyNote: "यह वर्तनी और हैंडल जांचने का संकेत है, न कि नकल का अंतिम प्रमाण।",
      techniqueLabels: {
        unicode_confusable: "दिखने में समान अक्षर या अंक (होमोग्लिफ़ / लुकअलाइक)",
        levenshtein_close: "कम अक्षर-परिवर्तन दूरी",
        jaro_winkler_similar: "उच्च Jaro-Winkler समानता",
        char_ngram_similar: "उच्च कैरेक्टर n-ग्राम ओवरलैप",
      },
    },
    intent: {
      kicker: "धन दिशा और कलेक्ट-अनुरोध जाँच",
      expectedActionLabel: "अपेक्षित कार्रवाई",
      proposedActionLabel: "प्रस्तावित कार्रवाई",
      detectedIntentLabel: "पहचाना गया संदेश उद्देश्य",
      mismatchBadge: "उद्देश्य में अंतर",
      consistentBadge: "दिशा संगत",
      uncertainBadge: "दिशा की समीक्षा करें",
      intentNames: {
        PAY: "भुगतान / बिल जमा करें",
        RECEIVE: "पैसे प्राप्त करें",
        REFUND: "रिफंड प्राप्त करें",
        CASHBACK: "कैशबैक / पुरस्कार प्राप्त करें",
        COLLECT: "कलेक्ट अनुरोध",
        VERIFY: "विवरण जाँचें",
        UNKNOWN: "अस्पष्ट उद्देश्य",
      },
    },
    simulator: {
      tabAnomaly: "व्यक्तिगत विसंगति",
      tabImpersonation: "हमशक्ल प्राप्तकर्ता",
      tabIntent: "कलेक्ट-अनुरोध और उद्देश्य",
      impersonationTitle: "हमशक्ल प्राप्तकर्ता पहचान (Impersonation Detection)",
      impersonationLead:
        "अपेक्षित प्राप्तकर्ता या सिंथेटिक मर्चेंट निर्देशिका के मुकाबले दिखने में समान नाम, होमोग्लिफ़ (जैसे I बनाम l या 0 बनाम O) और नज़दीकी वर्तनी की पहचान करता है।",
      expectedRecipientLabel: "अपेक्षित प्राप्तकर्ता / मर्चेंट",
      selectedRecipientLabel: "जाँचने के लिए चयनित प्राप्तकर्ता या हैंडल",
      runImpersonationCheck: "हमशक्ल प्राप्तकर्ता जाँचें",
      presetsLabel: "उदाहरण आज़माएँ",
      intentTitle: "भुगतान उद्देश्य और कलेक्ट-अनुरोध जाँच",
      intentLead:
        "यदि संदेश पैसे आने (जैसे रिफंड या लैपटॉप बिक्री) का वादा करता है, लेकिन सिम्युलेटेड कार्रवाई आपके खाते से पैसे काटने वाली है, तो चेतावनी दिखाता है।",
      messageTextLabel: "प्राप्त संदेश या दावा",
      amountLabel: "राशि (INR)",
      simulatedActionLabel: "सिम्युलेटेड भुगतान कार्रवाई",
      runIntentCheck: "भुगतान उद्देश्य दिशा जाँचें",
    },
  },
};
