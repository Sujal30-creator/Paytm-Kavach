import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import { buildAnalysisView } from "@/lib/analysisView";
import { hasTranslatedExplanation, translateAnalysisLine } from "@/lib/analysisTextHi";
import type { AnalysisResponse, Language } from "@/lib/types";
import { AmountSummary, KindNotice } from "./analysis/AmountSummary";
import { EvidencePanel, TransparencyPanel } from "./analysis/DisclosurePanels";
import { Explanation, FactsAndConcerns, NextSteps } from "./analysis/InsightLists";
import { AmountBreakdown, RequestDetails } from "./analysis/RequestDetails";
import { ScamAnalysisPanel } from "./analysis/ScamAnalysisPanel";
import { SemanticPatternPanel } from "./analysis/SemanticPatternPanel";
import type { BackendMode } from "./RequestStep";
interface AnalysisStepProps {
  copy: Copy;
  language: Language;
  analysis: AnalysisResponse;
  backendMode: BackendMode;
  onContinue: () => void;
  onEdit: () => void;
  onStartOver: () => void;
  /** Opens the sample list on the request screen. Offered when demo mode could not recognise the message. */
  onChooseSample: () => void;
  /** Re-runs analysis so the backend responds in the active interface language. */
  onReAnalyseInLanguage?: () => void;
}
/** Does the explanation, written by the backend in the language of the request, match the interface language? */
function explanationLanguageDiffers(detected: string, language: Language): boolean {
  if (detected === "unknown") return false;
  if (language === "en") return detected !== "en";
  return detected === "en";
}
/**
 * "Here's what Kavach understood". What the backend read from the request, laid out so that the customer can compare it
 * with the original: the requested amount and its source, the claimed details, every amount with its role, the
 * explanation, what is missing, and what to do next. Nothing is verified here and the wording says so. The backend's
 * own fields drive everything: the screen never chooses, adds or compares amounts.
 */
export function AnalysisStep({
  copy,
  language,
  analysis,
  backendMode,
  onContinue,
  onEdit,
  onStartOver,
  onChooseSample,
  onReAnalyseInLanguage,
}: AnalysisStepProps) {
  const t = copy.analysis;
  const view = buildAnalysisView(analysis);
  const insufficient = view.kind === "insufficient";
  const showAmountCard = view.kind === "payment_request" || (view.kind === "sensitive_request" && view.requestedAmount);
  const hasUntranslatedItems =
    language === "hi" &&
    [view.explanation ?? "", ...view.observedFacts, ...view.inferredConcerns, ...view.missingInformation, ...view.nextSteps]
      .filter(Boolean)
      .some((line) => !/[\u0900-\u097F]/.test(translateAnalysisLine(line, language)));
  const showLangNote =
    (explanationLanguageDiffers(analysis.result.detected_language, language) &&
      !hasTranslatedExplanation(view.explanation, language)) ||
    hasUntranslatedItems;
  return (
    <section className="k-panel k-panel--analysis" aria-labelledby="analysis-heading">
      <header className="k-panel__head">
        <p className="k-eyebrow">{analysis.input_type === "image" ? t.fromScreenshot : t.fromMessage}</p>
        <h1 id="analysis-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
          {t.heading}
        </h1>
        <p className="k-muted">{t.lead}</p>
      </header>
      <div className="k-analysis">
        <div className="k-analysis__main">
          {view.kind !== "payment_request" ? (
            <KindNotice copy={copy} kind={view.kind}>
              {insufficient && backendMode === "mock" && analysis.input_type === "text" ? (
                <>
                  <p className="k-muted">{t.insufficientMock}</p>
                  <Button variant="secondary" onClick={onChooseSample}>
                    {t.chooseSample}
                  </Button>
                </>
              ) : null}
              {insufficient && analysis.input_type === "image" ? <p className="k-muted">{t.insufficientImage}</p> : null}
            </KindNotice>
          ) : null}
          {showAmountCard ? <AmountSummary copy={copy} view={view} /> : null}
          {!insufficient || view.explanation ? (
            <Explanation
              copy={copy}
              language={language}
              view={view}
              showLanguageNote={showLangNote}
              reAnalyseLabel={copy.result.checkAgainInLanguage}
              onReAnalyseInLanguage={onReAnalyseInLanguage}
            />
          ) : null}
          {view.scamAnalysis ? (
            <ScamAnalysisPanel language={language} scamAnalysis={view.scamAnalysis} />
          ) : null}
          {view.semanticPatterns.length > 0 ? (
            <SemanticPatternPanel language={language} patterns={view.semanticPatterns} />
          ) : null}
          <AmountBreakdown copy={copy} view={view} />
        </div>
        <div className="k-analysis__side">
          {!insufficient ? <RequestDetails copy={copy} language={language} analysis={analysis} view={view} /> : null}
          <FactsAndConcerns copy={copy} language={language} view={view} />
          <NextSteps copy={copy} language={language} view={view} />
        </div>
        <div className="k-actions k-actions--analysis">
        {view.canContinue ? (
          <Button
            variant={view.continueEmphasis === "primary" ? "primary" : "secondary"}
            size={view.continueEmphasis === "primary" ? "lg" : "md"}
            block
            onClick={onContinue}
          >
            {view.continueEmphasis === "primary" ? t.next.continue : t.next.continueAnyway}
          </Button>
        ) : null}
        <Button variant={view.canContinue ? "secondary" : "primary"} block onClick={onEdit}>
          {t.next.edit}
        </Button>
        <Button variant="tertiary" block onClick={onStartOver}>
          {t.next.startOver}
        </Button>
        {view.canContinue ? <p className="k-hint k-hint--center">{t.next.noPaymentStarts}</p> : null}
        </div>
        <div className="k-disclosures">
          <EvidencePanel copy={copy} view={view} />
          <TransparencyPanel copy={copy} view={view} />
        </div>
      </div>
    </section>
  );
}
