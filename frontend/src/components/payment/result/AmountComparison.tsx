import { Amount } from "@/components/ui/Amount";
import type { Copy } from "@/lib/copy";
import type { AssessmentView } from "@/lib/assessmentView";
import { formatMoneyDisplay } from "@/lib/money";

interface AmountComparisonProps {
  copy: Copy;
  view: AssessmentView;
  fromImage: boolean;
}

/**
 * The comparison baseline, the amount entered and the backend's difference. A corrected baseline always shows the
 * original reading next to it, so the customer never has to open details to see that the amount was typed by them.
 * With no comparison there is no difference figure at all (never a zero).
 */
export function AmountComparison({ copy, view, fromImage }: AmountComparisonProps) {
  const t = copy.result;
  const { baseline, proposed, difference, comparison, tone } = view;
  const emphasis = tone === "critical" ? "critical" : tone === "warning" ? "warning" : "default";
  return (
    <section className="k-comparison" aria-labelledby="comparison-heading">
      <h2 id="comparison-heading" className="k-sr-only">
        {t.comparisonTitle}
      </h2>
      <dl className="k-comparison__rows">
        <div className="k-comparison__row">
          <dt>
            {baseline ? t.baseline[baseline.source] : t.baseline.grounded_text}
            {baseline ? <small>{t.baselineSource[baseline.source]}</small> : null}
          </dt>
          <dd>
            {baseline ? (
              <Amount amount={baseline.amount} currency={baseline.currency} size="lg" />
            ) : (
              <span className="k-amount k-amount--lg k-amount--muted">{copy.analysis.unknown}</span>
            )}
          </dd>
        </div>
        {baseline?.originalAmount ? (
          <div className="k-comparison__row k-comparison__row--original">
            <dt>{t.originalLabel(fromImage)}</dt>
            <dd>
              <Amount amount={baseline.originalAmount} currency={baseline.currency} size="md" />
            </dd>
          </div>
        ) : null}
        <div className="k-comparison__row">
          <dt>{t.entered}</dt>
          <dd>
            <Amount amount={proposed.amount} currency={proposed.currency} size="lg" />
          </dd>
        </div>
        {difference ? (
          <div className={`k-comparison__row k-comparison__row--difference k-comparison__row--${emphasis}`}>
            <dt>{difference.direction === "over" ? t.differenceOver : t.differenceUnder}</dt>
            <dd>
              <Amount amount={difference.amount} currency={proposed.currency} size="xl" tone={emphasis} />
            </dd>
          </div>
        ) : comparison ? (
          <div className="k-comparison__row k-comparison__row--difference">
            <dt>{t.noDifference}</dt>
            <dd>
              <Amount amount={comparison.difference} currency={proposed.currency} size="md" />
            </dd>
          </div>
        ) : (
          <p className="k-hint">{t.notCompared}</p>
        )}
      </dl>
      {baseline && (baseline.source === "customer_confirmed" || baseline.source === "customer_corrected") ? (
        <p className="k-hint">{t.customerNote}</p>
      ) : null}
      {view.correction && baseline?.source === "customer_corrected" ? (
        <p className="k-hint">
          {t.correctionDetail(
            formatMoneyDisplay(view.correction.original, baseline.currency),
            formatMoneyDisplay(view.correction.corrected, baseline.currency),
          )}
        </p>
      ) : null}
    </section>
  );
}
