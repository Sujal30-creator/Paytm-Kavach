"use client";

import { useCallback, useEffect, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { ANOMALY_COPY } from "@/lib/anomalyCopy";
import type { PaymentAnomalyResponse, PersonaSummary } from "@/lib/anomalyTypes";
import {
  assessPaymentAnomaly,
  checkPaymentIntent,
  checkRecipientImpersonation,
  getDemoProfiles,
  getMerchants,
} from "@/lib/kavach";
import { normalizeInrInput } from "@/lib/money";
import { PROTECTION_CHECK_COPY } from "@/lib/protectionCheckCopy";
import type {
  ImpersonationCheckResponse,
  IntentCheckResponse,
  SimulatedActionKind,
} from "@/lib/protectionCheckTypes";
import type { DemoMerchant, Language } from "@/lib/types";
import { ProfilePicker, type ProfileState } from "./checkout/ProfilePicker";
import { ImpersonationWarningPanel } from "./result/ImpersonationWarningPanel";
import { IntentMismatchPanel } from "./result/IntentMismatchPanel";
import { PersonalisedAnomalyPanel } from "./result/PersonalisedAnomalyPanel";

interface AnomalySimulatorProps {
  language: Language;
  onDone: () => void;
}

type SimulatorTab = "anomaly" | "impersonation" | "intent";

const DEFAULT_PROFILE = "household_customer";
const DEFAULT_MERCHANT = "mch_sunrise_power";
const DEFAULT_AMOUNT = "12000";

const IMPERSONATION_PRESETS = [
  { id: "sunrise", label: "Sunrlse Power Ltd", expected: "Sunrise Power Ltd", selected: "Sunrlse Power Ltd" },
  { id: "amazon", label: "Amaz0n", expected: "Amazon", selected: "Amaz0n" },
  { id: "flipkart", label: "Flipkarrt", expected: "Flipkart", selected: "Flipkarrt" },
  { id: "paytm", label: "Paytm Supp0rt", expected: "Paytm Support", selected: "Paytm Supp0rt" },
  { id: "ujala", label: "UjaIa Electricity", expected: "Ujala Electricity", selected: "UjaIa Electricity" },
] as const;

const INTENT_PRESETS = [
  {
    id: "refund",
    label: "₹2,000 Refund trap",
    labelHi: "₹2,000 रिफंड जाल",
    message:
      "Congratulations! Your ₹2,000 refund has been approved. Enter your UPI PIN or accept the payment request to receive ₹2,000.",
    amount: "2000.00",
    action: "approve_collect_debit" as SimulatedActionKind,
  },
  {
    id: "laptop",
    label: "₹15,000 Laptop sale QR",
    labelHi: "₹15,000 लैपटॉप बिक्री QR",
    message:
      "I am buying your laptop for ₹15,000. Scan the QR code to receive the money immediately.",
    amount: "15000.00",
    action: "pay_debit" as SimulatedActionKind,
  },
] as const;

/**
 * Interactive standalone demonstration of Features 2, 4, and 5:
 * - Feature 2: Personalised Payment Anomaly Detection (Isolation Forest + Median/MAD)
 * - Feature 4: Recipient Impersonation & Lookalike Detection
 * - Feature 5: Payment Intent & Collect-Request Detection
 */
export function AnomalySimulator({ language, onDone }: AnomalySimulatorProps) {
  const t = ANOMALY_COPY[language];
  const pt = PROTECTION_CHECK_COPY[language].simulator;
  const ptCopy = PROTECTION_CHECK_COPY[language];

  const [tab, setTab] = useState<SimulatorTab>("anomaly");
  const [profiles, setProfiles] = useState<PersonaSummary[]>([]);
  const [profileState, setProfileState] = useState<ProfileState>("loading");
  const [merchants, setMerchants] = useState<DemoMerchant[]>([]);
  const [profileId, setProfileId] = useState<string>(DEFAULT_PROFILE);
  const [merchantId, setMerchantId] = useState<string>(DEFAULT_MERCHANT);
  const [amount, setAmount] = useState<string>(DEFAULT_AMOUNT);
  const [busy, setBusy] = useState(false);
  const [errorText, setErrorText] = useState<string | null>(null);
  const [result, setResult] = useState<PaymentAnomalyResponse | null>(null);

  // Feature 4 state
  const [expectedRecipient, setExpectedRecipient] = useState<string>("Sunrise Power Ltd");
  const [selectedRecipient, setSelectedRecipient] = useState<string>("Sunrlse Power Ltd");
  const [impersonationResult, setImpersonationResult] =
    useState<ImpersonationCheckResponse | null>(null);

  // Feature 5 state
  const [intentMessage, setIntentMessage] = useState<string>(INTENT_PRESETS[0].message);
  const [intentAmount, setIntentAmount] = useState<string>(INTENT_PRESETS[0].amount);
  const [intentAction, setIntentAction] = useState<SimulatedActionKind>(
    INTENT_PRESETS[0].action,
  );
  const [intentResult, setIntentResult] = useState<IntentCheckResponse | null>(null);

  const loadData = useCallback(async (signal?: AbortSignal) => {
    setProfileState("loading");
    const [profRes, merchRes] = await Promise.all([
      getDemoProfiles(signal),
      getMerchants(signal),
    ]);
    if (signal?.aborted) return;
    if (profRes.ok) {
      setProfiles(profRes.data.profiles);
      setProfileState("ready");
    } else {
      setProfileState("failed");
    }
    if (merchRes.ok) {
      setMerchants(merchRes.data.merchants);
    }
  }, []);

  const evaluate = useCallback(
    async (pid: string, rawAmount: string, mid: string, lang: Language, signal?: AbortSignal) => {
      const parsed = normalizeInrInput(rawAmount);
      if (!parsed.ok) {
        setErrorText("Enter a valid INR amount (e.g. 12000).");
        return;
      }
      if (!pid) {
        setErrorText("Choose a synthetic customer profile.");
        return;
      }
      setBusy(true);
      setErrorText(null);
      try {
        const res = await assessPaymentAnomaly(
          {
            profile_id: pid,
            amount: parsed.normalized,
            currency: "INR",
            merchant_id: mid || null,
            language: lang,
          },
          signal,
        );
        if (signal?.aborted) return;
        if (!res.ok) {
          setErrorText(res.error.message);
          return;
        }
        setResult(res.data);
      } finally {
        if (!signal?.aborted) setBusy(false);
      }
    },
    [],
  );

  const runImpersonation = useCallback(
    async (expected: string, selected: string, lang: Language) => {
      if (!selected.trim()) {
        setErrorText("Enter a selected recipient name or handle.");
        return;
      }
      setBusy(true);
      setErrorText(null);
      try {
        const res = await checkRecipientImpersonation({
          expected_recipient: expected.trim() || null,
          selected_recipient: selected.trim(),
          language: lang,
        });
        if (!res.ok) {
          setErrorText(res.error.message);
          return;
        }
        setImpersonationResult(res.data);
      } finally {
        setBusy(false);
      }
    },
    [],
  );

  const runIntent = useCallback(
    async (message: string, rawAmt: string, action: SimulatedActionKind, lang: Language) => {
      const parsed = rawAmt.trim() ? normalizeInrInput(rawAmt) : null;
      if (parsed && !parsed.ok) {
        setErrorText("Enter a valid INR amount (e.g. 2000).");
        return;
      }
      setBusy(true);
      setErrorText(null);
      try {
        const res = await checkPaymentIntent({
          message_text: message,
          amount: parsed && parsed.ok ? parsed.normalized : null,
          currency: "INR",
          simulated_action: action,
          language: lang,
        });
        if (!res.ok) {
          setErrorText(res.error.message);
          return;
        }
        setIntentResult(res.data);
      } finally {
        setBusy(false);
      }
    },
    [],
  );

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      getDemoProfiles(controller.signal),
      getMerchants(controller.signal),
      assessPaymentAnomaly(
        {
          profile_id: DEFAULT_PROFILE,
          amount: "12000.00",
          currency: "INR",
          merchant_id: DEFAULT_MERCHANT,
          language,
        },
        controller.signal,
      ),
      checkRecipientImpersonation(
        {
          expected_recipient: "Sunrise Power Ltd",
          selected_recipient: "Sunrlse Power Ltd",
          language,
        },
        controller.signal,
      ),
      checkPaymentIntent(
        {
          message_text: INTENT_PRESETS[0].message,
          amount: INTENT_PRESETS[0].amount,
          currency: "INR",
          simulated_action: INTENT_PRESETS[0].action,
          language,
        },
        controller.signal,
      ),
    ]).then(([profRes, merchRes, anomRes, impRes, intRes]) => {
      if (controller.signal.aborted) return;
      if (profRes.ok) {
        setProfiles(profRes.data.profiles);
        setProfileState("ready");
      } else {
        setProfileState("failed");
      }
      if (merchRes.ok) setMerchants(merchRes.data.merchants);
      if (anomRes.ok) setResult(anomRes.data);
      if (impRes.ok) setImpersonationResult(impRes.data);
      if (intRes.ok) setIntentResult(intRes.data);
    });
    return () => controller.abort();
  }, [language]);

  function resetScenario() {
    setProfileId(DEFAULT_PROFILE);
    setMerchantId(DEFAULT_MERCHANT);
    setAmount(DEFAULT_AMOUNT);
    evaluate(DEFAULT_PROFILE, DEFAULT_AMOUNT, DEFAULT_MERCHANT, language);
  }

  return (
    <section className="k-panel k-stack" aria-labelledby="anomaly-sim-heading">
      <div className="k-sim-tabs" role="tablist" aria-label="Protection demos">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "anomaly"}
          className={`k-sim-tab${tab === "anomaly" ? " is-active" : ""}`}
          onClick={() => {
            setErrorText(null);
            setTab("anomaly");
          }}
        >
          {pt.tabAnomaly}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "impersonation"}
          className={`k-sim-tab${tab === "impersonation" ? " is-active" : ""}`}
          onClick={() => {
            setErrorText(null);
            setTab("impersonation");
          }}
        >
          {pt.tabImpersonation}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "intent"}
          className={`k-sim-tab${tab === "intent" ? " is-active" : ""}`}
          onClick={() => {
            setErrorText(null);
            setTab("intent");
          }}
        >
          {pt.tabIntent}
        </button>
      </div>

      {tab === "anomaly" ? (
        <>
          <header className="k-panel__head">
            <h1 id="anomaly-sim-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
              {t.simulatorTitle}
            </h1>
            <p className="k-muted">{t.simulatorLead}</p>
            <p className="k-chip k-chip--neutral k-chip--wrap">{t.simulatorSimulatedRequest}</p>
          </header>

          <div className="k-stack">
            <ProfilePicker
              language={language}
              profiles={profiles}
              profileState={profileState}
              selectedProfileId={profileId}
              onSelectProfile={(next) => {
                setProfileId(next);
                if (next) evaluate(next, amount, merchantId, language);
              }}
              onRetryProfiles={() => loadData()}
              disabled={busy}
            />

            <div className="k-anomaly-controls">
              <div className="k-field">
                <label htmlFor="sim-amount" className="k-label">
                  {t.simulatorAmountLabel}
                </label>
                <input
                  id="sim-amount"
                  className="k-input"
                  inputMode="decimal"
                  value={amount}
                  disabled={busy}
                  onChange={(event) => setAmount(event.target.value)}
                />
              </div>

              <div className="k-field">
                <label htmlFor="sim-merchant" className="k-label">
                  {t.simulatorMerchantLabel}
                </label>
                <select
                  id="sim-merchant"
                  className="k-input"
                  value={merchantId}
                  disabled={busy}
                  onChange={(event) => setMerchantId(event.target.value)}
                >
                  {merchants.map((merchant) => (
                    <option key={merchant.merchant_id} value={merchant.merchant_id}>
                      {merchant.display_name} ({merchant.category})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="k-actions k-actions--row">
              <Button
                variant="primary"
                disabled={busy || !profileId}
                loading={busy}
                onClick={() => evaluate(profileId, amount, merchantId, language)}
              >
                {busy ? t.simulatorRunning : t.simulatorRun}
              </Button>
              <Button variant="secondary" disabled={busy} onClick={resetScenario}>
                {t.simulatorLoadScenario}
              </Button>
            </div>

            {errorText ? <Alert tone="critical">{errorText}</Alert> : null}

            {result ? (
              <PersonalisedAnomalyPanel
                language={language}
                anomaly={result}
                amountMismatchPresent={false}
              />
            ) : null}
          </div>
        </>
      ) : null}

      {tab === "impersonation" ? (
        <>
          <header className="k-panel__head">
            <h1 id="anomaly-sim-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
              {pt.impersonationTitle}
            </h1>
            <p className="k-muted">{pt.impersonationLead}</p>
          </header>

          <div className="k-stack">
            <div>
              <p className="k-label">{pt.presetsLabel}</p>
              <div className="k-actions k-actions--row">
                {IMPERSONATION_PRESETS.map((preset) => (
                  <Button
                    key={preset.id}
                    variant="secondary"
                    disabled={busy}
                    onClick={() => {
                      setExpectedRecipient(preset.expected);
                      setSelectedRecipient(preset.selected);
                      runImpersonation(preset.expected, preset.selected, language);
                    }}
                  >
                    {preset.expected} vs {preset.selected}
                  </Button>
                ))}
              </div>
            </div>

            <div className="k-anomaly-controls">
              <div className="k-field">
                <label htmlFor="sim-expected-recipient" className="k-label">
                  {pt.expectedRecipientLabel}
                </label>
                <input
                  id="sim-expected-recipient"
                  className="k-input"
                  value={expectedRecipient}
                  disabled={busy}
                  onChange={(event) => setExpectedRecipient(event.target.value)}
                />
              </div>

              <div className="k-field">
                <label htmlFor="sim-selected-recipient" className="k-label">
                  {pt.selectedRecipientLabel}
                </label>
                <input
                  id="sim-selected-recipient"
                  className="k-input"
                  value={selectedRecipient}
                  disabled={busy}
                  onChange={(event) => setSelectedRecipient(event.target.value)}
                />
              </div>
            </div>

            <div className="k-actions k-actions--row">
              <Button
                variant="primary"
                disabled={busy}
                loading={busy}
                onClick={() => runImpersonation(expectedRecipient, selectedRecipient, language)}
              >
                {pt.runImpersonationCheck}
              </Button>
            </div>

            {errorText ? <Alert tone="critical">{errorText}</Alert> : null}

            {impersonationResult ? (
              <ImpersonationWarningPanel language={language} result={impersonationResult} />
            ) : null}
          </div>
        </>
      ) : null}

      {tab === "intent" ? (
        <>
          <header className="k-panel__head">
            <h1 id="anomaly-sim-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
              {pt.intentTitle}
            </h1>
            <p className="k-muted">{pt.intentLead}</p>
          </header>

          <div className="k-stack">
            <div>
              <p className="k-label">{pt.presetsLabel}</p>
              <div className="k-actions k-actions--row">
                {INTENT_PRESETS.map((preset) => (
                  <Button
                    key={preset.id}
                    variant="secondary"
                    disabled={busy}
                    onClick={() => {
                      setIntentMessage(preset.message);
                      setIntentAmount(preset.amount);
                      setIntentAction(preset.action);
                      runIntent(preset.message, preset.amount, preset.action, language);
                    }}
                  >
                    {language === "hi" ? preset.labelHi : preset.label}
                  </Button>
                ))}
              </div>
            </div>

            <div className="k-field">
              <label htmlFor="sim-intent-message" className="k-label">
                {pt.messageTextLabel}
              </label>
              <textarea
                id="sim-intent-message"
                className="k-textarea"
                rows={3}
                value={intentMessage}
                disabled={busy}
                onChange={(event) => setIntentMessage(event.target.value)}
              />
            </div>

            <div className="k-anomaly-controls">
              <div className="k-field">
                <label htmlFor="sim-intent-amount" className="k-label">
                  {pt.amountLabel}
                </label>
                <input
                  id="sim-intent-amount"
                  className="k-input"
                  inputMode="decimal"
                  value={intentAmount}
                  disabled={busy}
                  onChange={(event) => setIntentAmount(event.target.value)}
                />
              </div>

              <div className="k-field">
                <label htmlFor="sim-intent-action" className="k-label">
                  {pt.simulatedActionLabel}
                </label>
                <select
                  id="sim-intent-action"
                  className="k-input"
                  value={intentAction}
                  disabled={busy}
                  onChange={(event) => setIntentAction(event.target.value as SimulatedActionKind)}
                >
                  <option value="approve_collect_debit">
                    {ptCopy.actionOptions.approve_collect_debit.title}
                  </option>
                  <option value="pay_debit">{ptCopy.actionOptions.pay_debit.title}</option>
                  <option value="check_only">{ptCopy.actionOptions.check_only.title}</option>
                </select>
              </div>
            </div>

            <div className="k-actions k-actions--row">
              <Button
                variant="primary"
                disabled={busy}
                loading={busy}
                onClick={() => runIntent(intentMessage, intentAmount, intentAction, language)}
              >
                {pt.runIntentCheck}
              </Button>
            </div>

            {errorText ? <Alert tone="critical">{errorText}</Alert> : null}

            {intentResult ? <IntentMismatchPanel language={language} result={intentResult} /> : null}
          </div>
        </>
      ) : null}

      <div className="k-actions">
        <Button variant="tertiary" onClick={onDone}>
          {language === "hi" ? "मुख्य स्क्रीन पर लौटें" : "Back to home"}
        </Button>
      </div>
    </section>
  );
}
