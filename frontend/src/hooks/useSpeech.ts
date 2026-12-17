"use client";
import { useCallback, useEffect, useRef, useState } from "react";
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
  const speak = useCallback((text: string, language: Language): boolean => {
    if (!available()) return false;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = language === "hi" ? "hi-IN" : "en-IN";
    const finished = () => {
      if (currentRef.current !== utterance) return;
      currentRef.current = null;
      setSpeaking(false);
    };
    utterance.onend = finished;
    utterance.onerror = finished;
    currentRef.current = utterance;
    window.speechSynthesis.speak(utterance);
    setSpeaking(true);
    return true;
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
