import { ChevronDownIcon } from "@/components/Icons";
import { Button } from "@/components/ui/Button";
import { ANOMALY_COPY } from "@/lib/anomalyCopy";
import type { PersonaSummary } from "@/lib/anomalyTypes";
import { formatMoneyDisplay } from "@/lib/money";
import type { Language } from "@/lib/types";
import { UNIFIED_COPY } from "@/lib/unifiedCopy";

export type ProfileState = "loading" | "ready" | "failed";

interface ProfilePickerProps {
  language: Language;
  profiles: PersonaSummary[];
  profileState: ProfileState;
  selectedProfileId: string;
  onSelectProfile: (profileId: string) => void;
  onRetryProfiles: () => void;
  onLoadDemoScenario?: () => void;
  disabled?: boolean;
}

/**
 * Optional "Choose a synthetic customer profile" selector for personalised behavioural anomaly detection.
 * Kept separate from `.k-recipients` so the recipient picker structure stays untouched.
 */
export function ProfilePicker({
  language,
  profiles,
  profileState,
  selectedProfileId,
  onSelectProfile,
  onRetryProfiles,
  onLoadDemoScenario,
  disabled = false,
}: ProfilePickerProps) {
  const t = ANOMALY_COPY[language];
  const selected = profiles.find((p) => p.profile_id === selectedProfileId) ?? null;

  return (
    <div className="k-profile-picker">
      <div className="k-field">
        <label htmlFor="synthetic-profile-select" className="k-label">
          {t.pickerTitle}
        </label>
        <p className="k-hint">{t.pickerLead}</p>
        <ul className="k-profile-facts" aria-label={t.pickerTitle}>
          {UNIFIED_COPY[language].profileFacts.map((fact) => (
            <li key={fact}>{fact}</li>
          ))}
        </ul>
        {profileState === "loading" ? (
          <p className="k-hint">{t.loadingProfiles}</p>
        ) : profileState === "failed" ? (
          <div className="k-actions k-actions--row">
            <span className="k-hint">{t.profilesFailed}</span>
            <Button variant="tertiary" onClick={onRetryProfiles} disabled={disabled}>
              {t.retryProfiles}
            </Button>
          </div>
        ) : (
          <select
            id="synthetic-profile-select"
            className="k-input"
            value={selectedProfileId}
            disabled={disabled}
            onChange={(event) => onSelectProfile(event.target.value)}
          >
            <option value="">{t.noneOption}</option>
            {profiles.map((profile) => (
              <option key={profile.profile_id} value={profile.profile_id}>
                {language === "hi" ? profile.display_name_hi : profile.display_name} —{" "}
                {language === "hi" ? profile.typical_behaviour_hi : profile.typical_behaviour}
              </option>
            ))}
          </select>
        )}
      </div>

      {selected ? (
        <div className="k-profile-preview">
          <p className="k-hint">
            {language === "hi" ? selected.typical_behaviour_hi : selected.typical_behaviour}
          </p>
          <details className="k-disclosure">
            <summary className="k-disclosure__summary">
              <span>{t.historyHeading(selected.transaction_count)}</span>
              <ChevronDownIcon aria-hidden="true" focusable="false" />
            </summary>
            <ul className="k-list">
              {selected.history_preview.map((item) => (
                <li key={item.transaction_id}>
                  <strong>{formatMoneyDisplay(item.amount, item.currency)}</strong> · {item.recipient_label} (
                  {item.category})
                </li>
              ))}
            </ul>
          </details>
        </div>
      ) : (
        <p className="k-hint">{t.noneHint}</p>
      )}

      {onLoadDemoScenario && profileState === "ready" ? (
        <Button variant="tertiary" disabled={disabled} onClick={onLoadDemoScenario}>
          {t.demoFillButton}
        </Button>
      ) : null}
    </div>
  );
}
