import { AlertTriangleIcon, CheckIcon, ShieldIcon } from "@/components/Icons";
import { SCAM_COPY } from "@/lib/scamCopy";
import type { Language, ManipulationSignal, ScamAnalysis } from "@/lib/types";

interface ScamAnalysisPanelProps {
  language: Language;
  scamAnalysis: ScamAnalysis;
}

function SignalList({
  heading,
  signals,
  labelMap,
  strengthLabels,
  evidencePrefix,
}: {
  heading: string;
  signals: ManipulationSignal[];
  labelMap: Record<string, string>;
  strengthLabels: Record<ManipulationSignal["strength"], string>;
  evidencePrefix: string;
}) {
  if (signals.length === 0) return null;
  return (
    <div className="k-scam__group">
      <h3 className="k-h4">{heading}</h3>
      <ul className="k-scam__list">
        {signals.map((sig, idx) => (
          <li key={`${sig.kind}-${sig.label}-${idx}`} className="k-scam__item">
            <div className="k-scam__row">
              <strong>{labelMap[sig.label] ?? sig.label}</strong>
              <span
                className={`k-chip k-chip--${
                  sig.strength === "high" ? "critical" : sig.strength === "medium" ? "warning" : "neutral"
                }`}
              >
                {strengthLabels[sig.strength]}
              </span>
            </div>
            {sig.matched_evidence.length > 0 ? (
              <p className="k-hint">
                {evidencePrefix} {sig.matched_evidence.join(", ")}
              </p>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * Displays the backend's local ML scam & social-engineering detection (`result.scam_analysis`).
 * Shows only qualitative concern level, discrete signal strengths, matched word cues, and
 * suggested precautions — never raw probabilities or final verdicts.
 */
export function ScamAnalysisPanel({ language, scamAnalysis }: ScamAnalysisPanelProps) {
  const t = SCAM_COPY[language];
  const level = scamAnalysis.concern_level;
  const tone = level === "HIGH" ? "critical" : level === "MEDIUM" ? "warning" : "positive";
  const techniques = scamAnalysis.signals.filter((s) => s.kind === "manipulation");
  const categories = scamAnalysis.signals.filter((s) => s.kind === "scam_category");
  const actionText = scamAnalysis.recommended_action
    ? language === "hi"
      ? (t.actionsHi[scamAnalysis.recommended_action] ?? scamAnalysis.recommended_action)
      : scamAnalysis.recommended_action
    : null;

  return (
    <section className={`k-card k-scam k-scam--${tone}`} aria-labelledby="scam-analysis-heading">
      <div className="k-scam__head">
        <span className="k-scam__icon" aria-hidden="true">
          {level === "NONE" ? <CheckIcon /> : level === "HIGH" ? <AlertTriangleIcon /> : <ShieldIcon />}
        </span>
        <div className="k-scam__titles">
          <span className={`k-chip k-chip--${tone}`}>{t.concernBadge[level]}</span>
          <h2 id="scam-analysis-heading" className="k-h3">
            {t.headline[level]}
          </h2>
          <p className="k-hint">{t.subtitle}</p>
        </div>
      </div>

      {level === "NONE" && scamAnalysis.signals.length === 0 ? (
        <p className="k-muted">{t.noneBody}</p>
      ) : (
        <>
          <SignalList
            heading={t.techniquesHeading}
            signals={techniques}
            labelMap={t.techniques}
            strengthLabels={t.strengthLabel}
            evidencePrefix={t.evidencePrefix}
          />
          <SignalList
            heading={t.categoriesHeading}
            signals={categories}
            labelMap={t.categories}
            strengthLabels={t.strengthLabel}
            evidencePrefix={t.evidencePrefix}
          />
        </>
      )}

      {actionText ? (
        <div className="k-scam__action">
          <h3 className="k-h4">{t.actionHeading}</h3>
          <p>{actionText}</p>
        </div>
      ) : null}

      <p className="k-hint">{t.disclaimer}</p>
    </section>
  );
}
