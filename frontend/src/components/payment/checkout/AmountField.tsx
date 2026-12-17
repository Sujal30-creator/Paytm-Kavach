import type { Copy } from "@/lib/copy";
import { formatMoneyDisplay, normalizeInrInput, type MoneyInputReason } from "@/lib/money";

interface AmountFieldProps {
  copy: Copy;
  id: string;
  label: string;
  hint: string;
  value: string;
  onChange: (value: string) => void;
  problem: MoneyInputReason | null;
  disabled: boolean;
  /** Optional: lets a form check the value when the customer leaves the field. */
  onBlur?: () => void;
}

/**
 * A rupee amount input. What the customer types is never reformatted while they type, so the caret never jumps.
 * The strict parser runs only to show a non-destructive preview ("Will be checked as ₹4,999") and on submit.
 */
export function AmountField({ copy, id, label, hint, value, onChange, problem, disabled, onBlur }: AmountFieldProps) {
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const previewId = `${id}-preview`;
  const parsed = value.trim() ? normalizeInrInput(value) : null;
  const preview = parsed?.ok && !problem ? formatMoneyDisplay(parsed.normalized, "INR") : null;
  const describedBy = [hintId, preview ? previewId : null, problem ? errorId : null].filter(Boolean).join(" ");
  return (
    <div className="k-field">
      <label htmlFor={id} className="k-label">
        {label}
      </label>
      <div className={`k-money${problem ? " is-invalid" : ""}${disabled ? " is-disabled" : ""}`}>
        <span className="k-money__symbol" aria-hidden="true">
          ₹
        </span>
        <input
          id={id}
          className="k-money__input"
          type="text"
          inputMode="decimal"
          autoComplete="off"
          spellCheck={false}
          value={value}
          disabled={disabled}
          placeholder="0"
          aria-invalid={problem ? true : undefined}
          aria-describedby={describedBy}
          onChange={(event) => onChange(event.target.value)}
          onBlur={onBlur}
        />
      </div>
      <p id={hintId} className="k-hint">
        {hint}
      </p>
      {preview ? (
        <p id={previewId} className="k-hint k-hint--strong">
          {copy.checkout.amountPreview(preview)}
        </p>
      ) : null}
      {problem ? (
        <p id={errorId} className="k-field__error" role="alert">
          {copy.errors.amount[problem]}
        </p>
      ) : null}
    </div>
  );
}
