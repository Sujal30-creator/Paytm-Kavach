import { Amount } from "@/components/ui/Amount";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import { buildAnalysisView } from "@/lib/analysisView";
import { labelPurpose } from "@/lib/labels";
import { formatMoneyDisplay } from "@/lib/money";
import type { BaselineState } from "@/lib/paymentBaseline";
import type { AnalysisResponse, Language } from "@/lib/types";

interface RequestSummaryProps {
  copy: Copy;
  language: Language;
  analysis: AnalysisResponse;
  baseline: BaselineState;
  disabled: boolean;
  onReviewAnalysis: () => void;
}

/** What the request said, next to the form, so the customer can compare while typing. Nothing here is verified. */
export function RequestSummary({ copy, language, analysis, baseline, disabled, onReviewAnalysis }: RequestSummaryProps) {
  const t = copy.checkout;
  const view = buildAnalysisView(analysis);
  const fromImage = analysis.input_type === "image";
  return (
    <section className="k-card k-summary" aria-labelledby="summary-heading">
      <h2 id="summary-heading" className="k-h3">
        {t.summaryTitle}
      </h2>
      <div className="k-summary__amount">
        <span className="k-label">{t.summaryAmount}</span>
        {baseline.kind === "settled" ? (
          <>
            <Amount amount={baseline.baseline.amount} currency={baseline.baseline.currency} size="lg" />
            <span className="k-hint k-hint--strong">
              {baseline.baseline.source === "grounded_text"
                ? t.summarySource.grounded
                : t.summarySource[baseline.baseline.source]}
            </span>
            {baseline.baseline.originalAmount ? (
              <span className="k-hint">
                {t.summaryOriginal(formatMoneyDisplay(baseline.baseline.originalAmount, baseline.baseline.currency), fromImage)}
              </span>
            ) : null}
          </>
        ) : baseline.kind === "needs_confirmation" ? (
          <>
            {baseline.readAmount ? (
              <Amount amount={baseline.readAmount} currency={baseline.currency} size="lg" tone="warning" />
            ) : (
              <span className="k-amount k-amount--lg k-amount--muted">{t.summaryNone}</span>
            )}
            <span className="k-hint k-hint--strong">{t.summarySource.needs_confirmation}</span>
          </>
        ) : (
          <span className="k-amount k-amount--lg k-amount--muted">{t.summaryNone}</span>
        )}
      </div>
      <dl className="k-facts k-facts--stacked">
        <div>
          <dt>{t.summaryPurpose}</dt>
          <dd>{view.purpose ? labelPurpose(view.purpose, language) : t.notStated}</dd>
        </div>
        <div>
          <dt>{t.summaryOrganisation}</dt>
          <dd className="k-facts__wrap">{view.claimedOrganisation ?? t.notStated}</dd>
        </div>
        <div>
          <dt>{t.summaryRecipient}</dt>
          <dd className="k-facts__wrap">{view.claimedRecipient?.name ?? t.notStated}</dd>
        </div>
        {view.claimedRecipient?.handle ? (
          <div>
            <dt>{t.summaryHandle}</dt>
            <dd className="k-facts__wrap">{view.claimedRecipient.handle}</dd>
          </div>
        ) : null}
      </dl>
      <Button variant="tertiary" disabled={disabled} onClick={onReviewAnalysis}>
        {t.reviewAnalysis}
      </Button>
    </section>
  );
}
