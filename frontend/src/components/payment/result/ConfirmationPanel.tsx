"use client";
import { useId, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Amount } from "@/components/ui/Amount";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import type { AssessmentView } from "@/lib/assessmentView";
import { formatMoneyDisplay, normalizeInrInput, type MoneyInputReason } from "@/lib/money";
import type { ConfirmationRequest } from "@/lib/types";
import { AmountField } from "../checkout/AmountField";

interface ConfirmationPanelProps {
  copy: Copy;
  view: AssessmentView;
  fromImage: boolean;
  /** The customer's screenshot, still in memory, so they can compare the reading with the original. */
  screenshotUrl: string | null;
  proposedRecipientName: string | null;
  busy: boolean;
  staleNotice: boolean;
  /** The backend's explanation. Shown after the specific reason so the two do not compete. */
  backendBody: string;
  backendLanguage: string;
  /** Called with a ready request body. A typed amount has already passed the strict parser. */
  onConfirm: (body: ConfirmationRequest) => void;
  onBack: () => void;
}

type Choice = { kind: "candidate"; id: string } | { kind: "correct" } | null;

/**
 * The customer tells Kavach which amount they were asked to pay. The choices are the backend's own candidates, with
 * the backend's identifiers. Nothing is preselected. "Confirm" and "correct" are separate choices: a correction keeps
 * the original reading visible later. No difference is shown here, because nothing has been compared yet.
 */
export function ConfirmationPanel({
  copy,
  view,
  fromImage,
  screenshotUrl,
  proposedRecipientName,
  busy,
  staleNotice,
  backendBody,
  backendLanguage,
  onConfirm,
  onBack,
}: ConfirmationPanelProps) {
  const t = copy.result.confirm;
  const groupName = useId();
  const [choice, setChoice] = useState<Choice>(null);
  const [correction, setCorrection] = useState("");
  const [correctionProblem, setCorrectionProblem] = useState<MoneyInputReason | null>(null);
  const [missingChoice, setMissingChoice] = useState(false);
  const [showScreenshot, setShowScreenshot] = useState(false);
  const candidates = view.confirmation.candidates;
  const reason = view.confirmation.reason;
  const single = candidates.length === 1 ? candidates[0] : null;
  const reasonText =
    reason === "image_amount"
      ? t.reason.image_amount(single ? formatMoneyDisplay(single.amount, single.currency) : null)
      : reason
        ? t.reason[reason]
        : t.reason.fallback;

  function submit() {
    if (!choice) {
      setMissingChoice(true);
      return;
    }
    setMissingChoice(false);
    if (choice.kind === "candidate") {
      onConfirm({ action: "confirm", candidate_id: choice.id });
      return;
    }
    const parsed = normalizeInrInput(correction);
    if (!parsed.ok) {
      setCorrectionProblem(parsed.reason);
      return;
    }
    setCorrectionProblem(null);
    onConfirm({ action: "correct", amount: parsed.normalized, currency: "INR" });
  }

  const candidateSource = (source: string) =>
    source === "ai_extracted" && fromImage
      ? t.candidateSource.image
      : (t.candidateSource as Record<string, string>)[source] ?? t.candidateSource.ai_extracted;

  return (
    <div className="k-confirmpanel">
      {staleNotice ? <Alert tone="warning">{t.staleNotice}</Alert> : null}
      <p className="k-confirmpanel__reason">{reasonText}</p>
      <p className="k-hint">{t.noComparisonYet}</p>
      <p className="k-muted" lang={backendLanguage}>
        {backendBody}
      </p>
      <dl className="k-confirmpanel__payment">
        <div>
          <dt>{t.yourPayment}</dt>
          <dd>
            <Amount amount={view.proposed.amount} currency={view.proposed.currency} size="md" />
            {proposedRecipientName ? <span className="k-hint"> · {proposedRecipientName}</span> : null}
          </dd>
        </div>
      </dl>
      {screenshotUrl ? (
        <div className="k-confirmpanel__shot">
          <Button variant="secondary" aria-expanded={showScreenshot} onClick={() => setShowScreenshot((open) => !open)}>
            {showScreenshot ? t.hideScreenshot : t.viewScreenshot}
          </Button>
          {showScreenshot ? (
            <div className="k-preview-card__frame">
              {/* A local blob: URL that never leaves the browser. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={screenshotUrl} alt={t.screenshotAlt} className="k-preview-card__image" />
            </div>
          ) : null}
        </div>
      ) : null}
      <form
        className="k-stack"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <fieldset className="k-confirm" disabled={busy} aria-describedby={missingChoice ? `${groupName}-error` : undefined}>
          <legend className="k-h3">{t.choicesLegend}</legend>
          <div className="k-choicelist">
            {candidates.map((candidate) => {
              const selected = choice?.kind === "candidate" && choice.id === candidate.candidate_id;
              return (
                <label key={candidate.candidate_id} className={`k-pick${selected ? " is-selected" : ""}`}>
                  <input
                    type="radio"
                    name={groupName}
                    value={candidate.candidate_id}
                    checked={selected}
                    onChange={() => {
                      setChoice({ kind: "candidate", id: candidate.candidate_id });
                      setMissingChoice(false);
                      setCorrectionProblem(null);
                    }}
                  />
                  <span className="k-pick__text">
                    <Amount amount={candidate.amount} currency={candidate.currency} size="md" />
                    <small>
                      {(copy.analysis.breakdown.roles as Record<string, string>)[candidate.role] ??
                        copy.analysis.breakdown.roles.other}{" "}
                      · {candidateSource(candidate.source)}
                    </small>
                  </span>
                </label>
              );
            })}
            <label className={`k-pick${choice?.kind === "correct" ? " is-selected" : ""}`}>
              <input
                type="radio"
                name={groupName}
                value="correct"
                checked={choice?.kind === "correct"}
                onChange={() => {
                  setChoice({ kind: "correct" });
                  setMissingChoice(false);
                }}
              />
              <span className="k-pick__text">
                <strong>{t.correctOption}</strong>
              </span>
            </label>
          </div>
          {choice?.kind === "correct" ? (
            <AmountField
              copy={copy}
              id="correction-input"
              label={t.correctLabel}
              hint={t.correctHint}
              value={correction}
              onChange={(value) => {
                setCorrection(value);
                setCorrectionProblem(null);
              }}
              problem={correctionProblem}
              disabled={busy}
            />
          ) : null}
          {missingChoice ? (
            <p id={`${groupName}-error`} className="k-field__error" role="alert">
              {t.chooseFirst}
            </p>
          ) : null}
        </fieldset>
        <p className="k-hint">{t.confirmNote}</p>
        <div className="k-actions">
          <Button type="submit" variant="primary" size="lg" block loading={busy}>
            {busy ? t.submitting : t.submit}
          </Button>
          <Button variant="secondary" block disabled={busy} onClick={onBack}>
            {t.back}
          </Button>
        </div>
      </form>
    </div>
  );
}
