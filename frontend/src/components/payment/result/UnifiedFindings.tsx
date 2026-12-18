import { AlertCircleIcon, AlertTriangleIcon, CheckIcon, HelpCircleIcon } from "@/components/Icons";
import { formatMoneyDisplay } from "@/lib/money";
import { SCAM_COPY } from "@/lib/scamCopy";
import type { Language } from "@/lib/types";
import { UNIFIED_COPY } from "@/lib/unifiedCopy";
import type { CheckKey, Finding, UnifiedView } from "@/lib/unifiedAssessmentView";
import { AnomalyComparisonChart } from "./AnomalyComparisonChart";

function FindingBody({ finding, language }: { finding: Finding; language: Language }) {
  const t = UNIFIED_COPY[language];
  switch (finding.kind) {
    case "direction_conflict":
      return (
        <>
          <dl className="k-finding__pair">
            <div>
              <dt>{t.direction.expected}</dt>
              <dd>{finding.expectedLabel}</dd>
            </div>
            <div className="is-alert">
              <dt>{t.direction.proposed}</dt>
              <dd>{finding.proposedLabel}</dd>
            </div>
          </dl>
          <p>{t.direction.reason}</p>
          <p className="k-finding__next">{t.direction.next}</p>
        </>
      );
    case "lookalike_recipient": {
      const reference = finding.matchedReference ?? finding.expected ?? "";
      return (
        <>
          <dl className="k-finding__pair">
            <div>
              <dt>{t.lookalike.expected}</dt>
              <dd>{finding.expected ?? reference}</dd>
            </div>
            <div className="is-alert">
              <dt>{t.lookalike.selected}</dt>
              <dd>{finding.selected}</dd>
            </div>
          </dl>
          <p>
            {t.lookalike.reason(reference)}
            {finding.edits ? ` ${t.lookalike.edits(finding.edits)}.` : ""}
          </p>
          <p className="k-finding__next">{t.lookalike.next}</p>
        </>
      );
    }
    case "unusual_amount": {
      const money = (v: string) => formatMoneyDisplay(v, finding.currency);
      return (
        <>
          <p className="k-finding__synthetic">{t.syntheticDisclosure}</p>
          {finding.median ? (
            <p>
              {t.unusual.reason(money(finding.median), finding.sampleCount, money(finding.proposed))}
              {finding.ratio ? ` ${t.unusual.ratio(finding.ratio)}` : ""}
            </p>
          ) : null}
          {finding.scope === "overall" ? <p className="k-hint">{t.unusual.weakBaseline}</p> : null}
          {finding.median && finding.min && finding.max ? (
            <AnomalyComparisonChart
              language={language}
              currency={finding.currency}
              min={finding.min}
              max={finding.max}
              median={finding.median}
              proposed={finding.proposed}
            />
          ) : null}
          <p className="k-hint">{t.medianExplained}</p>
          <p className="k-finding__next">{t.unusual.next}</p>
        </>
      );
    }
    case "message_pressure": {
      const s = SCAM_COPY[language];
      const action = finding.recommendedAction
        ? language === "hi"
          ? (s.actionsHi[finding.recommendedAction] ?? t.message.next)
          : finding.recommendedAction
        : t.message.next;
      return (
        <>
          <p>{t.message.reason}</p>
          {finding.techniques.length ? (
            <ul className="k-finding__list">
              {finding.techniques.map((tech) => (
                <li key={tech.label}>
                  <strong>{s.techniques[tech.label as keyof typeof s.techniques] ?? tech.label}</strong>
                  {tech.evidence.length ? (
                    <span className="k-finding__evidence">
                      {" "}
                      {t.message.evidence}{" "}
                      {tech.evidence.map((e, i) => (
                        <q key={`${e}-${i}`}>
                          {e}
                        </q>
                      ))}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
          {finding.pattern ? (
            <p className="k-hint">{t.message.pattern(language === "hi" ? finding.pattern.titleHi : finding.pattern.title)}</p>
          ) : null}
          <p className="k-finding__next">{action}</p>
        </>
      );
    }
  }
}

export function findingTitle(finding: Finding, language: Language): string {
  return UNIFIED_COPY[language].titles[finding.kind];
}

/** "Why Kavach is asking you to review this": one compact card per distinct finding, most actionable first. */
export function UnifiedFindings({ unified, language }: { unified: UnifiedView; language: Language }) {
  const t = UNIFIED_COPY[language];
  if (!unified.findings.length) return null;
  return (
    <section className="k-findings" aria-labelledby="findings-heading">
      <h2 id="findings-heading" className="k-h3">
        {t.findingsHeading}
      </h2>
      <p className="k-hint">{t.findingsLead}</p>
      <ol className="k-findings__list">
        {unified.findings.map((finding) => (
          <li key={finding.kind} className={`k-finding k-finding--${finding.level}`} data-finding={finding.kind}>
            <div className="k-finding__head">
              <span className="k-finding__icon" aria-hidden="true">
                {finding.level === "high" ? <AlertTriangleIcon /> : <AlertCircleIcon />}
              </span>
              <h3 className="k-h4">{findingTitle(finding, language)}</h3>
              <span className={`k-chip k-chip--${finding.level === "high" ? "warning" : "neutral"}`}>
                {t.levelLabel[finding.level]}
              </span>
            </div>
            <FindingBody finding={finding} language={language} />
          </li>
        ))}
      </ol>
      <p className="k-hint">{t.notAccusation}</p>
    </section>
  );
}

const CHECK_ORDER: CheckKey[] = ["intent", "impersonation", "anomaly", "message"];

/** Which optional checks ran, found nothing, were unavailable or are still running. Not applicable checks are hidden. */
export function CheckStatusList({ unified, language }: { unified: UnifiedView; language: Language }) {
  const t = UNIFIED_COPY[language];
  const raised = new Set<CheckKey>(
    unified.findings.map((f) =>
      f.kind === "direction_conflict" ? "intent" : f.kind === "lookalike_recipient" ? "impersonation" : f.kind === "unusual_amount" ? "anomaly" : "message",
    ),
  );
  type ItemState = "raised" | "clear" | "unavailable" | "pending";
  const items: { key: CheckKey; state: ItemState }[] = [];
  for (const key of CHECK_ORDER) {
    if (raised.has(key)) items.push({ key, state: "raised" });
    else if (unified.clear.includes(key)) items.push({ key, state: "clear" });
    else if (unified.unavailable.includes(key)) items.push({ key, state: "unavailable" });
    else if (unified.pending.includes(key)) items.push({ key, state: "pending" });
  }
  if (!items.length) return null;
  return (
    <section className="k-checks" aria-labelledby="checks-heading">
      <h2 id="checks-heading" className="k-h4">
        {t.checksHeading}
      </h2>
      {unified.unavailable.length ? (
        <p className="k-checks__note" role="status">
          <HelpCircleIcon aria-hidden="true" /> {t.unavailableNote}
        </p>
      ) : null}
      <ul className="k-checks__list">
        {items.map(({ key, state }) => (
          <li key={key} className={`k-checks__item is-${state}`} data-check={key} data-state={state}>
            <span aria-hidden="true">
              {state === "raised" ? <AlertTriangleIcon /> : state === "clear" ? <CheckIcon /> : <HelpCircleIcon />}
            </span>
            <span className="k-checks__name">{t.checkName[key]}</span>
            <span className="k-checks__state">{t.checkState[state]}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
