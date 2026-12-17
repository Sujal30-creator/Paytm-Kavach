import type { Copy } from "@/lib/copy";
import { RELATED_REASONS, type AssessmentView } from "@/lib/assessmentView";
import { formatMoneyDisplay } from "@/lib/money";

/**
 * The backend noticed that the amount entered equals another amount in the original message (a total due, an
 * already-paid amount, a late fee and so on). Shown in the backend's terms: no new balance is computed here.
 */
export function RelatedAmountNote({ copy, view }: { copy: Copy; view: AssessmentView }) {
  const t = copy.result;
  const related = view.related;
  if (!related || !view.baseline) return null;
  if (!(RELATED_REASONS as readonly string[]).includes(related.reason)) return null;
  const reason = related.reason as (typeof RELATED_REASONS)[number];
  const entered = formatMoneyDisplay(view.proposed.amount, view.proposed.currency);
  const baseline = formatMoneyDisplay(view.baseline.amount, view.baseline.currency);
  return (
    <section className="k-related" aria-labelledby="related-heading">
      <h2 id="related-heading" className="k-h3">
        {t.relatedTitle}
      </h2>
      <p>{t.related[reason](entered, baseline)}</p>
      {related.paid_amount ? <p className="k-hint">{t.relatedPaid(formatMoneyDisplay(related.paid_amount, related.currency))}</p> : null}
      {related.uncertain ? <p className="k-hint">{t.relatedUncertain}</p> : null}
    </section>
  );
}
