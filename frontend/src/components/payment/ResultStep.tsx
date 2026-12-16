"use client";

import { useState } from "react";
import { AlertCircleIcon, AlertTriangleIcon, CheckIcon, HelpCircleIcon, SpeakerIcon } from "@/components/Icons";
import { Amount } from "@/components/ui/Amount";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import { formatMoneyDisplay, normalizeInrInput, type MoneyInputReason } from "@/lib/money";
import type { AssessmentResponse, ConfirmationRequest, Language, Outcome } from "@/lib/types";

interface ResultStepProps {
  copy: Copy;
  language: Language;
  assessment: AssessmentResponse;
  busy: boolean;
  /** True after the customer chose "Proceed to demo payment" on a no-mismatch result. */
  demoFinished: boolean;
  onFinishDemo: () => void;
  onStartAnother: () => void;
  onReviewDetails: () => void;
  onUseRequestedAmount: (amount: string) => void;
  onCancel: () => void;
  /** Called with a ready request body. Amount text has already passed the strict parser. */
  onConfirm: (body: ConfirmationRequest) => void;
  onListen: (text: string) => void;
}

type Tone = "critical" | "warning" | "info" | "neutral";

const TONE: Record<Outcome, Tone> = {
  strong_warning: "critical",
  review_required: "warning",
  confirmation_required: "info",
  no_detected_mismatch: "neutral",
  insufficient_information: "neutral",
};

function OutcomeIcon({ outcome }: { outcome: Outcome }) {
  if (outcome === "strong_warning") return <AlertTriangleIcon aria-hidden="true" />;
  if (outcome === "confirmation_required") return <HelpCircleIcon aria-hidden="true" />;
  if (outcome === "no_detected_mismatch") return <CheckIcon aria-hidden="true" />;
  return <AlertCircleIcon aria-hidden="true" />;
}

/**
 * The assessment result. The backend decides the outcome, the amounts and the explanation. This component only
 * presents them. The headline and explanation are the backend's own words whenever they are in the language the
 * customer is reading. Otherwise a short fallback built from the same backend figures is shown.
 */
export function ResultStep({
  copy,
  language,
  assessment,
  busy,
  demoFinished,
  onFinishDemo,
  onStartAnother,
  onReviewDetails,
  onUseRequestedAmount,
  onCancel,
  onConfirm,
  onListen,
}: ResultStepProps) {
  const t = copy.result;
  const [selectedCandidate, setSelectedCandidate] = useState("");
  const [correction, setCorrection] = useState("");
  const [correctionProblem, setCorrectionProblem] = useState<MoneyInputReason | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);

  const { outcome, amounts, recipient, warning } = assessment;
  const comparison = amounts.comparison;
  const expected = amounts.expected;
  const proposed = amounts.proposed;
  const tone = TONE[outcome];
  const recipientMismatch = recipient.status === "mismatch";
  const needsConfirmation = outcome === "confirmation_required";
  const backendWordsUsable = warning.language === language;

  const fallbackSummary = [
    comparison && !comparison.exact_match
      ? t.amountDifference(formatMoneyDisplay(comparison.difference, "INR"))
      : "",
    recipientMismatch ? t.recipientMismatch : "",
    !comparison ? t.notCompared : "",
  ]
    .filter(Boolean)
    .join(" ");

  const headline = backendWordsUsable ? warning.headline : t.fallbackHeadline[outcome];
  const explanation = backendWordsUsable ? warning.body : fallbackSummary;
  const limitationNotes = backendWordsUsable ? warning.limitation_notes : [];

  function submitConfirmation() {
    if (correction.trim()) {
      const parsed = normalizeInrInput(correction);
      if (!parsed.ok) {
        setCorrectionProblem(parsed.reason);
        return;
      }
      setCorrectionProblem(null);
      onConfirm({ action: "correct", amount: parsed.normalized, currency: "INR" });
      return;
    }
    if (selectedCandidate) {
      setCorrectionProblem(null);
      onConfirm({ action: "confirm", candidate_id: selectedCandidate });
      return;
    }
    setCorrectionProblem("empty");
  }

  // A result with no mismatch is shown as a calm completion step.
  if (outcome === "no_detected_mismatch") {
    return (
      <section className="k-panel k-result k-result--neutral" aria-labelledby="result-heading">
        <div className="k-result__head">
          <span className="k-result__icon">
            <OutcomeIcon outcome={outcome} />
          </span>
          <div>
            <span className="k-chip k-chip--neutral">{t.badge[outcome]}</span>
            <h1 id="result-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
              {demoFinished ? t.finished : headline}
            </h1>
          </div>
        </div>
        <p>{explanation}</p>

        <div className="k-figure">
          <span className="k-label">{t.enteredAmount}</span>
          <Amount amount={proposed.amount} currency={proposed.currency} size="xl" />
          <strong className="k-figure__sub">
            {recipient.proposed?.display_name ?? ""}
          </strong>
        </div>
        <p className="k-muted">{t.noMismatchNote}</p>

        <div className="k-actions">
          {demoFinished ? (
            <Button variant="primary" size="lg" block onClick={onStartAnother}>
              {t.startAnother}
            </Button>
          ) : (
            <>
              <Button variant="primary" size="lg" block onClick={onFinishDemo}>
                {t.proceed}
              </Button>
              <Button variant="secondary" block disabled={busy} onClick={onReviewDetails}>
                {t.reviewDetails}
              </Button>
              <Button variant="tertiary" block disabled={busy} onClick={onCancel}>
                {t.cancel}
              </Button>
            </>
          )}
        </div>
      </section>
    );
  }

  return (
    <section
      className={`k-panel k-result k-result--${tone}`}
      aria-labelledby="result-heading"
      role={outcome === "strong_warning" ? "alert" : undefined}
    >
      <div className="k-result__head">
        <span className="k-result__icon">
          <OutcomeIcon outcome={outcome} />
        </span>
        <div>
          <span className={`k-chip k-chip--${tone}`}>{t.badge[outcome]}</span>
          <h1 id="result-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
            {headline}
          </h1>
        </div>
      </div>
      {explanation ? <p className="k-result__explanation">{explanation}</p> : null}

      <div className="k-compare">
        <div className="k-compare__cell">
          <span className="k-label">{t.requestedAmount}</span>
          {expected ? (
            <>
              <Amount amount={expected.amount} currency={expected.currency} size="lg" />
              <span className="k-hint">
                {t.source[expected.source]}
                {expected.source === "customer_corrected" && expected.original_extracted_amount
                  ? ` · ${t.originalReading(formatMoneyDisplay(expected.original_extracted_amount, expected.currency))}`
                  : ""}
              </span>
            </>
          ) : (
            <span className="k-amount k-amount--lg k-amount--muted">{t.unknownAmount}</span>
          )}
        </div>
        <div className="k-compare__cell">
          <span className="k-label">{t.enteredAmount}</span>
          <Amount amount={proposed.amount} currency={proposed.currency} size="lg" tone={tone === "critical" ? "critical" : "default"} />
        </div>
      </div>

      {comparison && !comparison.exact_match ? (
        <div className={`k-difference k-difference--${tone}`}>
          <span className="k-label">{comparison.direction === "over" ? t.differenceOver : t.differenceUnder}</span>
          <Amount amount={comparison.difference} currency="INR" size="xl" tone={tone === "critical" ? "critical" : "default"} />
        </div>
      ) : null}

      {recipientMismatch ? (
        <dl className="k-facts k-facts--alert">
          <div>
            <dt>{t.requestedRecipient}</dt>
            <dd>{recipient.expected?.display_name ?? copy.analysis.unknown}</dd>
          </div>
          <div>
            <dt>{t.enteredRecipient}</dt>
            <dd>{recipient.proposed?.display_name ?? copy.analysis.unknown}</dd>
          </div>
        </dl>
      ) : null}

      {needsConfirmation ? (
        <fieldset className="k-confirm" disabled={busy}>
          <legend className="k-h3">{t.confirmHeading}</legend>
          <div className="k-options">
            {assessment.confirmation.candidates.map((candidate) => (
              <label key={candidate.candidate_id} className="k-option">
                <input
                  type="radio"
                  name="candidate"
                  value={candidate.candidate_id}
                  checked={selectedCandidate === candidate.candidate_id && !correction}
                  onChange={() => {
                    setSelectedCandidate(candidate.candidate_id);
                    setCorrection("");
                    setCorrectionProblem(null);
                  }}
                />
                <Amount amount={candidate.amount} currency={candidate.currency} size="md" />
              </label>
            ))}
          </div>
          <div className="k-field">
            <label htmlFor="correction-input" className="k-label">
              {t.correctLabel}
            </label>
            <input
              id="correction-input"
              className="k-input k-input--money"
              type="text"
              inputMode="decimal"
              autoComplete="off"
              value={correction}
              aria-invalid={correctionProblem ? true : undefined}
              aria-describedby={correctionProblem ? "correction-error" : undefined}
              onChange={(event) => {
                setCorrection(event.target.value);
                setSelectedCandidate("");
                setCorrectionProblem(null);
              }}
            />
            {correctionProblem ? (
              <p id="correction-error" className="k-field__error" role="alert">
                {correctionProblem === "empty" && !correction.trim() ? copy.errors.choose : copy.errors.amount[correctionProblem]}
              </p>
            ) : null}
          </div>
          <Button variant="primary" size="lg" block loading={busy} onClick={submitConfirmation}>
            {busy ? t.confirming : t.confirmAndCheck}
          </Button>
        </fieldset>
      ) : (
        <div className="k-actions">
          {expected && comparison?.direction === "over" ? (
            <Button variant="primary" size="lg" block disabled={busy} onClick={() => onUseRequestedAmount(expected.amount)}>
              {t.useRequested}
            </Button>
          ) : null}
          <Button variant="secondary" block disabled={busy} onClick={onReviewDetails}>
            {t.reviewDetails}
          </Button>
        </div>
      )}

      <div className="k-actions k-actions--row">
        <Button variant="tertiary" icon={<SpeakerIcon />} onClick={() => onListen(`${headline}. ${explanation || t.spokenFallback}`)}>
          {t.listen}
        </Button>
        <Button variant="tertiary" disabled={busy} onClick={onCancel}>
          {t.cancel}
        </Button>
      </div>

      <div className="k-details">
        <button
          type="button"
          className="k-details__toggle"
          aria-expanded={detailsOpen}
          aria-controls="result-details"
          onClick={() => setDetailsOpen((open) => !open)}
        >
          {detailsOpen ? t.whyHide : t.whyShow}
        </button>
        {detailsOpen ? (
          <div id="result-details" className="k-details__body">
            {limitationNotes.map((note) => (
              <p key={note.code}>{note.text}</p>
            ))}
            <p>{t.limitations}</p>
            <p>{t.noProof}</p>
          </div>
        ) : null}
      </div>
    </section>
  );
}
