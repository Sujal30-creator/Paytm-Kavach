import { ChevronDownIcon } from "@/components/Icons";
import type { Copy } from "@/lib/copy";
import { moneyText, type AnalysisView } from "@/lib/analysisView";
interface PanelProps {
  copy: Copy;
  view: AnalysisView;
}
/**
 * "How did Kavach find this?" Passages the analysis relied on, and the passage behind each amount. Everything is
 * plain text. A passage is called "found in your message" only when the backend says so.
 */
export function EvidencePanel({ copy, view }: PanelProps) {
  const t = copy.analysis.evidence;
  const rolesText = copy.analysis.breakdown.roles;
  if (view.evidence.length === 0 && view.amountEvidence.length === 0) {
    return (
      <details className="k-disclosure">
        <summary className="k-disclosure__summary">
          <span>{t.title}</span>
          <ChevronDownIcon aria-hidden="true" focusable="false" />
        </summary>
        <p className="k-muted">{t.empty}</p>
      </details>
    );
  }
  return (
    <details className="k-disclosure">
      <summary className="k-disclosure__summary">
        <span>{t.title}</span>
        <ChevronDownIcon aria-hidden="true" focusable="false" />
      </summary>
      <p className="k-muted">{t.lead}</p>
      {view.evidence.length > 0 ? (
        <>
          <h3 className="k-h4">{t.quotes}</h3>
          <ul className="k-evidence">
            {view.evidence.map((row, index) => (
              <li key={index}>
                <q className="k-evidence__quote">{row.text}</q>
                <span className={`k-chip k-chip--${row.state === "found" ? "neutral" : "warning"}`}>{t[row.state === "found" ? "found" : row.state === "not_found" ? "not_found" : "unchecked"]}</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {view.amountEvidence.length > 0 ? (
        <>
          <h3 className="k-h4">{t.amounts}</h3>
          <ul className="k-evidence">
            {view.amountEvidence.map((row, index) => (
              <li key={index}>
                <span className="k-evidence__amount">
                  {row.possibleOnly ? copy.analysis.breakdown.possible : rolesText[row.role]}: {moneyText(row.amount, row.currency)}
                </span>
                <q className="k-evidence__quote">{row.evidenceText}</q>
                <span className="k-hint">{copy.analysis.breakdown.grounding[row.grounding]}</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      <p className="k-hint">{t.redactionNote}</p>
    </details>
  );
}
/** What kind of analysis this was, where it was processed and how long the result is kept. Uses the response metadata only. */
export function TransparencyPanel({ copy, view }: PanelProps) {
  const t = copy.analysis.transparency;
  const info = view.transparency;
  return (
    <details className="k-disclosure">
      <summary className="k-disclosure__summary">
        <span>{t.title}</span>
        <ChevronDownIcon aria-hidden="true" focusable="false" />
      </summary>
      <ul className="k-list">
        <li>{info.demonstration ? t.mock : t.live}</li>
        <li>{info.externalProcessing ? t.external : t.internal}</li>
        <li>{info.durable ? t.durable : t.ephemeral}</li>
        {info.retentionHours !== null ? <li>{t.retention(info.retentionHours)}</li> : null}
        {info.inputType === "image" ? <li>{t.image}</li> : null}
        <li>{t.noVerification}</li>
        <li>{t.synthetic}</li>
      </ul>
    </details>
  );
}
