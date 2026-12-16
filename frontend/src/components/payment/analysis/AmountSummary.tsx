import { Alert } from "@/components/ui/Alert";
import { Amount } from "@/components/ui/Amount";
import type { Copy } from "@/lib/copy";
import { moneyText, type AnalysisView, type RequestKind } from "@/lib/analysisView";
interface AmountSummaryProps {
  copy: Copy;
  view: AnalysisView;
}
/**
 * The requested amount and where it came from. The amount is exactly what the backend named as requested. When
 * there are competing amounts there is no requested amount here: the possible amounts are listed without choosing one.
 * An amount that needs confirmation is never shown as settled, and none is called verified.
 */
export function AmountSummary({ copy, view }: AmountSummaryProps) {
  const t = copy.analysis;
  const amount = view.requestedAmount;
  const tone = view.needsConfirmation ? "warning" : "neutral";
  const possible = view.breakdown.filter((row) => row.possibleOnly);
  return (
    <section className={`k-card k-amountcard k-amountcard--${tone}`} aria-labelledby="amount-heading">
      <h2 id="amount-heading" className="k-h3">
        {t.amount.title}
      </h2>
      {amount ? (
        <>
          <Amount amount={amount.amount} currency={amount.currency} size="xl" />
          {amount.currencyUnclear ? <p className="k-hint">{t.breakdown.currencyUnclear}</p> : null}
        </>
      ) : (
        <span className="k-amount k-amount--xl k-amount--muted">{t.amount.none}</span>
      )}
      <p className="k-amountcard__source">{t.amount.source[view.amountSituation]}</p>
      {view.amountSituation === "ambiguous" ? (
        <>
          <p className="k-muted">{t.amount.ambiguousLead}</p>
          {possible.length > 0 ? (
            <ul className="k-possible">
              {possible.map((row, index) => (
                <li key={index}>
                  <span className="k-label">{t.breakdown.possible}</span>
                  <span className="k-amount k-amount--lg">{moneyText(row.amount, row.currency)}</span>
                </li>
              ))}
            </ul>
          ) : null}
        </>
      ) : null}
      {view.needsConfirmation ? <Alert tone="warning">{t.amount.confirmNote}</Alert> : null}
      {!view.needsConfirmation && amount ? <p className="k-hint">{t.amount.notVerified}</p> : null}
    </section>
  );
}
interface KindNoticeProps {
  copy: Copy;
  kind: Exclude<RequestKind, "payment_request">;
  children?: React.ReactNode;
}
/** Explains a result that is not an ordinary payment request. It never calls a message fraud. */
export function KindNotice({ copy, kind, children }: KindNoticeProps) {
  const entry = copy.analysis.kind[kind];
  const tone = kind === "sensitive_request" ? "warning" : "neutral";
  return (
    <section className={`k-card k-amountcard k-amountcard--${tone}`} aria-labelledby="kind-heading">
      <h2 id="kind-heading" className="k-h3">
        {entry.title}
      </h2>
      <p>{entry.body}</p>
      {children}
    </section>
  );
}
