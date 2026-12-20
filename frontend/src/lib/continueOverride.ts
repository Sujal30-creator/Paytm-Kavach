import type { AssessmentView } from "./assessmentView";
import { formatMoneyDisplay } from "./money.ts";
import type { Language } from "./types";
import type { Finding, UnifiedView } from "./unifiedAssessmentView";

export type OverrideSeverity = "important" | "minor";

export type OverrideReasonCode =
  | "direction_conflict"
  | "lookalike_recipient"
  | "amount_unusual"
  | "recipient_mismatch"
  | "amount_difference"
  | "message_pressure"
  | "minor_review";

export interface ContinueOverrideEvent {
  event: "warning_override";
  reason: OverrideReasonCode;
  severity: OverrideSeverity;
  amount: string;
  currency: string;
  findings: string[];
  timestamp: string;
}

export interface ContinueOverridePrompt {
  reason: OverrideReasonCode;
  severity: OverrideSeverity;
  requiresAcknowledgement: boolean;
  title: string;
  description: string;
  extraNote: string | null;
  controlNote: string;
  checkboxLabel: string;
  goBackLabel: string;
  proceedLabel: string;
}

function ratioWord(ratio: string, language: Language): string {
  const num = Number(ratio);
  const formatted = Number.isFinite(num) ? Number(num.toFixed(2)).toString() : ratio;
  return language === "hi" ? `लगभग ${formatted} गुना` : `about ${formatted} times`;
}

function describeFinding(
  finding: Finding,
  view: AssessmentView,
  language: Language,
): { reason: OverrideReasonCode; description: string; checkboxLabel: string } {
  const proposed = formatMoneyDisplay(view.proposed.amount, view.proposed.currency);
  const isHi = language === "hi";

  switch (finding.kind) {
    case "unusual_amount": {
      const typical = finding.median
        ? formatMoneyDisplay(finding.median, finding.currency)
        : null;
      const ratioText =
        finding.ratio && typical ? `, ${ratioWord(finding.ratio, language)}` : "";
      if (isHi) {
        return {
          reason: "amount_unusual",
          description: typical
            ? `यह भुगतान ${proposed} का है, जो आपके सामान्य भुगतान ${typical} से ${ratioText ? ratioWord(finding.ratio!, "hi") + " " : ""}काफ़ी अलग है। कवच यह नहीं बता सकता कि यह गलती है या नहीं।`
            : `यह ${proposed} का भुगतान इस प्रोफ़ाइल के पिछले भुगतानों से अलग दिखता है। कवच यह नहीं बता सकता कि यह गलती है या नहीं।`,
          checkboxLabel: "मैंने बिल या बिलर के आधिकारिक ऐप की जाँच कर ली है और यह राशि सही है।",
        };
      }
      return {
        reason: "amount_unusual",
        description: typical
          ? `This payment is ${proposed}${ratioText} your typical ${typical}. Kavach can't tell whether it's a mistake.`
          : `This payment of ${proposed} differs from recent history for this profile. Kavach can't tell whether it's a mistake.`,
        checkboxLabel: "I've checked the bill or the biller's app, and this amount is correct.",
      };
    }

    case "lookalike_recipient": {
      const expected = finding.matchedReference ?? finding.expected ?? "";
      if (isHi) {
        return {
          reason: "lookalike_recipient",
          description: expected
            ? `चुना गया प्राप्तकर्ता "${finding.selected}" दिखने में "${expected}" जैसा है, पर दोनों एक नहीं हैं। कवच यह पुष्टि नहीं कर सकता कि पैसा किसे मिलेगा।`
            : `चुना गया प्राप्तकर्ता "${finding.selected}" किसी ज्ञात प्राप्तकर्ता जैसा दिखता है। कवच प्राप्तकर्ता की पहचान की पुष्टि नहीं कर सकता।`,
          checkboxLabel: "मैंने आधिकारिक ऐप या बिल से प्राप्तकर्ता का नाम और हैंडल खुद जाँच लिया है।",
        };
      }
      return {
        reason: "lookalike_recipient",
        description: expected
          ? `The selected recipient "${finding.selected}" looks similar to "${expected}" but is not the same. Kavach cannot confirm who receives this payment.`
          : `The selected recipient "${finding.selected}" looks similar to a known entry. Kavach cannot confirm who it belongs to.`,
        checkboxLabel: "I've checked the recipient name and UPI handle independently before continuing.",
      };
    }

    case "direction_conflict": {
      if (isHi) {
        return {
          reason: "direction_conflict",
          description: `आपकी उम्मीद "${finding.expectedLabel}" की थी, लेकिन चुनी गई कार्रवाई "${finding.proposedLabel}" आपके खाते से पैसे बाहर भेजेगी।`,
          checkboxLabel: "मैं समझता/समझती हूँ कि इस कार्रवाई से मेरे खाते से पैसे बाहर जाएँगे।",
        };
      }
      return {
        reason: "direction_conflict",
        description: `You expected "${finding.expectedLabel}", whereas the selected action ("${finding.proposedLabel}") would authorise an outgoing payment from your account.`,
        checkboxLabel: "I understand this action sends money out of my account, and I want to continue.",
      };
    }

    case "message_pressure": {
      if (isHi) {
        return {
          reason: "message_pressure",
          description: `संदेश में जल्दबाज़ी या दबाव डालने वाले शब्द हैं जो भुगतान धोखाधड़ी में इस्तेमाल होते हैं (${proposed})।`,
          checkboxLabel: "मैंने इस अनुरोध को आधिकारिक स्रोत से खुद जाँच लिया है।",
        };
      }
      return {
        reason: "message_pressure",
        description: `The message uses urgency or pressure wording often seen in payment scams for this ${proposed} payment.`,
        checkboxLabel: "I've checked this request through an official source and want to continue.",
      };
    }
  }
}

/**
 * Builds severity-scaled, neutral confirmation copy anchored to the specific concern on screen.
 * Important concerns require an explicit checkbox acknowledgement; minor review flags use a two-button confirm.
 */
export function buildContinueOverridePrompt(
  view: AssessmentView,
  unified: UnifiedView,
  language: Language,
): ContinueOverridePrompt {
  const isHi = language === "hi";
  const proposed = formatMoneyDisplay(view.proposed.amount, view.proposed.currency);
  const hasHighFinding = unified.findings.some((f) => f.level === "high");
  const isImportant = view.outcome === "strong_warning" || hasHighFinding;
  const severity: OverrideSeverity = isImportant ? "important" : "minor";

  const title = isHi ? "क्या इस भुगतान के साथ आगे बढ़ें?" : "Continue with this payment?";
  const goBackLabel = isHi ? "वापस जाएँ और जाँचें" : "Go back and check";
  const proceedLabel = isHi ? `${proposed} के साथ आगे बढ़ें` : `Continue with ${proposed}`;
  const controlNote = isHi
    ? "कवच आपको आपके भुगतान प्रवाह पर वापस ले जाएगा। नियंत्रण आपके पास ही रहेगा।"
    : "Kavach will take you back to your payment flow. You remain in control.";

  // Deterministic strong warning leads when primary is deterministic (e.g. amount diff or recipient conflict).
  if (unified.primary === "deterministic" && view.outcome === "strong_warning") {
    const recipientStrong = view.recipient.severity === "strong";
    if (recipientStrong && (view.focus === "recipient_conflict" || view.focus === "recipient_incomplete")) {
      return {
        reason: "recipient_mismatch",
        severity,
        requiresAcknowledgement: true,
        title,
        description: isHi
          ? `आपने जो प्राप्तकर्ता चुना है वह अनुरोध में बताए गए प्राप्तकर्ता से मेल नहीं खाता। यह भुगतान ${proposed} का है।`
          : `The recipient you entered does not match the recipient named in the request for this ${proposed} payment.`,
        extraNote: null,
        controlNote,
        checkboxLabel: isHi
          ? "मैंने प्राप्तकर्ता का नाम और UPI हैंडल आधिकारिक स्रोत से जाँच लिया है।"
          : "I've checked the recipient name and UPI handle independently, and want to continue.",
        goBackLabel,
        proceedLabel,
      };
    }

    if (view.difference && view.baseline) {
      const expectedAmt = formatMoneyDisplay(view.baseline.amount, view.baseline.currency);
      const diffAmt = formatMoneyDisplay(view.difference.amount, view.proposed.currency);
      const directionWord =
        view.difference.direction === "over"
          ? isHi
            ? "अधिक"
            : "more than"
          : isHi
            ? "कम"
            : "less than";
      return {
        reason: "amount_difference",
        severity,
        requiresAcknowledgement: true,
        title,
        description: isHi
          ? `यह भुगतान ${proposed} का है — जो अनुरोध की राशि ${expectedAmt} से ${diffAmt} ${directionWord} है।`
          : `This payment is ${proposed}, which is ${diffAmt} ${directionWord} the ${expectedAmt} in the request.`,
        extraNote:
          hasHighFinding && unified.findings[0]
            ? describeFinding(unified.findings[0], view, language).description
            : null,
        controlNote,
        checkboxLabel: isHi
          ? "मैंने बिल या बिलर के आधिकारिक ऐप की जाँच कर ली है और यह राशि सही है।"
          : "I've checked the bill or the biller's app, and this amount is correct.",
        goBackLabel,
        proceedLabel,
      };
    }
  }

  const leadFinding = unified.lead ?? unified.findings[0] ?? null;
  if (leadFinding) {
    const described = describeFinding(leadFinding, view, language);
    const secondFinding = unified.findings[1] ?? null;
    return {
      reason: isImportant ? described.reason : "minor_review",
      severity,
      requiresAcknowledgement: isImportant,
      title,
      description: described.description,
      extraNote: secondFinding
        ? describeFinding(secondFinding, view, language).description
        : null,
      controlNote,
      checkboxLabel: described.checkboxLabel,
      goBackLabel,
      proceedLabel,
    };
  }

  // Fallback for minor deterministic confirmation / review cases without extra ML findings.
  return {
    reason:
      view.recipient.severity === "strong" || view.recipient.severity === "review"
        ? "recipient_mismatch"
        : "minor_review",
    severity,
    requiresAcknowledgement: isImportant,
    title,
    description: isHi
      ? `यह भुगतान ${proposed} का है। आगे बढ़ने से पहले जाँच लें कि राशि और प्राप्तकर्ता दोनों सही हैं।`
      : `This payment is ${proposed}. Review that the amount and recipient match what you intend before continuing.`,
    extraNote: null,
    controlNote,
    checkboxLabel: isHi
      ? "मैंने बिल या बिलर के ऐप की जाँच कर ली है और विवरण सही हैं।"
      : "I've checked the bill or the biller's app, and these details are correct.",
    goBackLabel,
    proceedLabel,
  };
}

export function createOverrideEvent(
  prompt: ContinueOverridePrompt,
  view: AssessmentView,
  unified: UnifiedView,
): ContinueOverrideEvent {
  return {
    event: "warning_override",
    reason: prompt.reason,
    severity: prompt.severity,
    amount: view.proposed.amount,
    currency: view.proposed.currency,
    findings: unified.findings.map((f) => `${f.kind}:${f.level}`),
    timestamp: new Date().toISOString(),
  };
}
