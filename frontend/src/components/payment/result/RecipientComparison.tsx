import type { Copy } from "@/lib/copy";
import type { AssessmentView } from "@/lib/assessmentView";
import type { RecipientSummary } from "@/lib/types";

interface RecipientComparisonProps {
  copy: Copy;
  view: AssessmentView;
  /** The handle the customer typed, kept in memory only. The backend never returns it. */
  typedHandle: string | null;
  prominent: boolean;
}

const DEVANAGARI = /[\u0900-\u097F]/;

function Party({ copy, party, empty, typedHandle }: { copy: Copy; party: RecipientSummary | null; empty: string; typedHandle?: string | null }) {
  const t = copy.result;
  if (!party) return <span className="k-party__name k-party__name--muted">{empty}</span>;
  const kindLabel = party.kind === "merchant" ? "" : t.recipientKind[party.kind];
  return (
    <span className="k-party">
      {party.display_name ? (
        <span className="k-party__name" lang={DEVANAGARI.test(party.display_name) ? "hi" : undefined}>
          {party.display_name}
        </span>
      ) : null}
      {kindLabel ? <span className={party.display_name ? "k-hint" : "k-party__name"}>{kindLabel}</span> : null}
      {typedHandle && party.kind !== "merchant" ? (
        <span className="k-hint">
          {t.recipientTyped}: <span className="k-party__handle">{typedHandle}</span>
        </span>
      ) : null}
    </span>
  );
}

/**
 * Who the request named and who the customer selected, with the backend's recipient status. The strongest claim is
 * "Matches a synthetic demo directory entry". Nothing here says verified, genuine or safe.
 */
export function RecipientComparison({ copy, view, typedHandle, prominent }: RecipientComparisonProps) {
  const t = copy.result;
  const { recipient } = view;
  const tone =
    recipient.severity === "strong" ? "critical" : recipient.severity === "review" ? "warning" : "neutral";
  return (
    <section
      className={`k-recipientcmp k-recipientcmp--${tone}${prominent ? " is-prominent" : ""}`}
      aria-labelledby="recipient-heading"
    >
      <div className="k-recipientcmp__head">
        <h2 id="recipient-heading" className="k-h3">
          {t.recipientTitle}
        </h2>
        <span className={`k-chip k-chip--${tone === "neutral" ? "neutral" : tone}`}>
          {t.recipientStatus[recipient.status] ?? t.recipientStatus.not_comparable}
        </span>
      </div>
      <dl className="k-recipientcmp__rows">
        <div>
          <dt>{t.recipientExpected}</dt>
          <dd>
            <Party copy={copy} party={recipient.expected} empty={t.recipientNobody} />
          </dd>
        </div>
        <div>
          <dt>{t.recipientProposed}</dt>
          <dd>
            <Party copy={copy} party={recipient.proposed} empty={t.recipientNotChosen} typedHandle={typedHandle} />
          </dd>
        </div>
      </dl>
      <p className="k-recipientcmp__reason">{t.recipientReason[recipient.reason]}</p>
    </section>
  );
}
