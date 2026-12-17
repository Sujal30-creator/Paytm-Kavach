"use client";
import { useId } from "react";
import { Button } from "@/components/ui/Button";
import type { IncidentCopy } from "@/lib/incidentCopy";
import type { IntakeState } from "@/lib/incidentFacts";
import { INCIDENT_CATEGORIES, type IncidentCategory, type Provenance } from "@/lib/incidentTypes";
import type { Language } from "@/lib/types";
import { RadioGroup } from "./ChoiceGroup";
import { FactRows, type FactStep } from "./FactRows";

interface IncidentReviewProps {
  t: IncidentCopy;
  language: Language;
  mode: "create" | "edit";
  state: IntakeState;
  /** The server's suggestion when the customer chose "not sure". Never applied without their choice. */
  suggestedCategory: IncidentCategory | null;
  onCategory: (category: IncidentCategory) => void;
  intendedProvenance: Provenance | null;
  linked: boolean;
  recordLanguage: Language;
  onRecordLanguage: (language: Language) => void;
  confirmed: boolean;
  onConfirmed: (value: boolean) => void;
  showErrors: boolean;
  busy: boolean;
  onEdit: (step: FactStep) => void;
  onSubmit: () => void;
  onCancel: () => void;
}

/**
 * "Review your incident details". Every answer is listed with a way to change it. Saving needs the confirmation box
 * to be ticked by the customer (the server requires `customer_confirmed: true`). It is never ticked for them, not
 * even when they come back to this screen.
 */
export function IncidentReview({
  t,
  language,
  mode,
  state,
  suggestedCategory,
  onCategory,
  intendedProvenance,
  linked,
  recordLanguage,
  onRecordLanguage,
  confirmed,
  onConfirmed,
  showErrors,
  busy,
  onEdit,
  onSubmit,
  onCancel,
}: IncidentReviewProps) {
  const confirmId = useId();
  const needsCategory = state.category === null;
  const categoryMissing = showErrors && needsCategory;
  const confirmMissing = showErrors && !confirmed;
  return (
    <section className="k-panel k-incident-review" aria-labelledby="incident-review-heading">
      <header className="k-panel__head">
        <h1 id="incident-review-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
          {mode === "create" ? t.review.heading : t.edit.heading}
        </h1>
        <p className="k-muted">{mode === "create" ? t.review.lead : t.edit.lead}</p>
      </header>
      <section aria-labelledby="incident-review-yours">
        <h2 id="incident-review-yours" className="k-h3">
          {t.review.sections.yours}
        </h2>
        <FactRows t={t} state={state} language={language} intendedProvenance={intendedProvenance} linked={linked} onEdit={busy ? undefined : onEdit} />
      </section>
      {needsCategory ? (
        <RadioGroup<IncidentCategory>
          legend={t.category.legend}
          hint={suggestedCategory ? `${t.review.suggested}: ${t.category.options[suggestedCategory].label}` : undefined}
          options={INCIDENT_CATEGORIES.map((category) => ({ value: category, ...t.category.options[category] }))}
          value={null}
          onChange={onCategory}
          error={categoryMissing ? t.review.categoryRequired : null}
          disabled={busy}
        />
      ) : null}
      <RadioGroup<Language>
        legend={mode === "edit" ? t.edit.languageLegend : t.review.rows.language}
        options={(["en", "hi"] as const).map((value) => ({ value, label: t.language[value] }))}
        value={recordLanguage}
        onChange={onRecordLanguage}
        disabled={busy}
      />
      <section className="k-card k-explain" aria-labelledby="incident-review-explain">
        <h2 id="incident-review-explain" className="k-h3">
          {t.review.explainTitle}
        </h2>
        <ul className="k-list">
          {t.review.explain.map((line) => (
            <li key={line}>{line}</li>
          ))}
          {mode === "edit" ? <li>{t.edit.staleNote}</li> : null}
        </ul>
      </section>
      <div className={`k-confirmbox${confirmMissing ? " is-invalid" : ""}`}>
        <label className="k-confirmbox__label" htmlFor={confirmId}>
          <input
            id={confirmId}
            type="checkbox"
            checked={confirmed}
            disabled={busy}
            aria-invalid={confirmMissing ? true : undefined}
            aria-describedby={confirmMissing ? `${confirmId}-error` : undefined}
            onChange={(event) => onConfirmed(event.target.checked)}
          />
          <span>{mode === "create" ? t.review.confirm : t.edit.confirm}</span>
        </label>
        {confirmMissing ? (
          <p id={`${confirmId}-error`} className="k-field__error" role="alert">
            {t.review.confirmRequired}
          </p>
        ) : null}
      </div>
      <div className="k-actions">
        <Button variant="primary" size="lg" block loading={busy} onClick={onSubmit}>
          {mode === "create" ? (busy ? t.review.creating : t.review.create) : busy ? t.edit.saving : t.edit.save}
        </Button>
        <Button variant="secondary" block disabled={busy} onClick={onCancel}>
          {mode === "create" ? t.back : t.edit.cancel}
        </Button>
      </div>
    </section>
  );
}
