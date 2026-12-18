import { AlertTriangleIcon, CheckIcon, ChevronDownIcon, HelpCircleIcon } from "@/components/Icons";
import { ANOMALY_COPY } from "@/lib/anomalyCopy";
import type { PaymentAnomalyResponse } from "@/lib/anomalyTypes";
import { formatMoneyDisplay } from "@/lib/money";
import type { Language } from "@/lib/types";
import { UNIFIED_COPY } from "@/lib/unifiedCopy";
import { AnomalyComparisonChart } from "./AnomalyComparisonChart";

interface PersonalisedAnomalyPanelProps {
  language: Language;
  anomaly: PaymentAnomalyResponse;
  /** How the amounts compared in the main check. Omitted where no comparison exists (never shown as "None"). */
  amountComparison?: "not_compared" | "match" | "differ";
}

/**
 * Displays the backend's personalised anomaly evaluation (Isolation Forest + Median/MAD baseline).
 * Never invents probabilities or scores: renders only the discrete concern level, exact baseline
 * figures, and explainable deviation indicators.
 */
export function PersonalisedAnomalyPanel({
  language,
  anomaly,
  amountComparison,
}: PersonalisedAnomalyPanelProps) {
  const t = ANOMALY_COPY[language];
  const u = UNIFIED_COPY[language];
  const isInsufficient = anomaly.status === "insufficient_history";
  const isUnusual = !isInsufficient && anomaly.concern_level !== "NONE";
  const tone = isInsufficient
    ? "neutral"
    : anomaly.concern_level === "HIGH"
      ? "warning"
      : anomaly.concern_level === "MEDIUM"
        ? "warning"
        : "neutral";

  const statusText = isInsufficient
    ? t.insufficientLabel
    : t.concernLabel[anomaly.concern_level];

  const { baseline } = anomaly;

  return (
    <section
      className={`k-anomaly k-anomaly--${tone}`}
      aria-labelledby="anomaly-panel-heading"
    >
      <div className="k-anomaly__head">
        <span className="k-anomaly__icon" aria-hidden="true">
          {isUnusual ? (
            <AlertTriangleIcon />
          ) : isInsufficient ? (
            <HelpCircleIcon />
          ) : (
            <CheckIcon />
          )}
        </span>
        <div className="k-anomaly__titles">
          <div className="k-anomaly__chips">
            <span className={`k-chip k-chip--${tone}`}>
              {t.anomalySummaryLabel}: {statusText}
            </span>
            {amountComparison ? (
              <span className={`k-chip k-chip--${amountComparison === "differ" ? "warning" : "neutral"}`}>
                {u.amountChip[amountComparison]}
              </span>
            ) : null}
          </div>
          <h2 id="anomaly-panel-heading" className="k-h3">
            {isUnusual ? `⚠ ${anomaly.headline}` : anomaly.headline}
          </h2>
          <p className="k-hint">{anomaly.profile_name}</p>
        </div>
      </div>

      <p className="k-anomaly__synthetic">{u.syntheticDisclosure}</p>
      <p className="k-anomaly__body">{anomaly.body}</p>
      <p className="k-anomaly__guidance">{anomaly.guidance}</p>

      {baseline.median_amount && baseline.min_amount && baseline.max_amount ? (
        <AnomalyComparisonChart
          language={language}
          currency={anomaly.currency}
          min={baseline.min_amount}
          max={baseline.max_amount}
          median={baseline.median_amount}
          proposed={anomaly.proposed_amount}
        />
      ) : null}
      {baseline.median_amount && baseline.min_amount && baseline.max_amount ? (
        <dl className="k-anomaly__stats">
          <div>
            <dt>{t.rangeLabel}</dt>
            <dd>
              {formatMoneyDisplay(baseline.min_amount, anomaly.currency)} –{" "}
              {formatMoneyDisplay(baseline.max_amount, anomaly.currency)}
            </dd>
          </div>
          <div>
            <dt>{t.medianLabel}</dt>
            <dd>{formatMoneyDisplay(baseline.median_amount, anomaly.currency)}</dd>
          </div>
          {baseline.ratio_to_median ? (
            <div>
              <dt>{t.ratioLabel}</dt>
              <dd>{baseline.ratio_to_median}×</dd>
            </div>
          ) : null}
          {baseline.mad_amount ? (
            <div>
              <dt>{t.madLabel}</dt>
              <dd>{formatMoneyDisplay(baseline.mad_amount, anomaly.currency)}</dd>
            </div>
          ) : null}
        </dl>
      ) : null}

      {anomaly.indicators.length > 0 ? (
        <div className="k-anomaly__indicators">
          <h3 className="k-h4">{t.indicatorsHeading}</h3>
          <ul className="k-list">
            {anomaly.indicators.map((indicator) => (
              <li key={indicator.code}>
                <strong>{indicator.label}:</strong> {indicator.detail}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <details className="k-disclosure">
        <summary className="k-disclosure__summary">
          <span>{t.methodLabel[anomaly.method]}</span>
          <ChevronDownIcon aria-hidden="true" focusable="false" />
        </summary>
        <p className="k-hint">{t.syntheticNote}</p>
        <h4 className="k-h4">{t.featuresHeading}</h4>
        <p className="k-hint">{anomaly.features_evaluated.join(", ")}</p>
      </details>
    </section>
  );
}
