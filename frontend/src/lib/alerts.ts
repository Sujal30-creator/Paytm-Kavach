import type { Language } from "./types";

/**
 * Optional sensory cues for a strong warning: a short tone and a vibration. Both are best-effort and silent
 * failures are fine. Audio can only start after a user gesture, so it is primed by the button press that
 * starts the check.
 */
let audioContext: AudioContext | null = null;

export function primeWarningAudio(): void {
  try {
    audioContext ??= new AudioContext();
    void audioContext.resume().catch(() => {});
  } catch {
    /* sound is optional */
  }
}

export function playWarningTone(): void {
  try {
    const context = audioContext;
    if (context?.state === "running") {
      const oscillator = context.createOscillator();
      const gain = context.createGain();
      oscillator.frequency.value = 440;
      gain.gain.setValueAtTime(0.08, context.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, context.currentTime + 0.35);
      oscillator.connect(gain);
      gain.connect(context.destination);
      oscillator.start();
      oscillator.stop(context.currentTime + 0.35);
    }
    navigator.vibrate?.([120, 80, 120]);
  } catch {
    /* sound and vibration are optional */
  }
}

/** Speak a sentence with the browser voice. Returns false when speech synthesis is not available. */
export function speak(text: string, language: Language): boolean {
  if (typeof window === "undefined" || !("speechSynthesis" in window) || !window.speechSynthesis) return false;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = language === "hi" ? "hi-IN" : "en-IN";
  window.speechSynthesis.speak(utterance);
  return true;
}

export function cancelSpeech(): void {
  if (typeof window !== "undefined" && "speechSynthesis" in window && window.speechSynthesis) {
    window.speechSynthesis.cancel();
  }
}
