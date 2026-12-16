"use client";
import { useId, useState } from "react";
import { MicIcon, StopIcon } from "@/components/Icons";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import { countCharacters, counterState, MAX_TEXT_CHARS, type MessageProblem } from "@/lib/requestInput";
import type { VoiceStatus } from "@/hooks/useVoiceInput";
import type { Language } from "@/lib/types";
interface MessageComposerProps {
  copy: Copy;
  language: Language;
  text: string;
  onTextChange: (text: string) => void;
  problem: MessageProblem | null;
  busy: boolean;
  voiceStatus: VoiceStatus;
  onVoiceToggle: () => void;
  onVoiceCancel: () => void;
  pendingTranscript: string | null;
  onAppendTranscript: () => void;
  onReplaceWithTranscript: () => void;
  onDiscardTranscript: () => void;
}
function formatCount(value: number, language: Language): string {
  return value.toLocaleString(language === "hi" ? "hi-IN" : "en-IN");
}
/**
 * The message field with its tools: character counter, clear, an explicit paste button and voice input.
 * It never changes the text by itself: nothing is trimmed, truncated or sent while typing, and the clipboard is read
 * only when the customer presses the paste button.
 */
export function MessageComposer({
  copy,
  language,
  text,
  onTextChange,
  problem,
  busy,
  voiceStatus,
  onVoiceToggle,
  onVoiceCancel,
  pendingTranscript,
  onAppendTranscript,
  onReplaceWithTranscript,
  onDiscardTranscript,
}: MessageComposerProps) {
  const t = copy.request;
  const helpId = useId();
  const counterId = useId();
  const errorId = useId();
  const [clipboardNote, setClipboardNote] = useState<"blocked" | "empty" | null>(null);
  const listening = voiceStatus === "listening";
  const characters = countCharacters(text);
  const state = counterState(characters);
  const overBy = characters - MAX_TEXT_CHARS;
  const showError = problem !== null;
  async function pasteFromClipboard() {
    setClipboardNote(null);
    try {
      const pasted = await navigator.clipboard.readText();
      if (!pasted) {
        setClipboardNote("empty");
        return;
      }
      onTextChange(text ? `${text.trimEnd()}\n${pasted}` : pasted);
    } catch {
      setClipboardNote("blocked");
    }
  }
  const clipboardAvailable = typeof navigator !== "undefined" && typeof navigator.clipboard?.readText === "function";
  const describedBy = [helpId, counterId, showError ? errorId : null].filter(Boolean).join(" ");
  return (
    <div className="k-stack">
      <div className="k-field">
        <label htmlFor="message-input" className="k-label">
          {t.messageLabel}
        </label>
        <textarea
          id="message-input"
          className="k-textarea k-textarea--request"
          value={text}
          disabled={busy}
          placeholder={t.messagePlaceholder}
          aria-invalid={showError ? true : undefined}
          aria-describedby={describedBy}
          onChange={(event) => onTextChange(event.target.value)}
        />
        <div className="k-composer__meta">
          <p id={helpId} className="k-hint">
            {t.messageHelp}
          </p>
          <p
            id={counterId}
            className={`k-counter k-counter--${state}`}
            // The counter is not announced on every keystroke. Over the limit, the error below is announced instead.
          >
            {state === "over" ? t.counterOver(formatCount(overBy, language)) : t.counter(formatCount(characters, language), formatCount(MAX_TEXT_CHARS, language))}
          </p>
        </div>
        {showError ? (
          <p id={errorId} className="k-field__error" role="alert">
            {problem === "empty" ? t.problemEmpty : t.problemTooLong(formatCount(MAX_TEXT_CHARS, language))}
          </p>
        ) : null}
      </div>
      <div className="k-tools" role="group" aria-label={t.messageLabel}>
        {clipboardAvailable ? (
          <Button variant="secondary" disabled={busy || listening} onClick={pasteFromClipboard}>
            {t.pasteFromClipboard}
          </Button>
        ) : null}
        <Button variant="secondary" disabled={busy || text.length === 0} onClick={() => onTextChange("")}>
          {t.clearMessage}
        </Button>
        <Button
          variant="secondary"
          icon={listening ? <StopIcon /> : <MicIcon />}
          disabled={busy}
          aria-pressed={listening}
          onClick={onVoiceToggle}
        >
          {listening ? t.stopListening : t.speak}
        </Button>
        {listening ? (
          <Button variant="tertiary" onClick={onVoiceCancel}>
            {t.voiceCancel}
          </Button>
        ) : null}
      </div>
      <p className="k-hint" role={listening ? "status" : undefined}>
        {listening ? t.listening : t.voiceHint}
      </p>
      {clipboardNote ? (
        <Alert tone="info">{clipboardNote === "blocked" ? t.clipboardBlocked : t.clipboardEmpty}</Alert>
      ) : null}
      {pendingTranscript !== null ? (
        <div className="k-review" role="group" aria-label={t.voiceReviewTitle}>
          <p className="k-label">{t.voiceReviewTitle}</p>
          <blockquote className="k-review__text">{pendingTranscript}</blockquote>
          <div className="k-row">
            <Button variant="primary" onClick={onAppendTranscript}>
              {t.voiceAppend}
            </Button>
            <Button variant="secondary" onClick={onReplaceWithTranscript}>
              {t.voiceReplace}
            </Button>
            <Button variant="tertiary" onClick={onDiscardTranscript}>
              {t.voiceDiscard}
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
