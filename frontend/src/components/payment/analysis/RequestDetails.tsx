import type { Copy } from "@/lib/copy";
import { moneyText, type AnalysisView } from "@/lib/analysisView";
import { translateDeadline } from "@/lib/analysisTextHi";
import { labelPurpose } from "@/lib/labels";
import type { AnalysisResponse, Language } from "@/lib/types";
interface RequestDetailsProps {
  copy: Copy;
  language: Language;
  analysis: AnalysisResponse;
  view: AnalysisView;
}
const CATEGORY_KEYS = [
  "utility_bill",
  "bank_or_wallet_notice",
  "merchant_or_service_charge",
  "personal_payment_request",
  "kyc_or_account_update",
  "prize_refund_or_offer",
  "other_financial",
  "not_financial",
  "cannot_determine",
] as const;
const LANGUAGE_KEYS = ["en", "hi", "hinglish", "other", "unknown"] as const;
function pick<T extends string>(keys: readonly T[], value: string): T | null {
  return (keys as readonly string[]).includes(value) ? (value as T) : null;
}
/** What the request claims: who is asking, for what, and by when. Claims are labelled as such, never as verified. */
export function RequestDetails({ copy, language, analysis, view }: RequestDetailsProps) {
  const t = copy.analysis;
  const result = analysis.result;
  const categoryKey = pick(CATEGORY_KEYS, result.message_category);
  const languageKey = pick(LANGUAGE_KEYS, result.detected_language);
  const recipient = view.claimedRecipient;
  return (
    <section className="k-card" aria-labelledby="details-heading">
      <h2 id="details-heading" className="k-h3">
        {t.details.title}
      </h2>
      <dl className="k-facts k-facts--stacked">
        <div>
          <dt>{t.details.purpose}</dt>
          <dd>{view.purpose ? labelPurpose(view.purpose, language) : t.notStated}</dd>
        </div>
        <div>
          <dt>{t.details.organisation}</dt>
          <dd className="k-facts__wrap">{view.claimedOrganisation ?? t.notStated}</dd>
        </div>
        <div>
          <dt>{t.details.recipient}</dt>
          <dd className="k-facts__wrap">{recipient?.name ?? t.notStated}</dd>
        </div>
        {recipient?.handle ? (
          <div>
            <dt>{t.details.handle}</dt>
            <dd className="k-facts__wrap">{recipient.handle}</dd>
          </div>
        ) : null}
        <div>
          <dt>{t.details.category}</dt>
          <dd>{categoryKey ? t.categories[categoryKey] : t.unknown}</dd>
        </div>
        {view.deadlines.length > 0 ? (
          <div>
            <dt>{t.details.deadline}</dt>
            <dd className="k-facts__wrap">
              {view.deadlines.map((d) => translateDeadline(d, language)).join(", ")}
            </dd>
          </div>
        ) : null}
        <div>
          <dt>{t.details.language}</dt>
          <dd>{languageKey ? t.languages[languageKey] : t.unknown}</dd>
        </div>
      </dl>
      {recipient || view.claimedOrganisation ? <p className="k-hint">{t.details.claimedNote}</p> : null}
    </section>
  );
}
interface AmountBreakdownProps {
  copy: Copy;
  view: AnalysisView;
}
/** Every amount the backend listed, each with the role the backend gave it. Nothing is added up or compared. */
export function AmountBreakdown({ copy, view }: AmountBreakdownProps) {
  const t = copy.analysis.breakdown;
  if (!view.showBreakdown) return null;
  return (
    <section className="k-card" aria-labelledby="breakdown-heading">
      <h2 id="breakdown-heading" className="k-h3">
        {t.title}
      </h2>
      <ul className="k-breakdown">
        {view.breakdown.map((row, index) => (
          <li key={index} className="k-breakdown__row">
            <span className="k-breakdown__role">
              {row.possibleOnly ? t.possible : t.roles[row.role]}
              {row.grounding !== "grounded" ? <small>{t.grounding[row.grounding]}</small> : null}
            </span>
            <span className="k-amount k-amount--md k-breakdown__amount">{moneyText(row.amount, row.currency)}</span>
            {row.role === "already_paid" ? <small className="k-breakdown__note">{t.paidNote}</small> : null}
            {row.currencyUnclear ? <small className="k-breakdown__note">{t.currencyUnclear}</small> : null}
          </li>
        ))}
      </ul>
      <p className="k-hint">{t.note}</p>
    </section>
  );
}
