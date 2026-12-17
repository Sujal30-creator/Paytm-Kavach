import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import { formatMoneyDisplay, type MoneyInputReason } from "@/lib/money";
import type { BaselineState } from "@/lib/paymentBaseline";
import type { AnalysisResponse, DemoMerchant, Language } from "@/lib/types";
import { AmountField } from "./checkout/AmountField";
import { RecipientPicker, type DirectoryState, type RecipientMode } from "./checkout/RecipientPicker";
import { RequestSummary } from "./checkout/RequestSummary";

interface CheckoutStepProps {
  copy: Copy;
  language: Language;
  analysis: AnalysisResponse;
  baseline: BaselineState;
  amount: string;
  onAmountChange: (value: string) => void;
  amountProblem: MoneyInputReason | null;
  /** Fill the amount with the settled baseline. Only offered when there is one, and only on the customer's click. */
  onUseBaseline: (amount: string) => void;
  recipientMode: RecipientMode;
  merchantId: string;
  handle: string;
  handleProblem: boolean;
  onRecipientChoose: (mode: RecipientMode, merchantId: string) => void;
  onHandleChange: (value: string) => void;
  merchants: DemoMerchant[];
  directory: DirectoryState;
  onReloadMerchants: () => void;
  /** A sample's synthetic demo suggestion. It is applied only when the customer presses its button. */
  suggestion: { amountText: string; merchantName: string; onUse: () => void } | null;
  busy: boolean;
  submitDisabled: boolean;
  onSubmit: () => void;
  onBack: () => void;
}

/**
 * Step 3: "Review your payment". The customer types the payment they are about to make, next to a summary of what
 * the request said. The main button only asks for an assessment. Nothing is paid and nothing is filled in for them.
 */
export function CheckoutStep({
  copy,
  language,
  analysis,
  baseline,
  amount,
  onAmountChange,
  amountProblem,
  onUseBaseline,
  recipientMode,
  merchantId,
  handle,
  handleProblem,
  onRecipientChoose,
  onHandleChange,
  merchants,
  directory,
  onReloadMerchants,
  suggestion,
  busy,
  submitDisabled,
  onSubmit,
  onBack,
}: CheckoutStepProps) {
  const t = copy.checkout;
  const settled = baseline.kind === "settled" ? baseline.baseline : null;
  return (
    <section className="k-panel k-panel--checkout" aria-labelledby="checkout-heading">
      <header className="k-panel__head">
        <h1 id="checkout-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
          {t.heading}
        </h1>
        <p className="k-muted">{t.lead}</p>
        <p className="k-chip k-chip--neutral k-chip--wrap">{t.demoNote}</p>
      </header>
      <div className="k-checkout">
        <div className="k-checkout__summary">
          <RequestSummary
            copy={copy}
            language={language}
            analysis={analysis}
            baseline={baseline}
            disabled={busy}
            onReviewAnalysis={onBack}
          />
        </div>
        <form
          className="k-checkout__form k-stack"
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            onSubmit();
          }}
        >
          <AmountField
            copy={copy}
            id="amount-input"
            label={t.amountLabel}
            hint={t.amountHint}
            value={amount}
            onChange={onAmountChange}
            problem={amountProblem}
            disabled={busy}
          />
          {settled ? (
            <div className="k-usebaseline">
              <Button
                variant="secondary"
                disabled={busy}
                onClick={() => onUseBaseline(settled.amount)}
              >
                {t.useAmount[settled.source](formatMoneyDisplay(settled.amount, settled.currency))}
              </Button>
              <p className="k-hint">{t.useAmountNote}</p>
            </div>
          ) : null}
          {suggestion ? (
            <div className="k-suggestion" role="group" aria-label={t.suggestionTitle}>
              <p className="k-chip k-chip--info">{t.suggestionTitle}</p>
              <p className="k-hint">{t.suggestionLead}</p>
              <p className="k-suggestion__value">{t.suggestionBody(suggestion.amountText, suggestion.merchantName)}</p>
              <Button variant="secondary" disabled={busy} onClick={suggestion.onUse}>
                {t.suggestionAction}
              </Button>
            </div>
          ) : null}
          <RecipientPicker
            copy={copy}
            mode={recipientMode}
            merchantId={merchantId}
            handle={handle}
            handleProblem={handleProblem}
            merchants={merchants}
            directory={directory}
            disabled={busy}
            onChoose={onRecipientChoose}
            onHandleChange={onHandleChange}
            onRetryDirectory={onReloadMerchants}
          />
          <div className="k-actions">
            <Button type="submit" variant="primary" size="lg" block loading={busy} disabled={submitDisabled}>
              {busy ? t.submitting : t.submit}
            </Button>
            <p className="k-hint k-hint--center">{t.submitNote}</p>
            <Button variant="secondary" block disabled={busy} onClick={onBack}>
              {t.back}
            </Button>
          </div>
        </form>
      </div>
    </section>
  );
}
