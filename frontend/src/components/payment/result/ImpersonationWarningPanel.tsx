import { AlertTriangleIcon } from "@/components/Icons";
import { PROTECTION_CHECK_COPY } from "@/lib/protectionCheckCopy";
import type { ImpersonationCheckResponse } from "@/lib/protectionCheckTypes";
import type { Language } from "@/lib/types";

interface ImpersonationWarningPanelProps {
  language: Language;
  result: ImpersonationCheckResponse;
}

/**
 * Renders Feature 4 ("Possible lookalike recipient") with side-by-side Expected vs Selected
 * recipient comparison and guidance to verify independently.
 */
export function ImpersonationWarningPanel({ language, result }: ImpersonationWarningPanelProps) {
  const t = PROTECTION_CHECK_COPY[language].impersonation;
  const isLookalike = result.status === "lookalike_detected";
  const expectedText = result.expected_recipient ?? result.matched_reference ?? t.referenceFallback;

  return (
    <section
      className={`k-impersonation-panel ${isLookalike ? "is-alert" : "is-calm"}`}
      aria-live={isLookalike ? "polite" : "off"}
    >
      <div className="k-impersonation-panel__head">
        <div>
          <p className="k-scam-panel__kicker">{t.kicker}</p>
          <h3 className="k-impersonation-panel__title">
            {isLookalike ? <AlertTriangleIcon width={18} height={18} /> : null}
            <span>{result.headline}</span>
          </h3>
        </div>
        {result.levenshtein_edits !== null && isLookalike ? (
          <span className="k-chip k-chip--warning">{t.editsLabel(result.levenshtein_edits)}</span>
        ) : null}
      </div>

      <p className="k-impersonation-panel__body">{result.body}</p>

      {isLookalike ? (
        <dl className="k-impersonation-compare">
          <div className="k-impersonation-compare__row">
            <dt>{t.expectedLabel}</dt>
            <dd className="k-mono">{expectedText}</dd>
          </div>
          <div className="k-impersonation-compare__row is-selected">
            <dt>{t.selectedLabel}</dt>
            <dd className="k-mono">{result.selected_recipient}</dd>
          </div>
        </dl>
      ) : null}

      {isLookalike && result.techniques_triggered.length > 0 ? (
        <div className="k-impersonation-signals">
          <p className="k-label">{t.techniquesLabel}</p>
          <ul className="k-impersonation-signals__list">
            {result.techniques_triggered.map((tech) => (
              <li key={tech} className="k-chip k-chip--neutral">
                {t.techniqueLabels[tech] ?? tech}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <p className="k-impersonation-panel__guidance">{result.guidance}</p>
      {isLookalike ? <p className="k-hint">{t.verifyNote}</p> : null}
    </section>
  );
}
