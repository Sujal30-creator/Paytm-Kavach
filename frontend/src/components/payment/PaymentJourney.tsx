"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { InputMode } from "@/components/home/HomeScreen";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { useCooldown } from "@/hooks/useCooldown";
import { useScreenshotPreview } from "@/hooks/useScreenshotPreview";
import { useVoiceInput } from "@/hooks/useVoiceInput";
import { useSpeech } from "@/hooks/useSpeech";
import { cancelSpeech, playWarningTone, primeWarningAudio } from "@/lib/alerts";
import { buildAssessmentView, spokenSummary } from "@/lib/assessmentView";
import type { ContinueOverrideEvent } from "@/lib/continueOverride";
import type { Copy, SimpleErrorKey } from "@/lib/copy";
import {
  analyseImage,
  analyseText,
  assessPayment,
  assessPaymentAnomaly,
  checkPaymentIntent,
  checkRecipientImpersonation,
  confirmAmount,
  getDemoProfiles,
  getMerchants,
  matchSemanticPatterns,
  type ApiResult,
} from "@/lib/kavach";
import type { PaymentAnomalyResponse, PersonaSummary } from "@/lib/anomalyTypes";
import type {
  ImpersonationCheckResponse,
  IntentCheckResponse,
  SimulatedActionKind,
} from "@/lib/protectionCheckTypes";
import { findSample, SAMPLE_MESSAGES } from "@/lib/samples";
import { formatMoneyDisplay, normalizeInrInput, type MoneyInputReason } from "@/lib/money";
import { knownBaseline } from "@/lib/paymentBaseline";
import { planPaymentError, type PaymentOperation } from "@/lib/paymentErrors";
import { createRunTracker } from "@/lib/requestRun";
import { checkImageFile, checkMessage, sameSampleText, type ImageProblem } from "@/lib/requestInput";
import type {
  AnalysisResponse,
  AssessmentResponse,
  ConfirmationRequest,
  ConfirmationResponse,
  DemoMerchant,
  Language,
  Outcome,
} from "@/lib/types";
import { AnalysisLoading } from "./AnalysisLoading";
import { AnalysisStep } from "./AnalysisStep";
import { CheckoutStep } from "./CheckoutStep";
import type { ProfileState } from "./checkout/ProfilePicker";
import type { DirectoryState, RecipientMode } from "./checkout/RecipientPicker";
import { JourneyProgress, type JourneyStep } from "./JourneyProgress";
import { RequestStep, type BackendMode } from "./RequestStep";
import { ResultStep, leadReason, resultHeadline } from "./ResultStep";
import { buildUnifiedView, type CheckResult, type MessageChecks } from "@/lib/unifiedAssessmentView";
import { UNIFIED_COPY } from "@/lib/unifiedCopy";
import { findScenario, scenarioCheckout, SCENARIO_COPY } from "@/lib/guidedScenarios";
import { PROTECTION_CHECK_COPY } from "@/lib/protectionCheckCopy";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";


type FailureKey = SimpleErrorKey | "rateLimited";

/** How long the result waits for an optional local check before reporting it as unavailable. */
const OPTIONAL_CHECK_WAIT_MS = 6_000;
const NOT_RUN_CHECK = { status: "not_applicable", data: null } as const satisfies CheckResult<never>;
const NOT_APPLICABLE = "not_applicable" as const;
const TIMED_OUT = "timed_out" as const;
type OptionalOutcome<T> = ApiResult<T> | typeof TIMED_OUT;

/** Resolve with the check's answer, or TIMED_OUT after the wait. Never rejects. The request is not repeated. */
function optional<T>(request: Promise<ApiResult<T>>): Promise<OptionalOutcome<T>> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(TIMED_OUT), OPTIONAL_CHECK_WAIT_MS);
    request.then(
      (answer) => {
        clearTimeout(timer);
        resolve(answer);
      },
      () => {
        clearTimeout(timer);
        resolve(TIMED_OUT);
      },
    );
  });
}

function toCheck<T>(answer: OptionalOutcome<T> | typeof NOT_APPLICABLE): CheckResult<T> {
  if (answer === NOT_APPLICABLE) return { status: "not_applicable", data: null };
  if (answer === TIMED_OUT || !answer.ok) return { status: "unavailable", data: null };
  return { status: "completed", data: answer.data };
}
type FailedResult = Extract<ApiResult<unknown>, { ok: false }>;

interface PaymentJourneyProps {
  copy: Copy;
  language: Language;
  soundEnabled: boolean;
  initialMode: InputMode;
  /** From the readiness check. `null` while unknown or when the backend could not be reached. */
  backendMode: BackendMode;
  /** A sample that was chosen on the home screen. It fills in the message only. */
  initialSampleId: string | null;
  /** A guided scenario: synthetic input plus a checkout suggestion the customer applies explicitly. */
  initialScenarioId?: string | null;
  /** True while the customer has entered something worth protecting from an accidental reset. */
  onDirtyChange: (dirty: boolean) => void;
  /** True while a request is running or the microphone is open (the language switch is locked meanwhile). */
  onActivityChange: (active: boolean) => void;
  /** The backend looked unreachable: lets the app check readiness once more. */
  onBackendTrouble: () => void;
  /** The customer cancelled or finished the demo and wants a clean start. */
  onRestart: () => void;
  /** "Start over" from the analysis screen. The app asks first when there is work on screen. */
  onStartOver: () => void;
  /**
   * The identifiers a later "Get help" journey (Phase 3) will need, kept in application memory only. Never put in a
   * URL or browser storage. It does not mean a payment was made: no payment is ever made here.
   */
  onPaymentContextChange?: (context: PaymentContext | null) => void;
  /** "Get help" from a result: starts the help journey linked to this analysis and assessment. */
  onGetHelp?: (link: { analysisId: string; assessmentId: string | null }) => void;
}

export interface PaymentContext {
  analysisId: string;
  assessmentId: string | null;
  outcome: Outcome | null;
}

type FocusTarget = "heading" | "amount" | "recipient";

/**
 * The payment check, from the message to the result. It owns the journey state and talks to the API. Each step is a
 * separate presentational component.
 *
 * Rules kept here: one request at a time (a ref lock), no automatic retry of any request, an outdated result is
 * discarded whenever its inputs change, and the same strict amount parser is used for the payment and for a
 * correction.
 */
export function PaymentJourney({
  copy,
  language,
  soundEnabled,
  initialMode,
  backendMode,
  initialSampleId,
  initialScenarioId = null,
  onDirtyChange,
  onActivityChange,
  onBackendTrouble,
  onRestart,
  onStartOver,
  onPaymentContextChange,
  onGetHelp,
}: PaymentJourneyProps) {
  const initialSample = findSample(initialSampleId);
  const scenario = findScenario(initialScenarioId);
  const [scenarioImage, setScenarioImage] = useState<"idle" | "loading" | "failed">(
    scenario?.start.kind === "image" ? "loading" : "idle",
  );
  /** Asked before a scenario suggestion replaces values the customer entered. */
  const [scenarioConfirmOpen, setScenarioConfirmOpen] = useState(false);

  const [step, setStep] = useState<JourneyStep>("request");
  const [mode, setMode] = useState<InputMode>(initialMode);
  const [text, setText] = useState(initialSample?.text ?? "");
  const [selectedSampleId, setSelectedSampleId] = useState<string | null>(initialSample?.id ?? null);
  const [samplesOpen, setSamplesOpen] = useState(false);
  const [emptyAttempt, setEmptyAttempt] = useState(false);
  const [imageProblem, setImageProblem] = useState<{ reason: ImageProblem; size: number } | null>(null);
  const [cancelledNotice, setCancelledNotice] = useState(false);
  const [pendingTranscript, setPendingTranscript] = useState<string | null>(null);

  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);
  const [confirmation, setConfirmation] = useState<ConfirmationResponse | null>(null);
  const [assessment, setAssessment] = useState<AssessmentResponse | null>(null);
  const [demoFinished, setDemoFinished] = useState(false);
  const [overrideLogged, setOverrideLogged] = useState<ContinueOverrideEvent | null>(null);

  const [amount, setAmount] = useState("");
  const [amountProblem, setAmountProblem] = useState<MoneyInputReason | null>(null);
  const [recipientMode, setRecipientMode] = useState<RecipientMode>("none");
  const [merchantId, setMerchantId] = useState("");
  const [handle, setHandle] = useState("");
  const [handleProblem, setHandleProblem] = useState(false);
  const [merchants, setMerchants] = useState<DemoMerchant[]>([]);
  const [directory, setDirectory] = useState<DirectoryState>("loading");
  const [profiles, setProfiles] = useState<PersonaSummary[]>([]);
  const [profileState, setProfileState] = useState<ProfileState>("loading");
  const [selectedProfileId, setSelectedProfileId] = useState<string>("");
  const [anomaly, setAnomaly] = useState<CheckResult<PaymentAnomalyResponse>>(NOT_RUN_CHECK);
  const [simulatedAction, setSimulatedAction] = useState<SimulatedActionKind>("pay_debit");
  const [impersonation, setImpersonation] = useState<CheckResult<ImpersonationCheckResponse>>(NOT_RUN_CHECK);
  const [intentCheck, setIntentCheck] = useState<CheckResult<IntentCheckResponse>>(NOT_RUN_CHECK);
  /** "Load anomaly demo" asks first when it would replace values the customer entered. */
  const [demoConfirmOpen, setDemoConfirmOpen] = useState(false);
  /** The latest assessment that asked for confirmation. Its candidates are shown again after a stale confirmation. */
  const [requiredAssessment, setRequiredAssessment] = useState<AssessmentResponse | null>(null);
  const [staleNotice, setStaleNotice] = useState(false);
  const [focusTarget, setFocusTarget] = useState<FocusTarget>("heading");

  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("");
  const [busyKind, setBusyKind] = useState<"analyse" | "other" | null>(null);
  const [failure, setFailure] = useState<FailureKey | null>(null);

  const screenshot = useScreenshotPreview();

  // The screenshot scenario loads its synthetic image through the normal upload checks (same origin, no API call).
  // The customer still presses "Check" to analyse it.
  const scenarioImagePath = scenario?.start.kind === "image" ? scenario.start.imagePath : null;
  const scenarioImageName = scenario?.start.kind === "image" ? scenario.start.fileName : null;
  const selectScenarioFile = screenshot.selectFile;
  useEffect(() => {
    if (!scenarioImagePath || !scenarioImageName) return;
    let cancelled = false;
    fetch(scenarioImagePath)
      .then((response) => (response.ok ? response.blob() : Promise.reject(new Error(String(response.status)))))
      .then((blob) => {
        if (cancelled) return;
        const file = new File([blob], scenarioImageName, { type: "image/png" });
        if (checkImageFile(file).ok) {
          selectScenarioFile(file);
          setScenarioImage("idle");
        } else setScenarioImage("failed");
      })
      .catch(() => {
        if (!cancelled) setScenarioImage("failed");
      });
    return () => {
      cancelled = true;
    };
  }, [scenarioImagePath, scenarioImageName, selectScenarioFile]);
  const cooldown = useCooldown();
  const requestLock = useRef(false);
  const controllerRef = useRef<AbortController | null>(null);
  /** The latest analysis request. A result for an older or cancelled one is ignored. */
  const [analysisRuns] = useState(createRunTracker);
  /** The latest confirmation or assessment request. Same rule. */
  const [paymentRuns] = useState(createRunTracker);
  const speech = useSpeech();

  const voice = useVoiceInput({
    language,
    onTranscript: (transcript) => {
      if (!text.trim()) {
        setText(transcript);
        discardResults();
      } else {
        setPendingTranscript(transcript);
      }
    },
    onProblem: (problem) =>
      setFailure(
        problem === "unsupported"
          ? "voiceUnsupported"
          : problem === "denied"
            ? "voiceDenied"
            : problem === "no_speech"
              ? "voiceNoSpeech"
              : "voiceError",
      ),
  });

  /** One controller for the journey. Aborted when the journey closes so no late answer touches the screen. */
  const requestSignal = useCallback(() => {
    if (!controllerRef.current || controllerRef.current.signal.aborted) {
      controllerRef.current = new AbortController();
    }
    return controllerRef.current.signal;
  }, []);

  useEffect(
    () => () => {
      // Closing the journey (new session, leaving home) abandons any request in flight. Its late answer is ignored.
      analysisRuns.cancel();
      paymentRuns.cancel();
      controllerRef.current?.abort();
      controllerRef.current = null;
      cancelSpeech();
    },
    // The tracker is created once per journey (useState initialiser), so this still runs only on unmount.
    [analysisRuns, paymentRuns],
  );

  /** Reload the directory after a failure. The amount and every other field stay as they are. */
  const loadMerchants = useCallback(async () => {
    setDirectory("loading");
    const result = await getMerchants(requestSignal());
    if (!result.ok) {
      if (result.kind !== "aborted") setDirectory("failed");
      return;
    }
    setMerchants(result.data.merchants);
    setDirectory("ready");
  }, [requestSignal]);

  const loadProfiles = useCallback(async () => {
    setProfileState("loading");
    const result = await getDemoProfiles(requestSignal());
    if (!result.ok) {
      if (result.kind !== "aborted") setProfileState("failed");
      return;
    }
    setProfiles(result.data.profiles);
    setProfileState("ready");
  }, [requestSignal]);

  useEffect(() => {
    // Load the recipient list once when the journey opens. The state updates happen after the response arrives.
    const controller = new AbortController();
    getMerchants(controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok) {
        setMerchants(result.data.merchants);
        setDirectory("ready");
      } else if (result.kind !== "aborted") setDirectory("failed");
    });
    getDemoProfiles(controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok) {
        setProfiles(result.data.profiles);
        setProfileState("ready");
      } else if (result.kind !== "aborted") setProfileState("failed");
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    onDirtyChange(Boolean(text.trim()) || screenshot.file !== null || analysis !== null);
  }, [text, screenshot.file, analysis, onDirtyChange]);

  const listeningOrAsking = voice.status !== "idle";
  useEffect(() => {
    onActivityChange(busy || listeningOrAsking);
  }, [busy, listeningOrAsking, onActivityChange]);

  const assessmentId = assessment?.assessment_id ?? null;
  const overrideTimestamp = overrideLogged?.timestamp ?? null;
  useEffect(() => {
    // Move focus to the new screen's heading, or straight to the field the customer asked to edit.
    if (focusTarget === "amount") {
      document.getElementById("amount-input")?.focus();
    } else if (focusTarget === "recipient") {
      const recipients = document.querySelector(".k-recipients");
      (
        recipients?.querySelector<HTMLElement>("#recipient-select") ??
        recipients?.querySelector<HTMLElement>("input:checked") ??
        recipients?.querySelector<HTMLElement>("input")
      )?.focus();
    } else {
      const heading = document.querySelector<HTMLElement>("[data-screen-heading]");
      heading?.focus();
      if (overrideTimestamp) {
        heading?.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    }
  }, [step, focusTarget, assessmentId, overrideTimestamp]);

  // A new screen or a new result makes any reading of the previous one obsolete.
  const stopSpeech = speech.stop;
  useEffect(() => stopSpeech, [step, assessmentId, language, stopSpeech]);

  const analysisId = analysis?.analysis_id ?? null;
  const assessmentOutcome = assessment?.outcome ?? null;
  useEffect(() => {
    onPaymentContextChange?.(
      analysisId ? { analysisId, assessmentId, outcome: assessmentOutcome } : null,
    );
  }, [analysisId, assessmentId, assessmentOutcome, onPaymentContextChange]);

  /**
   * Whatever depended on the old request goes with it: the analysis, any confirmation, any assessment, and the payment
   * the customer had typed for it. A new request never inherits an old proposed payment. Language is not involved:
   * changing it keeps all of this.
   */
  function discardResults() {
    setAnalysis(null);
    setConfirmation(null);
    setAssessment(null);
    clearPayment();
    setCancelledNotice(false);
  }

  /** The proposed payment and everything that depended on it. Used whenever the source request changes. */
  function clearPayment() {
    setDemoFinished(false);
    setOverrideLogged(null);
    setAmount("");
    setAmountProblem(null);
    setRecipientMode("none");
    setMerchantId("");
    setHandle("");
    setHandleProblem(false);
    setRequiredAssessment(null);
    setStaleNotice(false);
    setAnomaly(NOT_RUN_CHECK);
    setSimulatedAction("pay_debit");
    setImpersonation(NOT_RUN_CHECK);
    setIntentCheck(NOT_RUN_CHECK);
  }

  function goTo(next: JourneyStep, focus: FocusTarget = "heading") {
    setFailure(null);
    setFocusTarget(focus);
    setStep(next);
  }

  function changeText(next: string) {
    setText(next);
    setEmptyAttempt(false);
    discardResults();
  }
  function pickSample(sampleId: string) {
    const chosen = findSample(sampleId);
    if (!chosen) return;
    setSelectedSampleId(chosen.id);
    changeText(chosen.text);
    setFailure(null);
  }

  function changeMode(next: InputMode) {
    voice.abort();
    setPendingTranscript(null);
    setMode(next);
    setFailure(null);
    setEmptyAttempt(false);
    setImageProblem(null);
    discardResults();
  }

  function selectScreenshot(file: File) {
    const check = checkImageFile(file);
    if (!check.ok) {
      // The refused file is not selected. A screenshot chosen earlier stays in place.
      setImageProblem({ reason: check.reason, size: file.size });
      return;
    }
    setImageProblem(null);
    screenshot.selectFile(file);
    discardResults();
  }
  function removeScreenshot() {
    setImageProblem(null);
    screenshot.selectFile(null);
    discardResults();
  }

  /**
   * Turn a failed API result into one customer-facing message and, where needed, a different screen. Nothing is
   * retried automatically. A stale confirmation brings back the amount choices and is never retried without a pin.
   */
  function applyFailure(result: FailedResult, operation: PaymentOperation) {
    const plan = planPaymentError(result, operation);
    if (plan.effect === "none") return;
    if (plan.waitSeconds) cooldown.start(plan.waitSeconds);
    if (plan.backendTrouble) onBackendTrouble();
    switch (plan.effect) {
      case "to_request":
        discardResults();
        goTo("request");
        break;
      case "to_confirmation":
        setConfirmation(null);
        if (requiredAssessment) {
          setAssessment(requiredAssessment);
          setStaleNotice(true);
          goTo("result");
        } else {
          setAssessment(null);
          goTo("checkout");
        }
        break;
      case "to_checkout":
        setAssessment(null);
        goTo("checkout");
        break;
      default:
        break;
    }
    if (plan.message) setFailure(plan.message);
  }

  async function analyseRequest(overrideLanguage?: Language) {
    if (requestLock.current) return;
    if (mode === "text") {
      const check = checkMessage(text);
      if (!check.ok) {
        setEmptyAttempt(true);
        document.getElementById("message-input")?.focus();
        return;
      }
    } else {
      const check = checkImageFile(screenshot.file);
      if (!check.ok) {
        setImageProblem({ reason: check.reason, size: screenshot.file?.size ?? 0 });
        return;
      }
    }
    voice.abort();
    setPendingTranscript(null);
    const run = analysisRuns.begin();
    requestLock.current = true;
    setBusy(true);
    setBusyKind("analyse");
    setBusyLabel(mode === "image" ? copy.request.loadingTitleImage : copy.request.loadingTitleText);
    setFailure(null);
    setCancelledNotice(false);
    const targetLang = overrideLanguage ?? language;
    try {
      const result =
        mode === "text"
          ? await analyseText(text.trim(), run.signal, targetLang)
          : await analyseImage(screenshot.file as File, run.signal, targetLang);
      // The customer cancelled, started a new session, or sent a newer request: this answer is out of date.
      if (!analysisRuns.isCurrent(run.id)) return;
      if (!result.ok) return applyFailure(result, "analyse");
      let nextAnalysis = result.data;
      if (
        mode === "text" &&
        !nextAnalysis.result.scam_analysis &&
        (!nextAnalysis.result.semantic_patterns || nextAnalysis.result.semantic_patterns.length === 0)
      ) {
        const localRes = await matchSemanticPatterns(text.trim(), run.signal);
        if (!analysisRuns.isCurrent(run.id)) return;
        if (localRes.ok) {
          nextAnalysis = {
            ...nextAnalysis,
            result: {
              ...nextAnalysis.result,
              scam_analysis: localRes.data.scam_analysis,
              semantic_patterns: localRes.data.semantic_patterns,
            },
          };
        }
      }
      // A new analysis never inherits the payment typed for an earlier one.
      setConfirmation(null);
      setAssessment(null);
      clearPayment();
      setAnalysis(nextAnalysis);
      goTo("understand");
    } finally {
      if (analysisRuns.isCurrent(run.id)) {
        setBusy(false);
        setBusyKind(null);
        requestLock.current = false;
      }
    }
  }
  /** Cancel the analysis in flight. The input stays exactly as it was, and a late answer is ignored. */
  function cancelAnalysis() {
    analysisRuns.cancel();
    requestLock.current = false;
    setBusy(false);
    setBusyKind(null);
    setCancelledNotice(true);
  }
  /**
   * Ask the backend to compare the payment with the request. Sent once per customer action, never retried.
   * The confirmation the customer last saw is pinned, so the backend refuses (409) rather than silently comparing
   * against a different amount.
   */
  async function runAssessment(options: { confirmationId?: string; language?: Language } = {}) {
    if (!analysis || requestLock.current) return;
    const parsed = normalizeInrInput(amount);
    if (!parsed.ok) {
      setAmountProblem(parsed.reason);
      goTo("checkout", "amount");
      return;
    }
    if (recipientMode === "handle" && !handle.trim()) {
      setHandleProblem(true);
      goTo("checkout", "recipient");
      return;
    }
    setAmountProblem(null);
    setHandleProblem(false);
    if (soundEnabled) primeWarningAudio();
    const run = paymentRuns.begin();
    requestLock.current = true;
    setBusy(true);
    setBusyKind("other");
    setBusyLabel(copy.checkout.submitting);
    setFailure(null);
    const lang = options.language ?? language;
    try {
      const selectedRecipientLabel =
        recipientMode === "handle" && handle.trim()
          ? handle.trim()
          : recipientMode === "merchant" && merchantId
            ? (merchants.find((m) => m.merchant_id === merchantId)?.display_name ?? null)
            : null;
      const expectedRecipientLabel =
        analysis.result.claimed_recipient?.name ??
        analysis.result.claimed_recipient?.handle ??
        analysis.result.claimed_organisation ??
        null;

      const anomalyPromise = selectedProfileId
        ? optional(assessPaymentAnomaly(
            {
              profile_id: selectedProfileId,
              amount: parsed.normalized,
              currency: "INR",
              merchant_id: recipientMode === "merchant" && merchantId ? merchantId : null,
              language: lang,
            },
            run.signal,
          ))
        : Promise.resolve(NOT_APPLICABLE);
      const impersonationPromise = selectedRecipientLabel
        ? optional(checkRecipientImpersonation(
            {
              selected_recipient: selectedRecipientLabel,
              expected_recipient: expectedRecipientLabel,
              language: lang,
            },
            run.signal,
          ))
        : Promise.resolve(NOT_APPLICABLE);
      const intentPromise = optional(checkPaymentIntent(
        {
          message_text: analysis.input_type === "text" ? text : "",
          extracted_financial_intent: analysis.result.financial_intent ?? null,
          amount: parsed.normalized,
          currency: "INR",
          simulated_action: simulatedAction,
          language: lang,
        },
        run.signal,
      ));
      // The optional checks run alongside the authoritative assessment but are waited for at most
      // OPTIONAL_CHECK_WAIT_MS: a slow or failed optional check can never hold back the core result.
      const [result, anomalyResult, impersonationResult, intentResult] = await Promise.all([
        assessPayment(
          {
            analysis_id: analysis.analysis_id,
            proposed_payment: {
              amount: parsed.normalized,
              currency: "INR",
              recipient:
                recipientMode === "merchant" && merchantId
                  ? { merchant_id: merchantId }
                  : recipientMode === "handle"
                    ? { handle: handle.trim() }
                    : null,
            },
            confirmation_id: options.confirmationId ?? confirmation?.confirmation_id,
            language: lang,
          },
          run.signal,
        ),
        anomalyPromise,
        impersonationPromise,
        intentPromise,
      ]);
      if (!paymentRuns.isCurrent(run.id)) return;
      if (!result.ok) return applyFailure(result, "assess");
      if (result.data.outcome === "confirmation_required") {
        setRequiredAssessment(result.data);
      } else {
        setStaleNotice(false);
      }
      setAssessment(result.data);
      // An optional check that failed or timed out is "unavailable", never silently dropped or shown as clear.
      const anomalyCheck = toCheck(anomalyResult);
      const impersonationCheck = toCheck(impersonationResult);
      const intentCheckResult = toCheck(intentResult);
      setAnomaly(anomalyCheck);
      setImpersonation(impersonationCheck);
      setIntentCheck(intentCheckResult);
      setDemoFinished(false);
      setOverrideLogged(null);
      goTo("result");
      // The tone follows what the screen leads with: an authoritative strong warning or a high-concern check.
      const highCheck = [anomalyCheck.data, impersonationCheck.data, intentCheckResult.data].some(
        (data) => data?.concern_level === "HIGH",
      );
      if ((result.data.outcome === "strong_warning" || highCheck) && soundEnabled) {
        playWarningTone();
      }
    } finally {
      if (paymentRuns.isCurrent(run.id)) {
        setBusy(false);
        setBusyKind(null);
        requestLock.current = false;
      }
    }
  }

  /** Record the customer's own confirmation or correction, then check the payment once against it. */
  async function confirmIntendedAmount(body: ConfirmationRequest) {
    if (!analysis || requestLock.current) return;
    const run = paymentRuns.begin();
    requestLock.current = true;
    setBusy(true);
    setBusyKind("other");
    setBusyLabel(copy.result.confirm.submitting);
    setFailure(null);
    let confirmationId: string | undefined;
    try {
      const result = await confirmAmount(analysis.analysis_id, body, run.signal);
      if (!paymentRuns.isCurrent(run.id)) return;
      if (!result.ok) return applyFailure(result, "confirm");
      setConfirmation(result.data);
      confirmationId = result.data.confirmation_id;
    } finally {
      if (paymentRuns.isCurrent(run.id)) {
        setBusy(false);
        setBusyKind(null);
        requestLock.current = false;
      }
    }
    // The reassessment is part of the customer's "Confirm and check payment" action. It is sent once, pinned.
    if (confirmationId) await runAssessment({ confirmationId });
  }

  /** The message checks come with the analysis: text only (screenshots are not scanned locally). */
  const localMessageCheck: CheckResult<MessageChecks> = !analysis
    ? NOT_RUN_CHECK
    : analysis.input_type !== "text"
      ? { status: "not_applicable", data: null }
      : analysis.result.scam_analysis
        ? {
            status: "completed",
            data: {
              scam: analysis.result.scam_analysis,
              patterns: analysis.result.semantic_patterns ?? [],
            },
          }
        : { status: "unavailable", data: null };
  const resultChecks = { message: localMessageCheck, anomaly, impersonation, intent: intentCheck };

  /** Speech follows the visible lead: a finding-led result is read out with its reason, then the assessment. */
  function unifiedSpokenSummary(current: AssessmentResponse): { text: string; language: Language } {
    const view = buildAssessmentView(current, language);
    const base = spokenSummary(current, language, [
      resultHeadline(copy, view, current.warning.headline),
      copy.result.actions.reviewDetails,
    ].join(language === "hi" ? "। " : ". "));
    const unified = buildUnifiedView({ view, ...resultChecks });
    if (unified.primary === "deterministic" || !unified.lead) return base;
    const u = UNIFIED_COPY[language];
    const head = unified.primary === "direction_conflict" ? u.directionHeadline : u.advisoryHeadline;
    const parts = [head, leadReason(unified.lead, language), u.notAccusation];
    parts.push(base.text);
    return { text: parts.join(". ").replace(/\.\./g, "."), language };
  }

  function hasPaymentEntries(): boolean {
    const isDemo =
      selectedProfileId === "household_customer" &&
      amount === "12000.00" &&
      recipientMode === "merchant" &&
      merchantId === "mch_sunrise_power";
    const entered = amount.trim() !== "" || handle.trim() !== "" || merchantId !== "" || selectedProfileId !== "";
    return entered && !isDemo;
  }

  function applyAnomalyDemo() {
    setSelectedProfileId("household_customer");
    setAmount("12000.00");
    setAmountProblem(null);
    setRecipientMode("merchant");
    setMerchantId("mch_sunrise_power");
    setHandle("");
    setHandleProblem(false);
    setAssessment(null);
    setAnomaly(NOT_RUN_CHECK);
    setImpersonation(NOT_RUN_CHECK);
    setIntentCheck(NOT_RUN_CHECK);
  }

  /** Leave the result for the payment form. The analysis and a valid confirmation are kept. */
  function editPayment(focus: FocusTarget) {
    speech.stop();
    setAssessment(null);
    setDemoFinished(false);
    setOverrideLogged(null);
    goTo("checkout", focus);
  }

  /** Apply the scenario's checkout suggestion (amount, recipient, synthetic profile, payment action). */
  function applyScenarioSuggestion() {
    const checkout = scenarioCheckout(scenario);
    if (!checkout) return;
    setAmount(checkout.amount);
    setAmountProblem(null);
    if (checkout.merchantId) {
      setRecipientMode("merchant");
      setMerchantId(checkout.merchantId);
      setHandle("");
    } else if (checkout.handle) {
      setRecipientMode("handle");
      setMerchantId("");
      setHandle(checkout.handle);
    } else {
      setRecipientMode("none");
      setMerchantId("");
      setHandle("");
    }
    setHandleProblem(false);
    setSelectedProfileId(checkout.profileId ?? "");
    setSimulatedAction(checkout.action ?? "pay_debit");
    setAssessment(null);
    setAnomaly(NOT_RUN_CHECK);
    setImpersonation(NOT_RUN_CHECK);
    setIntentCheck(NOT_RUN_CHECK);
  }

  function requestScenarioSuggestion() {
    const checkout = scenarioCheckout(scenario);
    if (!checkout) return;
    const entered = amount.trim() !== "" || handle.trim() !== "" || merchantId !== "" || selectedProfileId !== "";
    const same =
      amount === checkout.amount &&
      merchantId === (checkout.merchantId ?? "") &&
      handle === (checkout.handle ?? "") &&
      selectedProfileId === (checkout.profileId ?? "");
    if (entered && !same) setScenarioConfirmOpen(true);
    else applyScenarioSuggestion();
  }

  function useSuggestedPayment() {
    if (!suggestionSample) return;
    setAmount(suggestionSample.suggestedAmount ?? "");
    setAmountProblem(null);
    setRecipientMode(suggestionSample.suggestedMerchantId ? "merchant" : "none");
    setMerchantId(suggestionSample.suggestedMerchantId ?? "");
    setHandle("");
    setHandleProblem(false);
    setAssessment(null);
  }

  const sample = findSample(selectedSampleId);
  const sampleUnchanged = sample !== null && sameSampleText(text, sample.text);
  const suggestionSample =
    sample && sampleUnchanged && (sample.suggestedAmount || sample.suggestedMerchantId) ? sample : null;
  const knownSample = SAMPLE_MESSAGES.some((item) => sameSampleText(text, item.text));
  const messageCheck = checkMessage(text);
  const textProblem = !messageCheck.ok && (messageCheck.reason === "too_long" || emptyAttempt) ? messageCheck.reason : null;
  const suggestedMerchantName =
    merchants.find((merchant) => merchant.merchant_id === suggestionSample?.suggestedMerchantId)?.display_name ?? "";

  // A scenario suggestion is offered only while the scenario's own input is still the one analysed.
  const scenarioCheckoutValues = scenarioCheckout(scenario);
  const scenarioInputIntact =
    scenario?.start.kind === "text"
      ? analysis?.input_type === "text" && sampleUnchanged && selectedSampleId === scenario.start.sampleId
      : scenario?.start.kind === "image"
        ? analysis?.input_type === "image" && screenshot.file?.name === scenario.start.fileName
        : false;
  const sc = SCENARIO_COPY[language];
  const scenarioSuggestion =
    scenarioCheckoutValues && scenarioInputIntact
      ? {
          amountText: formatMoneyDisplay(scenarioCheckoutValues.amount, "INR"),
          merchantName:
            (scenarioCheckoutValues.merchantId
              ? merchants.find((m) => m.merchant_id === scenarioCheckoutValues.merchantId)?.display_name
              : scenarioCheckoutValues.handle) ?? "",
          onUse: requestScenarioSuggestion,
          lead: sc.suggestionLead,
          extras: [
            ...(scenarioCheckoutValues.profileId
              ? [sc.profile(profiles.find((p) => p.profile_id === scenarioCheckoutValues.profileId)?.[language === "hi" ? "display_name_hi" : "display_name"] ?? scenarioCheckoutValues.profileId)]
              : []),
            ...(scenarioCheckoutValues.action && scenarioCheckoutValues.action !== "pay_debit"
              ? [sc.action(PROTECTION_CHECK_COPY[language].actionOptions[scenarioCheckoutValues.action].title)]
              : []),
          ],
        }
      : null;

  const waiting = cooldown.remainingSeconds > 0;
  const failureText =
    failure === null
      ? null
      : failure === "rateLimited"
        ? copy.errors.rateLimited(waiting ? cooldown.remainingSeconds : null)
        : copy.errors[failure];

  return (
    <div className="k-journey">
      <JourneyProgress
        copy={copy}
        current={step === "result" && assessment?.outcome === "confirmation_required" ? "checkout" : step}
      />

      <div className="k-sr-only" role="status" aria-live="polite">
        {busy ? busyLabel : ""}
      </div>

      {failureText ? (
        <Alert
          tone="critical"
          role="alert"
          action={
            <Button variant="tertiary" onClick={() => setFailure(null)}>
              {copy.errors.dismiss}
            </Button>
          }
        >
          {failureText}
        </Alert>
      ) : null}

      {cancelledNotice && step === "request" && busyKind === null ? (
        <Alert tone="info">{copy.request.cancelled}</Alert>
      ) : null}
      {step === "request" && busyKind === "analyse" ? (
        <AnalysisLoading copy={copy} mode={mode} backendMode={backendMode} onCancel={cancelAnalysis} />
      ) : null}
      {step === "request" && scenarioImage !== "idle" ? (
        <p className="k-hint k-scenario-note" role="status">
          {scenarioImage === "loading" ? SCENARIO_COPY[language].imageLoading : SCENARIO_COPY[language].imageFailed}
        </p>
      ) : null}
      {step === "request" && busyKind !== "analyse" ? (
        <RequestStep
          copy={copy}
          language={language}
          mode={mode}
          onModeChange={changeMode}
          backendMode={backendMode}
          text={text}
          onTextChange={changeText}
          textProblem={textProblem}
          sample={sample ? { id: sample.id, title: language === "hi" ? sample.labelHi : sample.label, unchanged: sampleUnchanged } : null}
          textIsKnownSample={knownSample}
          samplesOpen={samplesOpen}
          onSamplesOpenChange={setSamplesOpen}
          onPickSample={pickSample}
          voice={{
            status: voice.status,
            onToggle: voice.toggle,
            onCancel: voice.abort,
            onAcceptNotice: voice.acceptNotice,
            onDeclineNotice: voice.declineNotice,
          }}
          pendingTranscript={pendingTranscript}
          onAppendTranscript={() => {
            changeText(`${text.trimEnd()} ${pendingTranscript ?? ""}`.trim());
            setPendingTranscript(null);
          }}
          onReplaceWithTranscript={() => {
            changeText(pendingTranscript ?? "");
            setPendingTranscript(null);
          }}
          onDiscardTranscript={() => setPendingTranscript(null)}
          screenshotInputRef={screenshot.inputRef}
          screenshotPreviewUrl={screenshot.previewUrl}
          screenshotName={screenshot.file?.name ?? null}
          screenshotType={screenshot.file?.type ?? null}
          screenshotSize={screenshot.file?.size ?? null}
          screenshotProblem={imageProblem}
          onScreenshotSelect={selectScreenshot}
          onScreenshotRemove={removeScreenshot}
          busy={busy}
          analyseDisabled={voice.status === "listening" || waiting || (mode === "text" && textProblem === "too_long")}
          onAnalyse={() => analyseRequest()}
        />
      ) : null}

      {step === "understand" && analysis ? (
        <AnalysisStep
          copy={copy}
          language={language}
          analysis={analysis}
          backendMode={backendMode}
          onContinue={() => goTo("checkout")}
          onEdit={() => goTo("request")}
          onStartOver={onStartOver}
          onChooseSample={() => {
            setMode("text");
            setSamplesOpen(true);
            goTo("request");
          }}
          onReAnalyseInLanguage={() => analyseRequest(language)}
        />
      ) : null}

      {step === "checkout" && analysis ? (
        <CheckoutStep
          copy={copy}
          language={language}
          analysis={analysis}
          baseline={knownBaseline(analysis, confirmation)}
          amount={amount}
          onAmountChange={(value) => {
            setAmount(value);
            setAmountProblem(null);
            setAssessment(null);
          }}
          amountProblem={amountProblem}
          onUseBaseline={(value) => {
            setAmount(value);
            setAmountProblem(null);
            setAssessment(null);
            setFocusTarget("amount");
            document.getElementById("amount-input")?.focus();
          }}
          recipientMode={recipientMode}
          merchantId={merchantId}
          handle={handle}
          handleProblem={handleProblem}
          onRecipientChoose={(nextMode, nextMerchant) => {
            setRecipientMode(nextMode);
            setMerchantId(nextMode === "merchant" ? nextMerchant : "");
            if (nextMode !== "handle") setHandle("");
            setHandleProblem(false);
            setAssessment(null);
          }}
          onHandleChange={(value) => {
            setHandle(value);
            setHandleProblem(false);
            setAssessment(null);
          }}
          merchants={merchants}
          directory={directory}
          onReloadMerchants={loadMerchants}
          profiles={profiles}
          profileState={profileState}
          selectedProfileId={selectedProfileId}
          onSelectProfile={(profileId) => {
            setSelectedProfileId(profileId);
            setAssessment(null);
            setAnomaly(NOT_RUN_CHECK);
            setImpersonation(NOT_RUN_CHECK);
            setIntentCheck(NOT_RUN_CHECK);
          }}
          onRetryProfiles={loadProfiles}
          onLoadAnomalyDemo={() => {
            // Ask before replacing anything the customer typed or chose; cancelling keeps every value.
            if (hasPaymentEntries()) setDemoConfirmOpen(true);
            else applyAnomalyDemo();
          }}
          simulatedAction={simulatedAction}
          onSimulatedActionChange={(nextAction) => {
            setSimulatedAction(nextAction);
            setAssessment(null);
            setIntentCheck(NOT_RUN_CHECK);
          }}
          suggestion={
            scenarioSuggestion
              ? scenarioSuggestion
              : suggestionSample?.suggestedAmount
                ? {
                    amountText: formatMoneyDisplay(suggestionSample.suggestedAmount, "INR"),
                    merchantName: suggestedMerchantName,
                    onUse: useSuggestedPayment,
                  }
                : null
          }
          busy={busy}
          submitDisabled={waiting}
          onSubmit={() => runAssessment()}
          onBack={() => goTo("understand")}
        />
      ) : null}

      {step === "result" && assessment && analysis ? (
        <ResultStep
          copy={copy}
          language={language}
          assessment={assessment}
          checks={resultChecks}
          fromImage={analysis.input_type === "image"}
          typedHandle={recipientMode === "handle" ? handle.trim() || null : null}
          screenshotUrl={analysis.input_type === "image" && screenshot.previewUrl ? screenshot.previewUrl : null}
          busy={busy || waiting}
          staleNotice={staleNotice}
          demoFinished={demoFinished}
          overrideLogged={overrideLogged}
          speaking={speech.speaking}
          onListen={() => {
            const spoken = unifiedSpokenSummary(assessment);
            if (failure === "speechUnsupported") setFailure(null);
            const unavailable = () => setFailure("speechUnsupported");
            if (!speech.speak(spoken.text, spoken.language, unavailable)) unavailable();
          }}
          onStopListening={speech.stop}
          onEditAmount={() => editPayment("amount")}
          onReviewRecipient={() => editPayment("recipient")}
          onUseBaseline={(value) => {
            setAmount(value);
            setAmountProblem(null);
            editPayment("amount");
          }}
          onBackToRequest={() => {
            speech.stop();
            goTo("request");
          }}
          onCancel={onRestart}
          onFinishDemo={() => {
            speech.stop();
            setOverrideLogged(null);
            setDemoFinished(true);
          }}
          onContinueAnyway={(overrideEvent) => {
            speech.stop();
            setOverrideLogged(overrideEvent);
            setDemoFinished(true);
          }}
          onCheckAnother={onRestart}
          onConfirm={confirmIntendedAmount}
          onBackToPayment={() => editPayment("amount")}
          onCheckAgainInLanguage={() => runAssessment({ language })}
          onGetHelp={
            onGetHelp
              ? () => {
                  speech.stop();
                  onGetHelp({ analysisId: assessment.analysis_id, assessmentId: assessment.assessment_id });
                }
              : undefined
          }
        />
      ) : null}
      <ConfirmDialog
        open={scenarioConfirmOpen}
        title={sc.replaceTitle}
        body={sc.replaceBody}
        confirmLabel={sc.replaceConfirm}
        cancelLabel={sc.replaceCancel}
        onConfirm={() => {
          setScenarioConfirmOpen(false);
          applyScenarioSuggestion();
        }}
        onCancel={() => setScenarioConfirmOpen(false)}
      />
      <ConfirmDialog
        open={demoConfirmOpen}
        title={UNIFIED_COPY[language].demoDialog.title}
        body={UNIFIED_COPY[language].demoDialog.body}
        confirmLabel={UNIFIED_COPY[language].demoDialog.confirm}
        cancelLabel={UNIFIED_COPY[language].demoDialog.cancel}
        onConfirm={() => {
          setDemoConfirmOpen(false);
          applyAnomalyDemo();
        }}
        onCancel={() => setDemoConfirmOpen(false)}
      />
    </div>
  );
}
