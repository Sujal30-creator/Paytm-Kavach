import { GuideContext, VoiceQuestion } from "./HelpGuide";
import { useContext, useId } from "react";

interface Option<V extends string> {
  value: V;
  label: string;
  hint?: string;
}

interface RadioGroupProps<V extends string> {
  legend: string;
  hint?: string;
  options: Option<V>[];
  value: V | null;
  onChange: (value: V) => void;
  /** Shown under the group, linked with aria-describedby, when the customer tried to continue without a choice. */
  error?: string | null;
  disabled?: boolean;
}

/** Large single-choice rows in a fieldset. Nothing is preselected unless `value` is set. Arrow keys move the choice. */
export function RadioGroup<V extends string>({ legend, hint, options, value, onChange, error, disabled }: RadioGroupProps<V>) {
  const guide = useContext(GuideContext);
  const name = useId();
  const hintId = `${name}-hint`;
  const errorId = `${name}-error`;
  const describedBy = [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(" ") || undefined;
  return (
    <fieldset className="k-choicegroup" disabled={disabled} aria-describedby={describedBy}>
      <legend className="k-h3">{legend}</legend>
      {hint ? (
        <p id={hintId} className="k-hint">
          {hint}
        </p>
      ) : null}
      {guide && !disabled && <VoiceQuestion question={legend} labels={options.map(o=>o.label)} apply={i=>onChange(options[i].value)}/>}
      <div className="k-choicelist">
        {options.map((option,index) => {
          const selected = option.value === value;
          return (
            <label key={option.value} className={`k-pick${selected ? " is-selected" : ""}`}>
              <input type="radio" name={name} value={option.value} checked={selected} onChange={() => onChange(option.value)} />
              <span className="k-pick__text">
                <strong>{guide ? (index+1)+". " : ""}{option.label}</strong>
                {option.hint ? <small>{option.hint}</small> : null}
              </span>
            </label>
          );
        })}
      </div>
      {error ? (
        <p id={errorId} className="k-field__error" role="alert">
          {error}
        </p>
      ) : null}
    </fieldset>
  );
}

interface CheckGroupProps<V extends string> {
  legend: string;
  hint?: string;
  options: Option<V>[];
  values: V[];
  onToggle: (value: V) => void;
  disabled?: boolean;
}

/** Several independent choices in a fieldset. */
export function CheckGroup<V extends string>({ legend, hint, options, values, onToggle, disabled }: CheckGroupProps<V>) {
  const guide = useContext(GuideContext);
  const name = useId();
  return (
    <fieldset className="k-choicegroup" disabled={disabled} aria-describedby={hint ? `${name}-hint` : undefined}>
      <legend className="k-h3">{legend}</legend>
      {hint ? (
        <p id={`${name}-hint`} className="k-hint">
          {hint}
        </p>
      ) : null}
      {guide && !disabled && <VoiceQuestion question={legend} labels={options.map(o=>o.label)} apply={i=>{if(!values.includes(options[i].value)) onToggle(options[i].value);}}/>}
      <div className="k-choicelist">
        {options.map((option,index) => {
          const checked = values.includes(option.value);
          return (
            <label key={option.value} className={`k-pick${checked ? " is-selected" : ""}`}>
              <input type="checkbox" name={name} value={option.value} checked={checked} onChange={() => onToggle(option.value)} />
              <span className="k-pick__text">
                <strong>{guide ? (index+1)+". " : ""}{option.label}</strong>
                {option.hint ? <small>{option.hint}</small> : null}
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
