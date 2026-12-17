import { ChevronDownIcon } from "@/components/Icons";
import type { Copy } from "@/lib/copy";
import type { AssessmentView, ReasonItem } from "@/lib/assessmentView";
import { formatMoneyDisplay } from "@/lib/money";

function ReasonLine({ copy, item }: { copy: Copy; item: ReasonItem }) {
  const t = copy.result;
  const tone = item.severity === "strong" ? "critical" : item.severity === "review" ? "warning" : "neutral";
  return (
    <li className="k-reason">
      <span className={`k-chip k-chip--${tone}`}>{t.severity[item.severity]}</span>
      <span className="k-reason__title">{t.signal[item.code]}</span>
    </li>
  );
}

/** Review or strong reasons the headline and the comparison panels do not already say. Always visible. */
export function OtherReasons({ copy, view }: { copy: Copy; view: AssessmentView }) {
  if (view.otherReasons.length === 0) return null;
  return (
    <section className="k-reasons" aria-labelledby="other-reasons-heading">
      <h2 id="other-reasons-heading" className="k-h3">
        {copy.result.otherReasonsTitle}
      </h2>
      <ul className="k-reasons__list">
        {view.otherReasons.map((item, index) => (
          <ReasonLine key={`${item.code}-${index}`} copy={copy} item={item} />
        ))}
      </ul>
    </section>
  );
}

interface WhyDetailsProps {
  copy: Copy;
  view: AssessmentView;
  fromImage: boolean;
}

/**
 * "Why did Kavach show this result?" Every backend reason with its severity, the comparison and where its amount came
 * from, the recipient comparison and the limitations. The important reasons are also shown outside this section.
 */
export function WhyDetails({ copy, view, fromImage }: WhyDetailsProps) {
  const t = copy.result;
  const { comparison, baseline } = view;
  return (
    <details className="k-disclosure k-why">
      <summary className="k-disclosure__summary">
        <span>{t.why.title}</span>
        <ChevronDownIcon aria-hidden="true" focusable="false" />
      </summary>
      <h3 className="k-h4">{t.why.reasons}</h3>
      {view.reasons.length > 0 ? (
        <ul className="k-reasons__list">
          {view.reasons.map((item, index) => (
            <ReasonLine key={`${item.code}-${index}`} copy={copy} item={item} />
          ))}
        </ul>
      ) : (
        <p className="k-muted">{t.noMismatchCompared}</p>
      )}
      <h3 className="k-h4">{t.why.comparison}</h3>
      {comparison ? (
        <ul className="k-list">
          <li>
            {comparison.exact_match
              ? t.noDifference
              : `${comparison.direction === "over" ? t.differenceOver : t.differenceUnder}: ${formatMoneyDisplay(comparison.difference, view.proposed.currency)}`}
          </li>
          {comparison.relative_percent && !comparison.exact_match ? <li>{t.why.relative(comparison.relative_percent)}</li> : null}
        </ul>
      ) : (
        <p className="k-muted">{t.why.notCompared}</p>
      )}
      <h3 className="k-h4">{t.why.provenance}</h3>
      {baseline ? (
        <ul className="k-list">
          <li>
            {t.baseline[baseline.source]}: {formatMoneyDisplay(baseline.amount, baseline.currency)} · {t.baselineSource[baseline.source]}
          </li>
          {baseline.originalAmount ? (
            <li>
              {t.originalLabel(fromImage)}: {formatMoneyDisplay(baseline.originalAmount, baseline.currency)}
            </li>
          ) : null}
        </ul>
      ) : (
        <p className="k-muted">{t.why.noBaseline}</p>
      )}
      <h3 className="k-h4">{t.why.recipient}</h3>
      <p>
        {t.recipientStatus[view.recipient.status]}. {t.recipientReason[view.recipient.reason]}
      </p>
      <h3 className="k-h4">{t.why.limits}</h3>
      <ul className="k-list">
        {view.limitations.map((note, index) => (
          <li key={`${note.code}-${index}`}>{note.backendText ?? t.limitation[note.code]}</li>
        ))}
      </ul>
      <p className="k-hint">{t.why.rules}</p>
    </details>
  );
}
