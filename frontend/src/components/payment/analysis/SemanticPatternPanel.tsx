import { AlertTriangleIcon } from "@/components/Icons";
import { translateSemanticCue } from "@/lib/analysisTextHi";
import { SCAM_COPY } from "@/lib/scamCopy";
import type { Language, SemanticPatternMatch } from "@/lib/types";

interface SemanticPatternPanelProps {
  language: Language;
  patterns: SemanticPatternMatch[];
}

/**
 * Displays Feature 3 (Semantic Scam Pattern Intelligence): matched catalogued scam scenarios,
 * common characteristics, and independent verification guidance across EN/HI/Hinglish paraphrases.
 */
export function SemanticPatternPanel({ language, patterns }: SemanticPatternPanelProps) {
  if (patterns.length === 0) return null;
  const t = SCAM_COPY[language];
  const hi = language === "hi";

  return (
    <section className="k-card k-semantic" aria-labelledby="semantic-pattern-heading">
      <div className="k-scam__head">
        <span className="k-scam__icon" aria-hidden="true">
          <AlertTriangleIcon />
        </span>
        <div className="k-scam__titles">
          <h2 id="semantic-pattern-heading" className="k-h3">
            {t.semanticHeading}
          </h2>
          <p className="k-hint">{t.semanticSubtitle}</p>
        </div>
      </div>

      <div className="k-semantic__list">
        {patterns.map((match) => {
          const title = hi ? match.pattern_title_hi : match.pattern_title;
          const characteristics = hi ? match.common_characteristics_hi : match.common_characteristics;
          const guidance = hi ? match.guidance_hi : match.guidance;
          const tone =
            match.match_strength === "high"
              ? "critical"
              : match.match_strength === "medium"
                ? "warning"
                : "neutral";

          return (
            <article key={match.pattern_id} className="k-semantic__item">
              <div className="k-scam__row">
                <h3 className="k-h4">
                  {t.semanticPatternPrefix}
                  {title}
                </h3>
                <span className={`k-chip k-chip--${tone}`}>
                  {t.semanticMatchLabel[match.match_strength]}
                </span>
              </div>

              {characteristics.length > 0 ? (
                <>
                  <p className="k-semantic__sub">{t.semanticCharacteristicsHeading}</p>
                  <ul className="k-list">
                    {characteristics.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </>
              ) : null}

              {match.matched_cues.length > 0 ? (
                <p className="k-hint">
                  {t.semanticCuesPrefix}{" "}
                  {match.matched_cues.map((cue) => translateSemanticCue(cue, language)).join(", ")}
                </p>
              ) : null}

              <p className="k-semantic__guidance">
                <strong>{t.semanticGuidanceHeading}:</strong> {guidance}
              </p>
            </article>
          );
        })}
      </div>
    </section>
  );
}
