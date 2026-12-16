"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { Language } from "@/lib/types";

/** The subset of the browser SpeechRecognition API that Kavach uses. */
interface RecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event?: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type RecognitionConstructor = new () => RecognitionLike;

export type VoiceStatus = "idle" | "awaiting_consent" | "listening";
export type VoiceProblem = "unsupported" | "error" | "denied" | "no_speech";

function recognitionConstructor(): RecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  const scope = window as unknown as {
    SpeechRecognition?: RecognitionConstructor;
    webkitSpeechRecognition?: RecognitionConstructor;
  };
  return scope.SpeechRecognition ?? scope.webkitSpeechRecognition ?? null;
}

interface VoiceOptions {
  language: Language;
  /** Called with the final transcript. The caller decides how it is combined with text already typed. */
  onTranscript: (transcript: string) => void;
  onProblem: (problem: VoiceProblem) => void;
}

/**
 * Browser speech recognition, started only by an explicit action and only after the customer has accepted a notice
 * that the browser may send audio to an external speech service. The acceptance lives in memory for the current
 * session only. Only final results are used (no interim text), one phrase at a time.
 */
export function useVoiceInput(options: VoiceOptions) {
  const [status, setStatus] = useState<VoiceStatus>("idle");
  const recognitionRef = useRef<RecognitionLike | null>(null);
  const consentGivenRef = useRef(false);
  const optionsRef = useRef(options);

  useEffect(() => {
    optionsRef.current = options;
  });

  const begin = useCallback(() => {
    const Constructor = recognitionConstructor();
    if (!Constructor) {
      setStatus("idle");
      optionsRef.current.onProblem("unsupported");
      return;
    }
    try {
      const recognition = new Constructor();
      recognitionRef.current = recognition;
      recognition.lang = optionsRef.current.language === "hi" ? "hi-IN" : "en-IN";
      recognition.continuous = false;
      recognition.interimResults = false;
      // Callbacks from a recognition that was aborted, replaced or has ended are ignored, so a late event can never
      // change a newer session or a different request.
      const isCurrent = () => recognitionRef.current === recognition;
      recognition.onresult = (event) => {
        if (!isCurrent()) return;
        const transcript = Array.from(event.results)
          .map((result) => result[0].transcript)
          .join(" ")
          .trim();
        if (transcript) optionsRef.current.onTranscript(transcript);
      };
      recognition.onerror = (event) => {
        if (!isCurrent()) return;
        recognitionRef.current = null;
        setStatus("idle");
        const code = event?.error;
        optionsRef.current.onProblem(
          code === "not-allowed" || code === "service-not-allowed"
            ? "denied"
            : code === "no-speech"
              ? "no_speech"
              : "error",
        );
      };
      recognition.onend = () => {
        if (!isCurrent()) return;
        recognitionRef.current = null;
        setStatus("idle");
      };
      recognition.start();
      setStatus("listening");
    } catch {
      setStatus("idle");
      optionsRef.current.onProblem("error");
    }
  }, []);

  /** The Speak button. Starts, or stops if already listening. Asks for consent the first time. */
  const toggle = useCallback(() => {
    if (status === "listening") {
      recognitionRef.current?.stop();
      return;
    }
    if (!recognitionConstructor()) {
      optionsRef.current.onProblem("unsupported");
      return;
    }
    if (consentGivenRef.current) begin();
    else setStatus("awaiting_consent");
  }, [begin, status]);

  const acceptNotice = useCallback(() => {
    consentGivenRef.current = true;
    begin();
  }, [begin]);

  const declineNotice = useCallback(() => setStatus("idle"), []);

  /** Stops listening immediately and discards any partial result. Used on reset and unmount. */
  const abort = useCallback(() => {
    recognitionRef.current?.abort();
    recognitionRef.current = null;
    setStatus("idle");
  }, []);

  useEffect(
    () => () => {
      recognitionRef.current?.abort();
      recognitionRef.current = null;
    },
    [],
  );

  return { status, toggle, acceptNotice, declineNotice, abort };
}
