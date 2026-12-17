"use client";
import { useId, useState } from "react";
import { AmountField } from "@/components/payment/checkout/AmountField";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import type { IncidentCopy } from "@/lib/incidentCopy";
import {
  asksIntendedAmount,
  asksReportedAmount,
  countChars,
  incidentDateBounds,
  MAX_DESCRIPTION_CHARS,
  problemsAllowed,
  toggle,
  withPaymentStatus,
  withSensitive,
  type FactProblems,
  type IntakeState,
} from "@/lib/incidentFacts";
import {
  INCIDENT_CATEGORIES,
  PAYMENT_METHODS,
  PAYMENT_STATUSES,
  SENSITIVE_SHARING,
  SHARED_INFO_TYPES,
  type IncidentCategory,
  type ProtectionPlan,
} from "@/lib/incidentTypes";
import { formatMoneyDisplay, normalizeInrInput } from "@/lib/money";
import type { Language } from "@/lib/types";
import { CheckGroup, RadioGroup } from "./ChoiceGroup";

interface StepProps {
  t: IncidentCopy;
  state: IntakeState;
  onChange: (next: IntakeState) => void;
  disabled: boolean;
}

/** "Have you made the payment?" Nothing is preselected, and choosing does not create anything. */
export function StatusStep({ t, state, onChange, disabled, missing }: StepProps & { missing: boolean }) {
  return (
    <RadioGroup
      legend={t.status.legend}
      options={PAYMENT_STATUSES.map((value) => ({ value, ...t.status.options[value] }))}
      value={state.paymentStatus}
      onChange={(value) => onChange(withPaymentStatus(state, value))}
      error={missing ? t.status.required : null}
      disabled={disabled}
    />
  );
}

const NOT_SURE = "not_sure" as const;
type CategoryChoice = IncidentCategory | typeof NOT_SURE;

/** The backend's eight categories, plus "not sure" (sent as no category, so the server suggests one). */
export function CategoryStep({ t, state, onChange, disabled, notSureChosen, onNotSure }: StepProps & {
  notSureChosen: boolean;
  onNotSure: (value: boolean) => void;
}) {
  const allowed = problemsAllowed(state.paymentStatus);
  const value: CategoryChoice | null = state.category ?? (notSureChosen ? NOT_SURE : null);
  return (
    <div className="k-stack">
      <RadioGroup<CategoryChoice>
        legend={t.category.legend}
        hint={t.category.hint}
        options={[
          ...INCIDENT_CATEGORIES.map((category) => ({ value: category as CategoryChoice, ...t.category.options[category] })),
          { value: NOT_SURE, label: t.category.notSure, hint: t.category.notSureHint },
        ]}
        value={value}
        onChange={(choice) => {
          onNotSure(choice === NOT_SURE);
          onChange({ ...state, category: choice === NOT_SURE ? null : choice });
        }}
        disabled={disabled}
      />
      <CheckGroup
        legend={t.category.problemsLegend}
        hint={t.category.problemsNote}
        options={allowed.map((problem) => ({ value: problem, label: t.category.problems[problem] }))}
        values={state.problems}
        onToggle={(problem) => onChange({ ...state, problems: toggle(state.problems, problem) })}
        disabled={disabled}
      />
    </div>
  );
}

/** Whether private details were shared, and which kind. Never the values themselves: there is no field for them. */
export function SensitiveStep({ t, state, onChange, disabled, missing }: StepProps & { missing: boolean }) {
  return (
    <div className="k-stack">
      <p className="k-notice">{t.sensitive.noValues}</p>
      <RadioGroup
        legend={t.sensitive.legend}
        options={SENSITIVE_SHARING.map((value) => ({ value, ...t.sensitive.options[value] }))}
        value={state.sensitive}
        onChange={(value) => onChange(withSensitive(state, value))}
        error={missing ? t.status.required : null}
        disabled={disabled}
      />
      {state.sensitive === "yes" ? (
        <CheckGroup
          legend={t.sensitive.typesLegend}
          hint={t.sensitive.typesNote}
          options={SHARED_INFO_TYPES.map((type) => ({ value: type, label: t.sensitive.types[type] }))}
          values={state.sharedTypes}
          onToggle={(type) => onChange({ ...state, sharedTypes: toggle(state.sharedTypes, type) })}
          disabled={disabled}
        />
      ) : null}
    </div>
  );
}

interface DetailsStepProps extends StepProps {
  appCopy: Copy;
  language: Language;
  problems: FactProblems;
  /** Read-only context from a linked payment check, as returned by the server. */
  context: ProtectionPlan["context"] | null;
  nowMs: number;
}

/**
 * Optional details. Amount fields appear only when the customer said a payment was made. A suggestion from an
 * earlier check is labelled with its source and is used only if the customer presses its button.
 */
export function DetailsStep({ t, appCopy, language, state, onChange, disabled, problems, context, nowMs }: DetailsStepProps) {
  const descriptionId = useId();
  const status = state.paymentStatus;
  const prefill = context?.prefilled_intended_amount ?? null;
  const proposed = context?.proposed_amount ?? null;
  const bounds = incidentDateBounds(nowMs);
  const count = countChars(state.description);
  const format = (n: number) => n.toLocaleString(language === "hi" ? "hi-IN" : "en-IN");
  // A value the strict parser refuses is reported when the customer leaves the field, not only on Next.
  const [left, setLeft] = useState<{ reported: boolean; intended: boolean }>({ reported: false, intended: false });
  const onLeave = (key: "reported" | "intended") => () => setLeft((current) => ({ ...current, [key]: true }));
  const blurProblem = (value: string, key: "reported" | "intended") => {
    if (!left[key] || !value.trim()) return null;
    const parsed = normalizeInrInput(value);
    return parsed.ok ? null : parsed.reason;
  };
  const amountProblem = (reason: FactProblems["reportedAmount"], value: string, key: "reported" | "intended") =>
    reason ?? blurProblem(value, key);
  return (
    <fieldset className="k-choicegroup" disabled={disabled}>
      <legend className="k-h3">{t.details.legend}</legend>
      <p className="k-hint">{t.details.lead}</p>
      {status === "not_made" ? <p className="k-notice">{t.details.notPaidNote}</p> : null}
      {status === "unknown" ? <p className="k-notice">{t.details.unknownNote}</p> : null}
      {proposed && !asksReportedAmount(status) ? (
        <p className="k-hint">{t.details.proposedNote(formatMoneyDisplay(proposed.amount, proposed.currency))}</p>
      ) : null}
      {asksReportedAmount(status) ? (
        <AmountField
          copy={appCopy}
          id="incident-reported"
          label={t.details.reportedLabel}
          hint={t.details.reportedHint}
          value={state.reportedAmount}
          onChange={(value) => {
            setLeft((current) => ({ ...current, reported: false }));
            onChange({ ...state, reportedAmount: value });
          }}
          onBlur={onLeave("reported")}
          problem={amountProblem(problems.reportedAmount, state.reportedAmount, "reported")}
          disabled={disabled}
        />
      ) : null}
      {asksIntendedAmount(status) ? (
        <>
          <AmountField
            copy={appCopy}
            id="incident-intended"
            label={t.details.intendedLabel}
            hint={t.details.intendedHint}
            value={state.intendedAmount}
            onChange={(value) => {
              setLeft((current) => ({ ...current, intended: false }));
              onChange({ ...state, intendedAmount: value });
            }}
            onBlur={onLeave("intended")}
            problem={amountProblem(problems.intendedAmount, state.intendedAmount, "intended")}
            disabled={disabled}
          />
          {prefill ? (
            <div className="k-suggestion" role="group" aria-label={t.details.suggestionTitle}>
              <p className="k-chip k-chip--info">{t.details.suggestionTitle}</p>
              <p className="k-hint">{t.details.suggestionProvenance[prefill.provenance]}</p>
              <Button variant="secondary" onClick={() => onChange({ ...state, intendedAmount: prefill.amount })}>
                {t.details.suggestionUse(formatMoneyDisplay(prefill.amount, prefill.currency))}
              </Button>
              <p className="k-hint">{t.details.suggestionNote}</p>
            </div>
          ) : null}
          {proposed ? (
            <p className="k-hint">{t.details.proposedNote(formatMoneyDisplay(proposed.amount, proposed.currency))}</p>
          ) : null}
        </>
      ) : null}
      {status !== "not_made" ? (
        <RadioGroup
          legend={t.details.methodLegend}
          options={PAYMENT_METHODS.map((value) => ({ value, label: t.details.methods[value] }))}
          value={state.paymentMethod}
          onChange={(value) => onChange({ ...state, paymentMethod: value })}
          disabled={disabled}
        />
      ) : null}
      <div className="k-field">
        <label htmlFor="incident-date" className="k-label">
          {t.details.dateLabel}
        </label>
        <input
          id="incident-date"
          className="k-input"
          type="date"
          min={bounds.min}
          max={bounds.max}
          value={state.incidentDate}
          aria-invalid={problems.incidentDate ? true : undefined}
          aria-describedby={problems.incidentDate ? "incident-date-hint incident-date-error" : "incident-date-hint"}
          onChange={(event) => onChange({ ...state, incidentDate: event.target.value })}
        />
        <p id="incident-date-hint" className="k-hint">
          {t.details.dateHint}
        </p>
        {problems.incidentDate ? (
          <p id="incident-date-error" className="k-field__error" role="alert">
            {t.problems.date[problems.incidentDate]}
          </p>
        ) : null}
      </div>
      <div className="k-field">
        <label htmlFor="incident-description" className="k-label">
          {t.details.descriptionLabel}
        </label>
        <textarea
          id="incident-description"
          className="k-textarea"
          rows={4}
          value={state.description}
          aria-invalid={problems.description ? true : undefined}
          aria-describedby={`${descriptionId}-hint ${descriptionId}-count${problems.description ? ` ${descriptionId}-error` : ""}`}
          onChange={(event) => onChange({ ...state, description: event.target.value })}
        />
        <p id={`${descriptionId}-hint`} className="k-hint">
          {t.details.descriptionHint}
        </p>
        <p id={`${descriptionId}-count`} className={`k-counter${count > MAX_DESCRIPTION_CHARS ? " k-counter--over" : ""}`}>
          {t.details.counter(format(count), format(MAX_DESCRIPTION_CHARS))}
        </p>
        {problems.description ? (
          <p id={`${descriptionId}-error`} className="k-field__error" role="alert">
            {t.problems.description(format(MAX_DESCRIPTION_CHARS))}
          </p>
        ) : null}
      </div>
    </fieldset>
  );
}
