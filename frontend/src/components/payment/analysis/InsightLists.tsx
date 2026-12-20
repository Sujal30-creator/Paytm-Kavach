import type { Copy } from "@/lib/copy";
import type { AnalysisView } from "@/lib/analysisView";
import { translateAnalysisLine } from "@/lib/analysisTextHi";
import type { Language } from "@/lib/types";
import { Button } from "@/components/ui/Button";
interface InsightProps {
  copy: Copy;
  language?: Language;
  view: AnalysisView;
  /** Shown when the explanation is not in the interface language. */
  showLanguageNote?: boolean;
  reAnalyseLabel?: string;
  onReAnalyseInLanguage?: () => void;
}
export function Explanation({
  copy,
  language = "en",
  view,
  showLanguageNote,
  reAnalyseLabel,
  onReAnalyseInLanguage,
}: InsightProps) {
  const t = copy.analysis;
  const explanation = view.explanation ? translateAnalysisLine(view.explanation, language) : view.explanation;
  return (
    <section className="k-card" aria-labelledby="explanation-heading">
      <h2 id="explanation-heading" className="k-h3">
        {t.explanation.title}
      </h2>
      <p className="k-explanation">{explanation}</p>
      {showLanguageNote ? (
        <div className="k-langnote">
          <p className="k-hint">{t.backendTextNote}</p>
          {onReAnalyseInLanguage && reAnalyseLabel ? (
            <Button variant="tertiary" onClick={onReAnalyseInLanguage}>
              {reAnalyseLabel}
            </Button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
const KNOWN_INDICATORS = [
  "amount_ambiguous",
  "requested_amount_ungrounded",
  "recipient_unclear",
  "organisation_unclear",
  "purpose_unclear",
  "multiple_possible_intents",
  "mixed_language",
] as const;
function List({ items }: { items: string[] }) {
  return (
    <ul className="k-list">
      {items.map((item, index) => (
        <li key={index}>{item}</li>
      ))}
    </ul>
  );
}
/**
 * What the request leaves out and what to be careful about. Direct observations and Kavach's inferences are kept
 * apart and labelled. Nothing here is a verdict, and none of it is shown in alarm colours.
 */
export function FactsAndConcerns({ copy, language = "en", view }: InsightProps) {
  const t = copy.analysis;
  const translateList = (items: string[]) => items.map((item) => translateAnalysisLine(item, language));
  const observedFacts = translateList(view.observedFacts);
  const missingInformation = translateList(view.missingInformation);
  const inferredConcerns = translateList(view.inferredConcerns);
  const indicators = view.ambiguityIndicators.map((code) =>
    (KNOWN_INDICATORS as readonly string[]).includes(code)
      ? t.indicators[code as (typeof KNOWN_INDICATORS)[number]]
      : t.indicators.fallback,
  );
  const uniqueIndicators = [...new Set(indicators)];
  const hasAnything =
    observedFacts.length > 0 ||
    missingInformation.length > 0 ||
    uniqueIndicators.length > 0 ||
    view.urgency.length > 0 ||
    inferredConcerns.length > 0;
  if (!hasAnything) return null;
  return (
    <section className="k-card" aria-labelledby="facts-heading">
      <h2 id="facts-heading" className="k-h3">
        {t.facts.observedTitle}
      </h2>
      {observedFacts.length > 0 ? <List items={observedFacts} /> : null}
      {missingInformation.length > 0 ? (
        <>
          <h3 className="k-h4">{t.facts.missingTitle}</h3>
          <List items={missingInformation} />
        </>
      ) : null}
      {uniqueIndicators.length > 0 ? (
        <>
          <h3 className="k-h4">{t.facts.unclearTitle}</h3>
          <List items={uniqueIndicators} />
        </>
      ) : null}
      {view.urgency.length > 0 ? (
        <>
          <h3 className="k-h4">{t.facts.urgencyTitle}</h3>
          <List items={view.urgency} />
        </>
      ) : null}
      {inferredConcerns.length > 0 ? (
        <>
          <h3 className="k-h4">{t.facts.concernsTitle}</h3>
          <p className="k-hint">{t.facts.concernsNote}</p>
          <List items={inferredConcerns} />
        </>
      ) : null}
    </section>
  );
}
export function NextSteps({ copy, language = "en", view }: InsightProps) {
  const t = copy.analysis;
  if (view.nextSteps.length === 0) return null;
  const steps = view.nextSteps.map((step) => translateAnalysisLine(step, language));
  return (
    <section className="k-card" aria-labelledby="next-heading">
      <h2 id="next-heading" className="k-h3">
        {t.next.title}
      </h2>
      <List items={steps} />
    </section>
  );
}
