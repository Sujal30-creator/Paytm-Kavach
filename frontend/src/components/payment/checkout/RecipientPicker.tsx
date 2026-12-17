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
 * typed demo handle. Nothing is preselected, not even the recipient named in the request. There are no "verified"
 * badges: choosing a merchant only means the check can compare directory entries.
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
  return (
    <fieldset className="k-recipients" disabled={disabled}>
      <legend className="k-h3">{t.recipientTitle}</legend>
      <p className="k-hint">{t.recipientLead}</p>
      <div className="k-choicelist">
        <label className={`k-pick${mode === "none" ? " is-selected" : ""}`}>
          <input type="radio" name="recipient" checked={mode === "none"} onChange={() => onChoose("none", "")} />
          <span className="k-pick__text">
            <strong>{t.recipientNone}</strong>
            <small>{t.recipientNoneHint}</small>
          </span>
        </label>
        {directory === "loading" ? (
          <p className="k-hint" role="status">
            {t.directoryLoading}
          </p>
        ) : null}
        {merchants.map((merchant) => {
          const selected = mode === "merchant" && merchantId === merchant.merchant_id;
          return (
            <label key={merchant.merchant_id} className={`k-pick${selected ? " is-selected" : ""}`}>
              <input
                type="radio"
                name="recipient"
                value={merchant.merchant_id}
                checked={selected}
                onChange={() => onChoose("merchant", merchant.merchant_id)}
              />
              <span className="k-pick__text">
                <strong lang={DEVANAGARI.test(merchant.display_name) ? "hi" : undefined}>{merchant.display_name}</strong>
                <small>
                  {category(merchant.category)} · <span className="k-pick__handle">{merchant.synthetic_payment_handle}</span>
                </small>
              </span>
            </label>
          );
        })}
        <label className={`k-pick${mode === "handle" ? " is-selected" : ""}`}>
          <input type="radio" name="recipient" checked={mode === "handle"} onChange={() => onChoose("handle", "")} />
          <span className="k-pick__text">
            <strong>{t.recipientHandleOption}</strong>
            <small>{t.recipientHandleHint}</small>
          </span>
        </label>
      </div>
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
