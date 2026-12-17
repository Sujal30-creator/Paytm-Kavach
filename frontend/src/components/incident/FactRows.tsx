import { Amount } from "@/components/ui/Amount";
import { Button } from "@/components/ui/Button";
import type { IncidentCopy } from "@/lib/incidentCopy";
import { asksIntendedAmount, asksReportedAmount, type IntakeState } from "@/lib/incidentFacts";
import type { Provenance } from "@/lib/incidentTypes";
import { normalizeInrInput } from "@/lib/money";
import type { Language } from "@/lib/types";

export type FactStep = "status" | "category" | "sensitive" | "details";

interface FactRowsProps {
  t: IncidentCopy;
  state: IntakeState;
  language: Language;
  /** Where the intended amount came from: the server's label on a saved incident, or a local note before saving. */
  intendedProvenance: Provenance | null;
  linked: boolean;
  /** Show a "Change" button per row that returns to the matching question. */
  onEdit?: (step: FactStep) => void;
}

function money(text: string): string | null {
  const parsed = normalizeInrInput(text);
  return parsed.ok ? parsed.normalized : null;
}

function formatDate(value: string, language: Language): string {
  const parsed = Date.parse(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed)) return value;
  return new Intl.DateTimeFormat(language === "hi" ? "hi-IN" : "en-IN", { dateStyle: "long", timeZone: "UTC" }).format(parsed);
}

/**
 * The customer's answers, one row each, in plain words. Amounts are shown only when the customer reported a made
 * payment. Anything not given reads "Not provided": nothing is filled in on their behalf.
 */
export function FactRows({ t, state, language, intendedProvenance, linked, onEdit }: FactRowsProps) {
  const r = t.review.rows;
  const missing = t.review.sections.missing;
  const reported = asksReportedAmount(state.paymentStatus) ? money(state.reportedAmount) : null;
  const intended = asksIntendedAmount(state.paymentStatus) ? money(state.intendedAmount) : null;
  const row = (label: string, value: React.ReactNode, step: FactStep | null, extra?: React.ReactNode) => (
    <div className="k-factrow">
      <dt>{label}</dt>
      <dd>
        {value}
        {extra}
      </dd>
      {onEdit && step ? (
        <div className="k-factrow__edit">
          <Button variant="tertiary" onClick={() => onEdit(step)} aria-label={`${t.review.edit}: ${label}`}>
            {t.review.edit}
          </Button>
        </div>
      ) : null}
    </div>
  );
  const none = <span className="k-muted">{missing}</span>;
  return (
    <dl className="k-factrows">
      {row(r.status, state.paymentStatus ? t.status.options[state.paymentStatus].label : none, "status")}
      {row(r.category, state.category ? t.category.options[state.category].label : none, "category")}
      {row(
        r.problems,
        state.problems.length > 0 ? state.problems.map((problem) => t.category.problems[problem]).join(", ") : t.review.noneSelected,
        "category",
      )}
      {row(r.sensitive, state.sensitive ? t.sensitive.options[state.sensitive].label : none, "sensitive")}
      {state.sensitive === "yes"
        ? row(
            r.sharedTypes,
            state.sharedTypes.length > 0 ? state.sharedTypes.map((type) => t.sensitive.types[type]).join(", ") : none,
            "sensitive",
          )
        : null}
      {asksReportedAmount(state.paymentStatus)
        ? row(r.reported, reported ? <Amount amount={reported} currency="INR" size="md" /> : none, "details", reported ? (
            <small className="k-factrow__tag">{t.review.provenanceTag.customer_entered}</small>
          ) : null)
        : null}
      {asksIntendedAmount(state.paymentStatus)
        ? row(r.intended, intended ? <Amount amount={intended} currency="INR" size="md" /> : none, "details", intended && intendedProvenance ? (
            <small className="k-factrow__tag">{t.review.provenanceTag[intendedProvenance]}</small>
          ) : null)
        : null}
      {state.paymentStatus !== "not_made" ? row(r.method, t.details.methods[state.paymentMethod], "details") : null}
      {row(r.date, state.incidentDate ? formatDate(state.incidentDate, language) : none, "details")}
      {row(r.description, state.description.trim() ? <span className="k-factrow__note">{state.description}</span> : none, "details")}
      {linked ? row(r.link, t.review.linkYes, null) : null}
    </dl>
  );
}
