"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { InputMode } from "@/components/home/HomeScreen";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { useCooldown } from "@/hooks/useCooldown";
import { useScreenshotPreview } from "@/hooks/useScreenshotPreview";
import { useVoiceInput } from "@/hooks/useVoiceInput";
import { cancelSpeech, playWarningTone, primeWarningAudio, speak } from "@/lib/alerts";
import type { Copy, SimpleErrorKey } from "@/lib/copy";
import {
  analyseImage,
  analyseText,
  assessPayment,
  confirmAmount,
  getMerchants,
  type ApiResult,
} from "@/lib/kavach";
import { findSample, SAMPLE_MESSAGES } from "@/lib/samples";
import { formatMoneyDisplay, normalizeInrInput, type MoneyInputReason } from "@/lib/money";
import { createRunTracker } from "@/lib/requestRun";
import { checkImageFile, checkMessage, sameSampleText, type ImageProblem } from "@/lib/requestInput";
import type {
  AnalysisResponse,
  AssessmentResponse,
  ConfirmationRequest,
  ConfirmationResponse,
  DemoMerchant,
  Language,
} from "@/lib/types";
import { AnalysisLoading } from "./AnalysisLoading";
import { AnalysisStep } from "./AnalysisStep";
import { CheckoutStep } from "./CheckoutStep";
import { JourneyProgress, type JourneyStep } from "./JourneyProgress";
import { RequestStep, type BackendMode } from "./RequestStep";
import { ResultStep } from "./ResultStep";


type FailureKey = SimpleErrorKey | "rateLimited";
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
}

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
  onDirtyChange,
  onActivityChange,
  onBackendTrouble,
  onRestart,
  onStartOver,
}: PaymentJourneyProps) {
  const initialSample = findSample(initialSampleId);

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

  const [amount, setAmount] = useState("");
  const [amountProblem, setAmountProblem] = useState<MoneyInputReason | null>(null);
  const [merchantId, setMerchantId] = useState("");
  const [handle, setHandle] = useState("");
  const [merchants, setMerchants] = useState<DemoMerchant[]>([]);
  const [directoryFailed, setDirectoryFailed] = useState(false);

  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("");
  const [busyKind, setBusyKind] = useState<"analyse" | "other" | null>(null);
  const [failure, setFailure] = useState<FailureKey | null>(null);

  const screenshot = useScreenshotPreview();
  const cooldown = useCooldown();
  const requestLock = useRef(false);
  const controllerRef = useRef<AbortController | null>(null);
  /** The latest analysis request. A result for an older or cancelled one is ignored. */
  const [analysisRuns] = useState(createRunTracker);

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
      controllerRef.current?.abort();
      controllerRef.current = null;
      cancelSpeech();
    },
    // The tracker is created once per journey (useState initialiser), so this still runs only on unmount.
    [analysisRuns],
  );

  const loadMerchants = useCallback(async () => {
    const result = await getMerchants(requestSignal());
    if (!result.ok) {
      if (result.kind !== "aborted") setDirectoryFailed(true);
      return;
    }
    setMerchants(result.data.merchants);
    setDirectoryFailed(false);
  }, [requestSignal]);

  useEffect(() => {
    // Load the recipient list once when the journey opens. The state updates happen after the response arrives.
    const controller = new AbortController();
    getMerchants(controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok) setMerchants(result.data.merchants);
      else if (result.kind !== "aborted") setDirectoryFailed(true);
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

  useEffect(() => {
    document.querySelector<HTMLElement>("[data-screen-heading]")?.focus();
  }, [step]);

  /**
   * Whatever depended on the old request goes with it: the analysis, any confirmation, any assessment, and the payment
   * the customer had typed for it. A new request never inherits an old proposed payment. Language is not involved:
   * changing it keeps all of this.
   */
  function discardResults() {
    setAnalysis(null);
    setConfirmation(null);
    setAssessment(null);
    setDemoFinished(false);
    setAmount("");
    setAmountProblem(null);
    setMerchantId("");
    setHandle("");
    setCancelledNotice(false);
  }

  function goTo(next: JourneyStep) {
    setFailure(null);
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

  /** Turn a failed API result into one customer-facing message and the right next screen. */
  function applyFailure(result: FailedResult) {
    switch (result.kind) {
      case "aborted":
        return;
      case "not_found":
        discardResults();
        setStep("request");
        setFailure("expired");
        return;
      case "conflict":
        setConfirmation(null);
        setAssessment(null);
        setStep("checkout");
        setFailure("stale");
        return;
      case "too_large":
        setFailure("large");
        return;
      case "unsupported_media":
        setFailure("unsupportedType");
        return;
      case "validation":
        setFailure("invalid");
        return;
      case "rate_limited":
        if (result.retryAfterSeconds) cooldown.start(result.retryAfterSeconds);
        setFailure("rateLimited");
        return;
      case "provider":
        setFailure("provider");
        return;
      case "network":
      case "unavailable":
        onBackendTrouble();
        setFailure("unavailable");
        return;
      case "timeout":
        setFailure("timeout");
        return;
      default:
        setFailure("unexpected");
    }
  }

  async function analyseRequest() {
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
    try {
      const result =
        mode === "text"
          ? await analyseText(text.trim(), run.signal)
          : await analyseImage(screenshot.file as File, run.signal);
      // The customer cancelled, started a new session, or sent a newer request: this answer is out of date.
      if (!analysisRuns.isCurrent(run.id)) return;
      if (!result.ok) return applyFailure(result);
      // A new analysis never inherits the payment typed for an earlier one.
      setConfirmation(null);
      setAssessment(null);
      setDemoFinished(false);
      setAmount("");
      setAmountProblem(null);
      setMerchantId("");
      setHandle("");
      setAnalysis(result.data);
      setStep("understand");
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
  async function runAssessment(confirmationId?: string) {
    if (!analysis || requestLock.current) return;
    const parsed = normalizeInrInput(amount);
    if (!parsed.ok) {
      setAmountProblem(parsed.reason);
      setStep("checkout");
      return;
    }
    setAmountProblem(null);
    if (soundEnabled) primeWarningAudio();
    requestLock.current = true;
    setBusy(true);
    setBusyKind("other");
    setBusyLabel(copy.checkout.submitting);
    setFailure(null);
    try {
      const result = await assessPayment(
        {
          analysis_id: analysis.analysis_id,
          proposed_payment: {
            amount: parsed.normalized,
            currency: "INR",
            recipient: merchantId ? { merchant_id: merchantId } : handle.trim() ? { handle: handle.trim() } : null,
          },
          confirmation_id: confirmationId ?? confirmation?.confirmation_id,
          language,
        },
        requestSignal(),
      );
      if (!result.ok) return applyFailure(result);
      setAssessment(result.data);
      setDemoFinished(false);
      setStep("result");
      if (result.data.outcome === "strong_warning" && soundEnabled) playWarningTone();
    } finally {
      setBusy(false);
      setBusyKind(null);
      requestLock.current = false;
    }
  }

  async function confirmIntendedAmount(body: ConfirmationRequest) {
    if (!analysis || requestLock.current) return;
    requestLock.current = true;
    setBusy(true);
    setBusyKind("other");
    setBusyLabel(copy.result.confirming);
    setFailure(null);
    let confirmationId: string | undefined;
    try {
      const result = await confirmAmount(analysis.analysis_id, body, requestSignal());
      if (!result.ok) return applyFailure(result);
      setConfirmation(result.data);
      confirmationId = result.data.confirmation_id;
    } finally {
      setBusy(false);
      setBusyKind(null);
      requestLock.current = false;
    }
    // Reassess with the returned confirmation id. This is the customer's own action, sent once.
    if (confirmationId) await runAssessment(confirmationId);
  }

  function useSuggestedPayment() {
    if (!suggestionSample) return;
    setAmount(suggestionSample.suggestedAmount ?? "");
    setAmountProblem(null);
    setMerchantId(suggestionSample.suggestedMerchantId ?? "");
    setHandle("");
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

  const waiting = cooldown.remainingSeconds > 0;
  const failureText =
    failure === null
      ? null
      : failure === "rateLimited"
        ? copy.errors.rateLimited(waiting ? cooldown.remainingSeconds : null)
        : copy.errors[failure];

  return (
    <div className="k-journey">
      <JourneyProgress copy={copy} current={step} />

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
          onAnalyse={analyseRequest}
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
        />
      ) : null}

      {step === "checkout" ? (
        <CheckoutStep
          copy={copy}
          amount={amount}
          onAmountChange={(value) => {
            setAmount(value);
            setAmountProblem(null);
            setAssessment(null);
          }}
          amountProblem={amountProblem}
          merchantId={merchantId}
          onMerchantChange={(value) => {
            setMerchantId(value);
            setHandle("");
            setAssessment(null);
          }}
          merchants={merchants}
          directoryFailed={directoryFailed}
          onReloadMerchants={loadMerchants}
          handle={handle}
          onHandleChange={(value) => {
            setHandle(value);
            setMerchantId("");
            setAssessment(null);
          }}
          suggestion={
            suggestionSample?.suggestedAmount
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

      {step === "result" && assessment ? (
        <ResultStep
          copy={copy}
          language={language}
          assessment={assessment}
          busy={busy || waiting}
          demoFinished={demoFinished}
          onFinishDemo={() => setDemoFinished(true)}
          onStartAnother={onRestart}
          onReviewDetails={() => {
            const next = assessment.outcome === "insufficient_information" ? "request" : "checkout";
            setAssessment(null);
            goTo(next);
          }}
          onUseRequestedAmount={(expectedAmount) => {
            setAmount(expectedAmount);
            setAmountProblem(null);
            setAssessment(null);
            goTo("checkout");
          }}
          onCancel={onRestart}
          onConfirm={confirmIntendedAmount}
          onListen={(spoken) => {
            if (!speak(spoken, language)) setFailure("speechUnsupported");
          }}
        />
      ) : null}
    </div>
  );
}
