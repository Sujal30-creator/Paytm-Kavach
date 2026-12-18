import { AlertTriangleIcon } from "@/components/Icons";
import { PROTECTION_CHECK_COPY } from "@/lib/protectionCheckCopy";
import type { IntentCheckResponse } from "@/lib/protectionCheckTypes";
import type { Language } from "@/lib/types";

interface IntentMismatchPanelProps {
  language: Language;
  result: IntentCheckResponse;
}

/**
 * Renders Feature 5 ("You expected to receive money") with side-by-side Expected action vs
 * Proposed action comparison. Claims an action is a debit only when explicitly established.
 */
export function IntentMismatchPanel({ language, result }: IntentMismatchPanelProps) {
  const t = PROTECTION_CHECK_COPY[language].intent;
  const isMismatch = result.intent_mismatch === "mismatch";
  const badgeText =
    result.intent_mismatch === "mismatch"
      ? t.mismatchBadge
      : result.intent_mismatch === "consistent"
        ? t.consistentBadge
        : t.uncertainBadge;

  const badgeTone =
    result.intent_mismatch === "mismatch"
      ? "k-chip--critical"
      : result.intent_mismatch === "consistent"
        ? "k-chip--neutral"
        : "k-chip--warning";

  return (
    <section
      className={`k-intent-panel ${isMismatch ? "is-alert" : "is-calm"}`}
      aria-live={isMismatch ? "polite" : "off"}
    >
      <div className="k-intent-panel__head">
        <div>
          <p className="k-scam-panel__kicker">{t.kicker}</p>
          <h3 className="k-intent-panel__title">
            {isMismatch ? <AlertTriangleIcon width={18} height={18} /> : null}
            <span>{result.headline}</span>
          </h3>
        </div>
        <span className={`k-chip ${badgeTone}`}>{badgeText}</span>
      </div>

      <p className="k-intent-panel__body">{result.body}</p>

      <div className="k-intent-table" role="region" aria-label={t.kicker}>
        <div className="k-intent-table__cell">
          <span className="k-label">{t.expectedActionLabel}</span>
          <strong className="k-intent-table__value">{result.expected_action_label}</strong>
        </div>
        <div className={`k-intent-table__cell ${isMismatch ? "is-debit-alert" : ""}`}>
          <span className="k-label">{t.proposedActionLabel}</span>
          <strong className="k-intent-table__value">{result.proposed_action_label}</strong>
        </div>
      </div>

      <p className="k-hint">
        {t.detectedIntentLabel}: {t.intentNames[result.detected_intent] ?? result.detected_intent}
      </p>
      <p className="k-intent-panel__guidance">{result.guidance}</p>
    </section>
  );
}
