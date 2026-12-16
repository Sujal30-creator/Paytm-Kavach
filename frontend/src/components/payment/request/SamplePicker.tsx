"use client";
import { CheckIcon, ChevronDownIcon } from "@/components/Icons";
import type { Copy } from "@/lib/copy";
import { SAMPLE_MESSAGES } from "@/lib/samples";
import type { Language } from "@/lib/types";
interface SamplePickerProps {
  copy: Copy;
  language: Language;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  selectedId: string | null;
  disabled: boolean;
  onPick: (sampleId: string) => void;
}
/**
 * A collapsed list of the documented synthetic samples. It uses a native disclosure element, which is keyboard
 * operable without extra code. Picking a sample only fills in the message. Nothing is analysed.
 */
export function SamplePicker({ copy, language, open, onOpenChange, selectedId, disabled, onPick }: SamplePickerProps) {
  const t = copy.request;
  const groups: { name: string; items: typeof SAMPLE_MESSAGES }[] = [];
  for (const sample of SAMPLE_MESSAGES) {
    const name = language === "hi" ? sample.groupHi : sample.group;
    const group = groups.find((entry) => entry.name === name);
    if (group) group.items.push(sample);
    else groups.push({ name, items: [sample] });
  }
  return (
    <details
      className="k-samples k-samples--request"
      open={open}
      onToggle={(event) => onOpenChange(event.currentTarget.open)}
    >
      <summary className="k-samples__summary">
        <span>{t.samplesTitle}</span>
        <ChevronDownIcon className="k-samples__chevron" aria-hidden="true" focusable="false" />
      </summary>
      <p className="k-hint">{t.samplesHint}</p>
      <div className="k-samples__groups">
        {groups.map((group) => (
          <section key={group.name} aria-label={group.name} className="k-samples__group">
            <h3 className="k-samples__group-title">{group.name}</h3>
            <ul className="k-samples__list">
              {group.items.map((sample) => {
                const selected = sample.id === selectedId;
                return (
                  <li key={sample.id}>
                    <button
                      type="button"
                      className={`k-sample${selected ? " is-selected" : ""}`}
                      aria-pressed={selected}
                      disabled={disabled}
                      lang={language === "hi" && sample.id === "hindi_financial" ? "hi" : undefined}
                      onClick={() => onPick(sample.id)}
                    >
                      <span>{language === "hi" ? sample.labelHi : sample.label}</span>
                      {selected ? <CheckIcon className="k-sample__check" aria-hidden="true" focusable="false" /> : null}
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>
    </details>
  );
}
