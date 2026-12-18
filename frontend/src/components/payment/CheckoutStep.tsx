import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import { formatMoneyDisplay, type MoneyInputReason } from "@/lib/money";
import type { BaselineState } from "@/lib/paymentBaseline";
import type { AnalysisResponse, DemoMerchant, Language } from "@/lib/types";
import { AmountField } from "./checkout/AmountField";
import { ProfilePicker, type ProfileState } from "./checkout/ProfilePicker";
import { RecipientPicker, type DirectoryState, type RecipientMode } from "./checkout/RecipientPicker";
import { RequestSummary } from "./checkout/RequestSummary";
import type { PersonaSummary } from "@/lib/anomalyTypes";
import { PROTECTION_CHECK_COPY } from "@/lib/protectionCheckCopy";
import type { SimulatedActionKind } from "@/lib/protectionCheckTypes";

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
  profiles?: PersonaSummary[];
  profileState?: ProfileState;
  selectedProfileId?: string;
  onSelectProfile?: (profileId: string) => void;
  onRetryProfiles?: () => void;
  onLoadAnomalyDemo?: () => void;
  simulatedAction?: SimulatedActionKind;
  onSimulatedActionChange?: (action: SimulatedActionKind) => void;
  /** A sample's synthetic demo suggestion. It is applied only when the customer presses its button. */
  suggestion: {
    amountText: string;
    merchantName: string;
    onUse: () => void;
    /** A guided scenario's own explanation and extra settings (synthetic profile, payment action). */
    lead?: string;
    extras?: string[];
  } | null;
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
  profiles = [],
  profileState = "ready",
  selectedProfileId = "",
  onSelectProfile,
  onRetryProfiles,
  onLoadAnomalyDemo,
  simulatedAction = "pay_debit",
  onSimulatedActionChange,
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
              <p className="k-hint">{suggestion.lead ?? t.suggestionLead}</p>
              <p className="k-suggestion__value">{t.suggestionBody(suggestion.amountText, suggestion.merchantName)}</p>
              {suggestion.extras?.length ? (
                <ul className="k-suggestion__extras">
                  {suggestion.extras.map((line) => (
                    <li key={line}>{line}</li>
                  ))}
                </ul>
              ) : null}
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
          {onSelectProfile && onRetryProfiles ? (
            <ProfilePicker
              language={language}
              profiles={profiles}
              profileState={profileState}
              selectedProfileId={selectedProfileId}
              onSelectProfile={onSelectProfile}
              onRetryProfiles={onRetryProfiles}
              onLoadDemoScenario={onLoadAnomalyDemo}
              disabled={busy}
            />
          ) : null}
          {onSimulatedActionChange ? (
            <fieldset className="k-intent-fieldset" disabled={busy}>
              <legend className="k-h3">{PROTECTION_CHECK_COPY[language].checkoutActionLegend}</legend>
              <p className="k-hint">{PROTECTION_CHECK_COPY[language].checkoutActionLead}</p>
              <div className="k-intent-options">
                {(["pay_debit", "approve_collect_debit", "check_only"] as const).map((kind) => {
                  const opt = PROTECTION_CHECK_COPY[language].actionOptions[kind];
                  const selected = simulatedAction === kind;
                  return (
                    <label
                      key={kind}
                      className={`k-intent-option${selected ? " is-selected" : ""}`}
                    >
                      <input
                        type="radio"
                        name="simulated_payment_action"
                        value={kind}
                        checked={selected}
                        onChange={() => onSimulatedActionChange(kind)}
                      />
                      <span className="k-pick__text">
                        <strong>{opt.title}</strong>
                        <small>{opt.hint}</small>
                      </span>
                    </label>
                  );
                })}
              </div>
            </fieldset>
          ) : null}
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
