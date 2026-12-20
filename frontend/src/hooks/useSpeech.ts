"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { warningVoice } from "@/lib/warningVoice";
import type { Language } from "@/lib/types";

/**
 * Reads text aloud with the browser voice, only when the customer presses a button. One utterance at a time: a new
 * one cancels the previous one. Playback stops when `stop` is called and when the component using the hook unmounts
 * (leaving the screen, a new session). A callback from an utterance that was replaced is ignored.
 */
export function useSpeech() {
  const [speaking, setSpeaking] = useState(false);
  const currentRef = useRef<SpeechSynthesisUtterance | null>(null);

  const available = () => typeof window !== "undefined" && "speechSynthesis" in window && Boolean(window.speechSynthesis);

  const stop = useCallback(() => {
    currentRef.current = null;
    if (available()) window.speechSynthesis.cancel();
    setSpeaking(false);
  }, []);

  /** Returns false when the browser has no speech synthesis. The written result is always complete on screen. */
  const speak = useCallback((text: string, language: Language, onFailure: () => void): boolean => {
    if (!available() || typeof SpeechSynthesisUtterance === "undefined") return false;
    currentRef.current = null;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = language === "hi" ? "hi-IN" : "en-IN";
    const voices = window.speechSynthesis.getVoices();
    const voice = warningVoice(voices, language);
    if (voice) utterance.voice = voice;
    else if (language === "hi" || voices.length) {
      setSpeaking(false);
      return false;
    }
    const finished = () => {
      if (currentRef.current !== utterance) return;
      currentRef.current = null;
      setSpeaking(false);
    };
    utterance.onend = finished;
    utterance.onerror = () => {
      if (currentRef.current !== utterance) return;
      finished();
      onFailure();
    };
    currentRef.current = utterance;
    setSpeaking(true);
    try {
      window.speechSynthesis.speak(utterance);
    } catch {
      finished();
      return false;
    }
    return true;
  }, []);

  useEffect(() => {
    // Ask the browser to populate its asynchronous voice list before the first click.
    if (available()) window.speechSynthesis.getVoices();
  }, []);

  useEffect(
    () => () => {
      currentRef.current = null;
      if (available()) window.speechSynthesis.cancel();
    },
    [],
  );

  return { speaking, speak, stop };
}
