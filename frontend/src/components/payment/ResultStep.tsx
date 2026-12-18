"use client";
import { AlertCircleIcon, AlertTriangleIcon, CheckIcon, HelpCircleIcon, SpeakerIcon, StopIcon } from "@/components/Icons";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import { buildAssessmentView, type AssessmentView } from "@/lib/assessmentView";
import { INCIDENT_COPY } from "@/lib/incidentCopy";
import { formatMoneyDisplay } from "@/lib/money";
import type { PaymentAnomalyResponse } from "@/lib/anomalyTypes";
import type { ImpersonationCheckResponse, IntentCheckResponse } from "@/lib/protectionCheckTypes";
import type { AssessmentResponse, ConfirmationRequest, Language } from "@/lib/types";
import { UNIFIED_COPY } from "@/lib/unifiedCopy";
import {
  buildUnifiedView,
  type CheckResult,
  type Finding,
  type MessageChecks,
  type UnifiedView,
} from "@/lib/unifiedAssessmentView";
import { AmountComparison } from "./result/AmountComparison";
import { ConfirmationPanel } from "./result/ConfirmationPanel";
import { RecipientComparison } from "./result/RecipientComparison";
import { CheckStatusList, UnifiedFindings, findingTitle } from "./result/UnifiedFindings";
import { RelatedAmountNote } from "./result/RelatedAmountNote";
import { OtherReasons, WhyDetails } from "./result/ResultReasons";

interface ResultStepProps {
  copy: Copy;
  language: Language;
  assessment: AssessmentResponse;
  /** The optional local checks with their execution state. Advisory only: they never change the assessment. */
  checks?: ResultChecks;
  fromImage: boolean;
  typedHandle: string | null;
  screenshotUrl: string | null;
  busy: boolean;
  staleNotice: boolean;
  demoFinished: boolean;
  speaking: boolean;
  onListen: () => void;
  onStopListening: () => void;
  onEditAmount: () => void;
  onReviewRecipient: () => void;
  onUseBaseline: (amount: string) => void;
  onBackToRequest: () => void;
  onCancel: () => void;
  onFinishDemo: () => void;
  onCheckAnother: () => void;
  onConfirm: (body: ConfirmationRequest) => void;
  onBackToPayment: () => void;
  onCheckAgainInLanguage: () => void;
  /** Opens guided help linked to this check. It does not assume that any payment was made. */
  onGetHelp?: () => void;
}

export interface ResultChecks {
  message: CheckResult<MessageChecks>;
  anomaly: CheckResult<PaymentAnomalyResponse>;
  impersonation: CheckResult<ImpersonationCheckResponse>;
  intent: CheckResult<IntentCheckResponse>;
}

const NOT_RUN: ResultChecks = {
  message: { status: "not_applicable", data: null },
  anomaly: { status: "not_applicable", data: null },
  impersonation: { status: "not_applicable", data: null },
  intent: { status: "not_applicable", data: null },
};

/** The one-line reason under a finding-led headline, from the finding's own data. */
export function leadReason(finding: Finding, language: Language): string {
  const t = UNIFIED_COPY[language].leadReason;
  switch (finding.kind) {
    case "direction_conflict":
      return t.direction_conflict(finding.expectedLabel, finding.proposedLabel);
    case "lookalike_recipient":
      return t.lookalike_recipient(finding.selected, finding.matchedReference ?? finding.expected ?? "");
    case "unusual_amount":
      return finding.median
        ? t.unusual_amount(
            formatMoneyDisplay(finding.median, finding.currency),
            formatMoneyDisplay(finding.proposed, finding.currency),
          )
        : UNIFIED_COPY[language].titles.unusual_amount;
    case "message_pressure":
      return t.message_pressure;
  }
}

/** The headline. Built from the backend's own figures and codes, in the language on screen. */
export function resultHeadline(copy: Copy, view: AssessmentView, backendHeadline: string): string {
  const t = copy.result.headline;
  const money = (amount: string) => formatMoneyDisplay(amount, view.proposed.currency);
  switch (view.focus) {
    case "overpayment":
      return view.difference ? t.overpayment(money(view.difference.amount)) : t.other;
    case "underpayment":
      return view.difference ? t.underpayment(money(view.difference.amount)) : t.other;
    case "amount_difference":
      if (!view.difference) return t.other;
      return view.difference.direction === "over"
        ? t.amountOver(money(view.difference.amount))
        : t.amountUnder(money(view.difference.amount));
    case "other":
      return view.backendTextMatches ? backendHeadline : t.other;
    default:
      return t[view.focus];
  }
}

function OutcomeIcon({ view }: { view: AssessmentView }) {
  if (view.outcome === "strong_warning") return <AlertTriangleIcon aria-hidden="true" />;
  if (view.outcome === "confirmation_required") return <HelpCircleIcon aria-hidden="true" />;
  if (view.outcome === "no_detected_mismatch") return <CheckIcon aria-hidden="true" />;
  return <AlertCircleIcon aria-hidden="true" />;
}

/**
 * Step 4: the assessment. Every figure, status and severity is the backend's. The screen orders them so that the
 * main problem is readable without opening anything: headline, the amount comparison, the recipient comparison,
 * any other important reason, then the actions. The full reasoning and the limitations are in "Why did Kavach show
 * this result?". There is no payment button: nothing is executed in this demonstration.
 */
export function ResultStep({
  copy,
  language,
  assessment,
  checks = NOT_RUN,
  fromImage,
  typedHandle,
  screenshotUrl,
  busy,
  staleNotice,
  demoFinished,
  speaking,
  onListen,
  onStopListening,
  onEditAmount,
  onReviewRecipient,
  onUseBaseline,
  onBackToRequest,
  onCancel,
  onFinishDemo,
  onCheckAnother,
  onConfirm,
  onBackToPayment,
  onCheckAgainInLanguage,
  onGetHelp,
}: ResultStepProps) {
  const t = copy.result;
  const u = UNIFIED_COPY[language];
  const view = buildAssessmentView(assessment, language);
  const { outcome, focus } = view;
  const unified: UnifiedView = buildUnifiedView({ view, ...checks });
  const tone = unified.tone;
  const findingLed = unified.primary !== "deterministic" && unified.lead !== null;
  const deterministicHeadline = resultHeadline(copy, view, assessment.warning.headline);
  const headline = findingLed
    ? unified.primary === "direction_conflict"
      ? u.directionHeadline
      : u.advisoryHeadline
    : deterministicHeadline;
  const warning = assessment.warning;
  const showComparison = outcome !== "confirmation_required" && outcome !== "insufficient_information";
  const recipientFirst = focus === "recipient_conflict";
  const recipientProminent = focus === "recipient_conflict" || focus === "combined" || focus === "recipient_incomplete";
  const showRecipient = outcome !== "insufficient_information";
  const actionCodes = new Set(view.actions.map((action) => action.code));
  const recipientNeedsReview =
    actionCodes.has("review_recipient") || view.recipient.severity === "strong" || view.recipient.severity === "review";
  const baseline = view.baseline;
  const useBaselineLabel =
    view.canUseBaseline && baseline && baseline.source !== "ai_extracted"
      ? copy.checkout.useAmount[baseline.source](formatMoneyDisplay(baseline.amount, baseline.currency))
      : null;
  const listenLabel =
    outcome === "no_detected_mismatch" || outcome === "insufficient_information" ? t.listenSummary : t.listen;

  const recipientPanel = showRecipient ? (
    <RecipientComparison copy={copy} view={view} typedHandle={typedHandle} prominent={recipientProminent} />
  ) : null;

  return (
    <section className={`k-panel k-result k-result--${tone}`} aria-labelledby="result-heading">
      <div className="k-result__head">
        <span className="k-result__icon">
          <OutcomeIcon view={view} />
        </span>
        <div className="k-result__titles">
          <span
            id="result-badge"
            className={`k-chip k-chip--${tone}`}
            role={outcome === "strong_warning" || findingLed ? "alert" : undefined}
          >
            {findingLed
              ? unified.primary === "direction_conflict"
                ? u.directionBadge
                : u.advisoryBadge
              : t.badge[outcome]}
          </span>
          <h1 id="result-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step" aria-describedby="result-badge">
            {demoFinished ? t.actions.finished : headline}
          </h1>
        </div>
      </div>
      {findingLed && unified.lead ? (
        <div className="k-result__lead">
          <p className="k-result__explanation">{leadReason(unified.lead, language)}</p>
          <p className="k-hint">{u.notAccusation}</p>
        </div>
      ) : null}
      {unified.alsoInSummary.length ? (
        <p className="k-result__also" data-also>
          <AlertTriangleIcon aria-hidden="true" /> <strong>{u.alsoReview}</strong>{" "}
          {unified.alsoInSummary.map((f) => findingTitle(f, language)).join(" · ")}
        </p>
      ) : null}
      {findingLed && outcome !== "confirmation_required" ? (
        <div className="k-result__deterministic">
          <h2 className="k-h4">
            {u.deterministicHeading}: <span className={`k-chip k-chip--${view.tone}`}>{t.badge[outcome]}</span>
          </h2>
          <p className="k-hint">{deterministicHeadline}</p>
          {unified.comparisonContext === "direction_not_comparable" ? (
            <p className="k-result__context" data-comparison-context="direction_not_comparable">
              {u.directionNotComparable}
            </p>
          ) : null}
          <p className="k-result__body" lang={warning.language}>
            {warning.body}
          </p>
        </div>
      ) : outcome !== "confirmation_required" ? (
        <p className="k-result__explanation" lang={warning.language}>
          {warning.body}
        </p>
      ) : null}
      {!view.backendTextMatches ? (
        <div className="k-langnote">
          <p className="k-hint">{t.backendTextNote}</p>
          <Button variant="tertiary" disabled={busy} onClick={onCheckAgainInLanguage}>
            {t.checkAgainInLanguage}
          </Button>
        </div>
      ) : null}

      {outcome === "confirmation_required" ? (
        <>
          <ConfirmationPanel
            key={assessment.assessment_id}
            copy={copy}
            view={view}
            fromImage={fromImage}
            screenshotUrl={screenshotUrl}
            proposedRecipientName={assessment.recipient.proposed?.display_name ?? typedHandle}
            busy={busy}
            staleNotice={staleNotice}
            backendBody={warning.body}
            backendLanguage={warning.language}
            onConfirm={onConfirm}
            onBack={onBackToPayment}
          />
          {recipientPanel}
        </>
      ) : (
        <>
          {recipientFirst ? recipientPanel : null}
          {showComparison ? <AmountComparison copy={copy} view={view} fromImage={fromImage} /> : null}
          <RelatedAmountNote copy={copy} view={view} />
          {!recipientFirst ? recipientPanel : null}
          {outcome === "insufficient_information" && !findingLed ? <p className="k-muted">{t.insufficientLead}</p> : null}
          {outcome === "no_detected_mismatch" ? (
            <div className={unified.suppressReassurance ? "k-calmnote k-calmnote--review" : "k-calmnote"}>
              <p>{unified.suppressReassurance ? u.reassuranceReplaced : t.noMismatchCompared}</p>
              <p className="k-hint">{t.noMismatchLimits}</p>
            </div>
          ) : null}
          <OtherReasons copy={copy} view={view} />
          <UnifiedFindings unified={unified} language={language} />
          <CheckStatusList unified={unified} language={language} />
          {actionCodes.has("check_official_source") ? <p className="k-hint">{t.actions.checkOfficial}</p> : null}
          {actionCodes.has("cancel_payment") ? <p className="k-hint">{t.actions.consideredCancelling}</p> : null}
          <ResultActions
            copy={copy}
            view={view}
            unified={unified}
            busy={busy}
            demoFinished={demoFinished}
            useBaselineLabel={useBaselineLabel}
            recipientNeedsReview={recipientNeedsReview}
            onEditAmount={onEditAmount}
            onReviewRecipient={onReviewRecipient}
            onUseBaseline={() => baseline && onUseBaseline(baseline.amount)}
            onBackToRequest={onBackToRequest}
            onCancel={onCancel}
            onFinishDemo={onFinishDemo}
            onCheckAnother={onCheckAnother}
          />
        </>
      )}

      {onGetHelp && outcome !== "confirmation_required" ? (
        <section className="k-helpentry" aria-labelledby="result-help-heading">
          <h2 id="result-help-heading" className="k-h3">
            {INCIDENT_COPY[language].resultEntry.title}
          </h2>
          <p className="k-hint">{INCIDENT_COPY[language].resultEntry.body}</p>
          <Button variant="secondary" disabled={busy} onClick={onGetHelp}>
            {INCIDENT_COPY[language].resultEntry.action}
          </Button>
        </section>
      ) : null}
      <div className="k-actions k-actions--row">
        {speaking ? (
          <Button variant="tertiary" icon={<StopIcon />} onClick={onStopListening}>
            {t.stopListening}
          </Button>
        ) : (
          <Button variant="tertiary" icon={<SpeakerIcon />} onClick={onListen}>
            {listenLabel}
          </Button>
        )}
      </div>
      <WhyDetails copy={copy} view={view} fromImage={fromImage} />
    </section>
  );
}

interface ResultActionsProps {
  copy: Copy;
  view: AssessmentView;
  unified: UnifiedView;
  busy: boolean;
  demoFinished: boolean;
  useBaselineLabel: string | null;
  recipientNeedsReview: boolean;
  onEditAmount: () => void;
  onReviewRecipient: () => void;
  onUseBaseline: () => void;
  onBackToRequest: () => void;
  onCancel: () => void;
  onFinishDemo: () => void;
  onCheckAnother: () => void;
}

/** What the customer can do next. None of these pays, approves or blocks anything. */
function ResultActions({
  copy,
  view,
  unified,
  busy,
  demoFinished,
  useBaselineLabel,
  recipientNeedsReview,
  onEditAmount,
  onReviewRecipient,
  onUseBaseline,
  onBackToRequest,
  onCancel,
  onFinishDemo,
  onCheckAnother,
}: ResultActionsProps) {
  const a = copy.result.actions;
  const hasLookalike = unified.findings.some((f) => f.kind === "lookalike_recipient");
  if (view.outcome === "no_detected_mismatch" && unified.demoteFinish && !demoFinished) {
    // Another check found an important concern: reviewing the payment comes first; finishing stays available.
    return (
      <div className="k-actions">
        <Button variant="primary" size="lg" block disabled={busy} onClick={hasLookalike ? onReviewRecipient : onEditAmount}>
          {hasLookalike ? a.reviewRecipient : a.reviewDetails}
        </Button>
        {hasLookalike ? (
          <Button variant="secondary" block disabled={busy} onClick={onEditAmount}>
            {a.reviewDetails}
          </Button>
        ) : null}
        <Button variant="secondary" block disabled={busy} onClick={onBackToRequest}>
          {a.backToRequest}
        </Button>
        <Button variant="tertiary" block disabled={busy} onClick={onFinishDemo}>
          {a.finish}
        </Button>
      </div>
    );
  }
  if (view.outcome === "insufficient_information" && unified.primary !== "deterministic") {
    return (
      <div className="k-actions">
        <Button variant="primary" size="lg" block disabled={busy} onClick={onEditAmount}>
          {a.reviewDetails}
        </Button>
        <Button variant="secondary" block disabled={busy} onClick={onBackToRequest}>
          {a.newRequest}
        </Button>
        <Button variant="tertiary" block disabled={busy} onClick={onCancel}>
          {a.cancel}
        </Button>
      </div>
    );
  }
  if (view.outcome === "no_detected_mismatch") {
    return (
      <div className="k-actions">
        {demoFinished ? (
          <Button variant="primary" size="lg" block onClick={onCheckAnother}>
            {a.checkAnother}
          </Button>
        ) : (
          <>
            <Button variant="primary" size="lg" block disabled={busy} onClick={onFinishDemo}>
              {a.finish}
            </Button>
            <Button variant="secondary" block disabled={busy} onClick={onEditAmount}>
              {a.reviewDetails}
            </Button>
            <Button variant="secondary" block disabled={busy} onClick={onCheckAnother}>
              {a.checkAnother}
            </Button>
          </>
        )}
      </div>
    );
  }
  if (view.outcome === "insufficient_information") {
    return (
      <div className="k-actions">
        <Button variant="primary" size="lg" block disabled={busy} onClick={onBackToRequest}>
          {a.newRequest}
        </Button>
        <Button variant="secondary" block disabled={busy} onClick={onEditAmount}>
          {a.reviewDetails}
        </Button>
        <Button variant="tertiary" block disabled={busy} onClick={onCancel}>
          {a.cancel}
        </Button>
      </div>
    );
  }
  // Warnings: the first button addresses the main problem. The recipient comes first when it is the main problem.
  const recipientMain = view.focus === "recipient_conflict" || view.focus === "recipient_incomplete";
  const buttons: { key: string; label: string; onClick: () => void }[] = [];
  if (recipientMain && recipientNeedsReview) buttons.push({ key: "recipient", label: a.reviewRecipient, onClick: onReviewRecipient });
  if (useBaselineLabel) buttons.push({ key: "baseline", label: useBaselineLabel, onClick: onUseBaseline });
  buttons.push({ key: "amount", label: a.editAmount, onClick: onEditAmount });
  if (!recipientMain && recipientNeedsReview) buttons.push({ key: "recipient", label: a.reviewRecipient, onClick: onReviewRecipient });
  buttons.push({ key: "request", label: a.backToRequest, onClick: onBackToRequest });
  return (
    <div className="k-actions">
      {buttons.map((button, index) => (
        <Button
          key={button.key}
          variant={index === 0 ? "primary" : "secondary"}
          size={index === 0 ? "lg" : "md"}
          block
          disabled={busy}
          onClick={button.onClick}
        >
          {button.label}
        </Button>
      ))}
      <Button variant="tertiary" block disabled={busy} onClick={onCancel}>
        {a.cancel}
      </Button>
    </div>
  );
}
