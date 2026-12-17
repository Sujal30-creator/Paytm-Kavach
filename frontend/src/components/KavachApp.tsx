"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeftIcon } from "@/components/Icons";
import { HomeScreen, type InputMode } from "@/components/home/HomeScreen";
import { PaymentJourney, type PaymentContext } from "@/components/payment/PaymentJourney";
import { AppHeader } from "@/components/shell/AppHeader";
import { BackendMode } from "@/components/shell/BackendMode";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { cancelSpeech } from "@/lib/alerts";
import { COPY } from "@/lib/copy";
import { getReadiness, resetDemoSessionId } from "@/lib/kavach";
import type { Language, ReadinessResponse } from "@/lib/types";

type View = "home" | "payment";
type PendingLeave = "new_session" | "home" | null;

interface JourneySeed {
  /** Changing the key starts a fresh journey (and discards the old one, including its screenshot preview). */
  key: number;
  mode: InputMode;
  sampleId: string | null;
}

/**
 * The application shell: header, language, sound preference, backend mode, navigation between the home screen and
 * the payment journey, and the "new session" reset. One route, no sensitive data in the URL.
 */
export function KavachApp() {
  const [language, setLanguage] = useState<Language>("en");
  const [soundEnabled, setSoundEnabled] = useState(true);
  const [view, setView] = useState<View>("home");
  const [seed, setSeed] = useState<JourneySeed>({ key: 0, mode: "text", sampleId: null });
  const [journeyDirty, setJourneyDirty] = useState(false);
  const [journeyActive, setJourneyActive] = useState(false);
  const [pendingLeave, setPendingLeave] = useState<PendingLeave>(null);
  const [readiness, setReadiness] = useState<ReadinessResponse | null | undefined>(undefined);
  const copy = COPY[language];
  const backendMode = readiness?.modes.ai_execution_mode ?? null;
  const previousView = useRef<View>("home");
  /**
   * Integration point for the Phase 3 "Get help" journey: the latest analysis and assessment identifiers, in memory
   * only (never in a URL or browser storage). Nothing reads it yet. It does not mean a payment was made.
   */
  const paymentContext = useRef<PaymentContext | null>(null);
  const rememberPaymentContext = useCallback((context: PaymentContext | null) => {
    paymentContext.current = context;
  }, []);

  // Keep the document language in step with the selected language.
  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  // Check the backend mode once when the app opens. Never on a timer.
  const refreshReadiness = useCallback(() => {
    getReadiness().then(setReadiness);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    getReadiness(controller.signal).then((result) => {
      if (!controller.signal.aborted) setReadiness(result);
    });
    return () => controller.abort();
  }, []);

  // Move focus to the new screen's heading when the view changes (not on the first render).
  useEffect(() => {
    if (previousView.current !== view && view === "home") {
      document.querySelector<HTMLElement>("[data-screen-heading]")?.focus();
    }
    previousView.current = view;
  }, [view]);

  function startCheck(mode: InputMode, sampleId?: string) {
    setJourneyDirty(false);
    setSeed((current) => ({ key: current.key + 1, mode, sampleId: sampleId ?? null }));
    setView("payment");
  }

  const resetEverything = useCallback(() => {
    cancelSpeech();
    resetDemoSessionId();
    paymentContext.current = null;
    setJourneyDirty(false);
    setJourneyActive(false);
    setSeed((current) => ({ key: current.key + 1, mode: "text", sampleId: null }));
    setView("home");
  }, []);

  function requestLeave(kind: Exclude<PendingLeave, null>) {
    if (view === "payment" && journeyDirty) {
      setPendingLeave(kind);
      return;
    }
    if (kind === "new_session") resetEverything();
    else goHome();
  }

  function goHome() {
    cancelSpeech();
    setJourneyDirty(false);
    setJourneyActive(false);
    setSeed((current) => ({ ...current, key: current.key + 1 }));
    setView("home");
  }

  function confirmLeave() {
    const kind = pendingLeave;
    setPendingLeave(null);
    if (kind === "new_session") resetEverything();
    else if (kind === "home") goHome();
  }

  const leaveCopy =
    pendingLeave === "home"
      ? { title: copy.leave.title, body: copy.leave.body, confirm: copy.leave.confirm }
      : { title: copy.reset.title, body: copy.reset.body, confirm: copy.reset.confirm };

  return (
    <div className="k-app" lang={language}>
      <a className="k-skip" href="#main-content">
        {copy.skipToContent}
      </a>
      <AppHeader
        copy={copy}
        language={language}
        onLanguageChange={(next) => {
          cancelSpeech();
          setLanguage(next);
        }}
        soundEnabled={soundEnabled}
        onSoundToggle={() => setSoundEnabled((current) => !current)}
        onNewSession={() => requestLeave("new_session")}
        onBrandClick={() => requestLeave("home")}
        languageLocked={journeyActive}
      />
      <div className="k-demo-strip">
        <p>{copy.demoStrip}</p>
      </div>

      <main id="main-content" className="k-main">
        {view === "home" ? (
          <HomeScreen copy={copy} language={language} onStartCheck={startCheck} />
        ) : (
          <div className="k-journey-wrap">
            <Button
              variant="tertiary"
              className="k-backhome"
              icon={<ChevronLeftIcon />}
              onClick={() => requestLeave("home")}
            >
              {copy.journey.backHome}
            </Button>
            <PaymentJourney
              key={seed.key}
              copy={copy}
              language={language}
              soundEnabled={soundEnabled}
              initialMode={seed.mode}
              backendMode={backendMode}
              initialSampleId={seed.sampleId}
              onDirtyChange={setJourneyDirty}
              onActivityChange={setJourneyActive}
              onBackendTrouble={refreshReadiness}
              onRestart={resetEverything}
              onStartOver={() => requestLeave("new_session")}
              onPaymentContextChange={rememberPaymentContext}
            />
          </div>
        )}
      </main>

      <footer className="k-footer">
        <p>{copy.footer}</p>
        <BackendMode copy={copy} readiness={readiness} />
      </footer>

      <ConfirmDialog
        open={pendingLeave !== null}
        title={leaveCopy.title}
        body={leaveCopy.body}
        confirmLabel={leaveCopy.confirm}
        cancelLabel={copy.reset.cancel}
        tone="danger"
        onConfirm={confirmLeave}
        onCancel={() => setPendingLeave(null)}
      />
    </div>
  );
}
