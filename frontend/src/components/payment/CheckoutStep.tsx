import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import type { MoneyInputReason } from "@/lib/money";
import type { DemoMerchant } from "@/lib/types";

interface CheckoutStepProps {
  copy: Copy;
  amount: string;
  onAmountChange: (value: string) => void;
  amountProblem: MoneyInputReason | null;
  merchantId: string;
  onMerchantChange: (merchantId: string) => void;
  merchants: DemoMerchant[];
  directoryFailed: boolean;
  onReloadMerchants: () => void;
  handle: string;
  onHandleChange: (value: string) => void;
  /** A sample's suggested payment. It is only applied when the customer presses the button. */
  suggestion: { amountText: string; merchantName: string; onUse: () => void } | null;
  busy: boolean;
  submitDisabled: boolean;
  onSubmit: () => void;
  onBack: () => void;
}

export function CheckoutStep({
  copy,
  amount,
  onAmountChange,
  amountProblem,
  merchantId,
  onMerchantChange,
  merchants,
  directoryFailed,
  onReloadMerchants,
  handle,
  onHandleChange,
  suggestion,
  busy,
  submitDisabled,
  onSubmit,
  onBack,
}: CheckoutStepProps) {
  const t = copy.checkout;
  return (
    <section className="k-panel" aria-labelledby="checkout-heading">
      <h1 id="checkout-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
        {t.heading}
      </h1>
      <p className="k-muted">{t.lead}</p>

      {suggestion ? (
        <div className="k-suggestion">
          <p className="k-label">{t.suggestionTitle}</p>
          <p className="k-suggestion__value">{t.suggestionBody(suggestion.amountText, suggestion.merchantName)}</p>
          <Button variant="secondary" disabled={busy} onClick={suggestion.onUse}>
            {t.suggestionAction}
          </Button>
        </div>
      ) : null}

      <form
        className="k-stack"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
      >
        <div className="k-field">
          <label htmlFor="amount-input" className="k-label">
            {t.amountLabel}
          </label>
          <input
            id="amount-input"
            className="k-input k-input--money"
            type="text"
            inputMode="decimal"
            autoComplete="off"
            value={amount}
            disabled={busy}
            placeholder="₹ 0.00"
            aria-invalid={amountProblem ? true : undefined}
            aria-describedby={amountProblem ? "amount-error amount-hint" : "amount-hint"}
            onChange={(event) => onAmountChange(event.target.value)}
          />
          <p id="amount-hint" className="k-hint">
            {t.amountHint}
          </p>
          {amountProblem ? (
            <p id="amount-error" className="k-field__error" role="alert">
              {copy.errors.amount[amountProblem]}
            </p>
          ) : null}
        </div>

        <div className="k-field">
          <label htmlFor="recipient-select" className="k-label">
            {t.recipientLabel}
          </label>
          <select
            id="recipient-select"
            className="k-select"
            value={merchantId}
            disabled={busy}
            onChange={(event) => onMerchantChange(event.target.value)}
          >
            <option value="">{t.recipientPlaceholder}</option>
            {merchants.map((merchant) => (
              <option key={merchant.merchant_id} value={merchant.merchant_id}>
                {merchant.display_name}
              </option>
            ))}
          </select>
          {directoryFailed ? (
            <Alert
              tone="warning"
              action={
                <Button variant="secondary" disabled={busy} onClick={onReloadMerchants}>
                  {t.retryRecipients}
                </Button>
              }
            >
              {copy.errors.unavailable}
            </Alert>
          ) : null}
        </div>

        <div className="k-field">
          <label htmlFor="handle-input" className="k-label">
            {t.handleLabel}
          </label>
          <input
            id="handle-input"
            className="k-input"
            type="text"
            autoComplete="off"
            value={handle}
            disabled={busy}
            placeholder="name@kavachdemo"
            onChange={(event) => onHandleChange(event.target.value)}
          />
        </div>

        <div className="k-actions">
          <Button type="submit" variant="primary" size="lg" block loading={busy} disabled={submitDisabled}>
            {busy ? t.submitting : t.submit}
          </Button>
          <Button variant="secondary" block disabled={busy} onClick={onBack}>
            {t.back}
          </Button>
        </div>
      </form>
    </section>
  );
}
