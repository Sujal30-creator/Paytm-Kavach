"use client";
import type { RefObject } from "react";
import type { InputMode } from "@/components/home/HomeScreen";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import type { VoiceStatus } from "@/hooks/useVoiceInput";
import type { Copy } from "@/lib/copy";
import type { ImageProblem, MessageProblem } from "@/lib/requestInput";
import type { Language } from "@/lib/types";
import { MessageComposer } from "./request/MessageComposer";
import { SamplePicker } from "./request/SamplePicker";
import { ScreenshotUploader } from "./request/ScreenshotUploader";
export type BackendMode = "mock" | "live" | null;
/** What the screen says about the sample the customer chose. `null` means no sample is in play. */
export interface SampleStatus {
  id: string;
  title: string;
  /** The text still equals the documented sample exactly (apart from case and spacing). */
  unchanged: boolean;
}
interface RequestStepProps {
  copy: Copy;
  language: Language;
  mode: InputMode;
  onModeChange: (mode: InputMode) => void;
  backendMode: BackendMode;
  text: string;
  onTextChange: (text: string) => void;
  textProblem: MessageProblem | null;
  sample: SampleStatus | null;
  /** Whether the current text is one of the documented samples. Used in demo mode only. */
  textIsKnownSample: boolean;
  samplesOpen: boolean;
  onSamplesOpenChange: (open: boolean) => void;
  onPickSample: (sampleId: string) => void;
  voice: {
    status: VoiceStatus;
    onToggle: () => void;
    onCancel: () => void;
    onAcceptNotice: () => void;
    onDeclineNotice: () => void;
  };
  /** A phrase heard while the text box already had text. The customer decides what to do with it. */
  pendingTranscript: string | null;
  onAppendTranscript: () => void;
  onReplaceWithTranscript: () => void;
  onDiscardTranscript: () => void;
  screenshotInputRef: RefObject<HTMLInputElement | null>;
  screenshotPreviewUrl: string;
  screenshotName: string | null;
  screenshotType: string | null;
  screenshotSize: number | null;
  screenshotProblem: { reason: ImageProblem; size: number } | null;
  onScreenshotSelect: (file: File) => void;
  onScreenshotRemove: () => void;
  busy: boolean;
  analyseDisabled: boolean;
  onAnalyse: () => void;
}
/**
 * Step 1: share the payment request as a message or a screenshot. Everything here is input. Analysing only reads the
 * request, and the screen says so next to the main button.
 */
export function RequestStep({
  copy,
  language,
  mode,
  onModeChange,
  backendMode,
  text,
  onTextChange,
  textProblem,
  sample,
  textIsKnownSample,
  samplesOpen,
  onSamplesOpenChange,
  onPickSample,
  voice,
  pendingTranscript,
  onAppendTranscript,
  onReplaceWithTranscript,
  onDiscardTranscript,
  screenshotInputRef,
  screenshotPreviewUrl,
  screenshotName,
  screenshotType,
  screenshotSize,
  screenshotProblem,
  onScreenshotSelect,
  onScreenshotRemove,
  busy,
  analyseDisabled,
  onAnalyse,
}: RequestStepProps) {
  const t = copy.request;
  const modeNotice = backendMode === "mock" ? t.modeNoticeMock : backendMode === "live" ? t.modeNoticeLive : null;
  return (
    <section className="k-panel k-panel--request" aria-labelledby="request-heading">
      <header className="k-panel__head">
        <h1 id="request-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
          {t.heading}
        </h1>
        <p className="k-muted">{t.lead}</p>
      </header>
      <div className="k-seg k-seg--light k-seg--wide" role="group" aria-label={t.modeGroup}>
        <button
          type="button"
          className="k-seg__button"
          aria-pressed={mode === "text"}
          disabled={busy}
          onClick={() => onModeChange("text")}
        >
          {t.modeText}
        </button>
        <button
          type="button"
          className="k-seg__button"
          aria-pressed={mode === "image"}
          disabled={busy}
          onClick={() => onModeChange("image")}
        >
          {t.modeImage}
        </button>
      </div>
      {mode === "text" ? (
        <div className="k-stack">
          {sample?.unchanged ? <Alert tone="info">{t.sampleLoaded(sample.title)}</Alert> : null}
          {sample && !sample.unchanged ? <p className="k-hint">{t.sampleEdited}</p> : null}
          <MessageComposer
            copy={copy}
            language={language}
            text={text}
            onTextChange={onTextChange}
            problem={textProblem}
            busy={busy}
            voiceStatus={voice.status}
            onVoiceToggle={voice.onToggle}
            onVoiceCancel={voice.onCancel}
            pendingTranscript={pendingTranscript}
            onAppendTranscript={onAppendTranscript}
            onReplaceWithTranscript={onReplaceWithTranscript}
            onDiscardTranscript={onDiscardTranscript}
          />
          {backendMode === "mock" && text.trim() ? (
            <p className="k-hint k-hint--status">{textIsKnownSample ? t.sampleRecognised : t.sampleNotRecognised}</p>
          ) : null}
          <SamplePicker
            copy={copy}
            language={language}
            open={samplesOpen}
            onOpenChange={onSamplesOpenChange}
            selectedId={sample?.unchanged ? sample.id : null}
            disabled={busy}
            onPick={onPickSample}
          />
        </div>
      ) : (
        <ScreenshotUploader
          copy={copy}
          inputRef={screenshotInputRef}
          previewUrl={screenshotPreviewUrl}
          fileName={screenshotName}
          fileType={screenshotType}
          fileSize={screenshotSize}
          problem={screenshotProblem}
          disabled={busy}
          onSelect={onScreenshotSelect}
          onRemove={onScreenshotRemove}
        />
      )}
      <div className="k-notes">
        {modeNotice ? <p className="k-note">{modeNotice}</p> : null}
        <p className="k-note">{t.privacyNote}</p>
      </div>
      <div className="k-actions">
        <Button variant="primary" size="lg" block loading={busy} disabled={analyseDisabled} onClick={onAnalyse}>
          {busy ? t.analysing : t.analyse}
        </Button>
        <p className="k-hint k-hint--center">{t.analyseNote}</p>
      </div>
      <ConfirmDialog
        open={voice.status === "awaiting_consent"}
        title={t.voiceConsentTitle}
        body={t.voiceConsentBody}
        confirmLabel={t.voiceConsentContinue}
        cancelLabel={t.voiceConsentCancel}
        onConfirm={voice.onAcceptNotice}
        onCancel={voice.onDeclineNotice}
      />
    </section>
  );
}
