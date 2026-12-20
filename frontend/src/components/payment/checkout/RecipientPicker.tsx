import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import type { DemoMerchant } from "@/lib/types";

export type RecipientMode = "none" | "merchant" | "handle";
export type DirectoryState = "loading" | "ready" | "failed";

interface RecipientPickerProps {
  copy: Copy;
  mode: RecipientMode;
  merchantId: string;
  handle: string;
  handleProblem: boolean;
  merchants: DemoMerchant[];
  directory: DirectoryState;
  disabled: boolean;
  onChoose: (mode: RecipientMode, merchantId: string) => void;
  onHandleChange: (handle: string) => void;
  onRetryDirectory: () => void;
}

const DEVANAGARI = /[\u0900-\u097F]/;
const CATEGORY_KEYS = ["electricity", "water", "gas", "broadband", "education", "local_retail"] as const;

/**
 * The payee the customer is about to pay: nobody, one of the synthetic directory merchants (from the backend), or a
 * typed demo handle, rendered as a compact dropdown select. Nothing is preselected, not even the recipient named
 * in the request. Choosing a merchant only means the check can compare directory entries.
 */
export function RecipientPicker({
  copy,
  mode,
  merchantId,
  handle,
  handleProblem,
  merchants,
  directory,
  disabled,
  onChoose,
  onHandleChange,
  onRetryDirectory,
}: RecipientPickerProps) {
  const t = copy.checkout;
  const category = (value: string) =>
    (CATEGORY_KEYS as readonly string[]).includes(value)
      ? t.categories[value as (typeof CATEGORY_KEYS)[number]]
      : t.categories.other;

  const selectedValue =
    mode === "merchant" && merchantId
      ? `merchant:${merchantId}`
      : mode === "handle"
        ? "handle"
        : "none";

  const selectedMerchant =
    mode === "merchant" ? merchants.find((m) => m.merchant_id === merchantId) ?? null : null;

  function handleSelectChange(nextValue: string) {
    if (nextValue === "handle") {
      onChoose("handle", "");
      return;
    }
    if (nextValue.startsWith("merchant:")) {
      onChoose("merchant", nextValue.slice("merchant:".length));
      return;
    }
    onChoose("none", "");
  }

  return (
    <fieldset className="k-recipients" disabled={disabled}>
      <legend className="k-h3">{t.recipientTitle}</legend>
      <p className="k-hint">{t.recipientLead}</p>

      <div className="k-field">
        <label htmlFor="recipient-select" className="k-sr-only">
          {t.recipientTitle}
        </label>
        <select
          id="recipient-select"
          name="recipient"
          className="k-input"
          value={selectedValue}
          disabled={disabled}
          onChange={(event) => handleSelectChange(event.target.value)}
        >
          <option value="none">
            {t.recipientNone} — {t.recipientNoneHint}
          </option>
          {merchants.map((merchant) => (
            <option
              key={merchant.merchant_id}
              value={`merchant:${merchant.merchant_id}`}
              lang={DEVANAGARI.test(merchant.display_name) ? "hi" : undefined}
            >
              {merchant.display_name} ({category(merchant.category)} · {merchant.synthetic_payment_handle})
            </option>
          ))}
          <option value="handle">
            {t.recipientHandleOption} — {t.recipientHandleHint}
          </option>
        </select>
      </div>

      {directory === "loading" ? (
        <p className="k-hint" role="status">
          {t.directoryLoading}
        </p>
      ) : null}

      {selectedMerchant ? (
        <p className="k-hint">
          {category(selectedMerchant.category)} ·{" "}
          <span className="k-pick__handle">{selectedMerchant.synthetic_payment_handle}</span>
        </p>
      ) : null}

      {mode === "handle" ? (
        <div className="k-field">
          <label htmlFor="handle-input" className="k-label">
            {t.handleLabel}
          </label>
          <input
            id="handle-input"
            className="k-input"
            type="text"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={120}
            value={handle}
            placeholder="name@kavachdemo"
            aria-invalid={handleProblem ? true : undefined}
            aria-describedby={handleProblem ? "handle-hint handle-error" : "handle-hint"}
            onChange={(event) => onHandleChange(event.target.value)}
          />
          <p id="handle-hint" className="k-hint">
            {t.handleHint}
          </p>
          {handleProblem ? (
            <p id="handle-error" className="k-field__error" role="alert">
              {t.handleEmpty}
            </p>
          ) : null}
        </div>
      ) : null}

      {directory === "failed" ? (
        <Alert
          tone="warning"
          action={
            <Button variant="secondary" onClick={onRetryDirectory}>
              {t.retryRecipients}
            </Button>
          }
        >
          {t.directoryFailed}
        </Alert>
      ) : null}
      {directory === "ready" ? <p className="k-hint">{t.directoryNotice}</p> : null}
    </fieldset>
  );
}
