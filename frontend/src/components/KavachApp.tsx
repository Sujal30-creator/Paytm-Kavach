"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeftIcon } from "@/components/Icons";
import { HomeScreen, type InputMode } from "@/components/home/HomeScreen";
import { IncidentJourney } from "@/components/incident/IncidentJourney";
import { PaymentJourney, type PaymentContext } from "@/components/payment/PaymentJourney";
import { AppHeader } from "@/components/shell/AppHeader";
import { BackendMode } from "@/components/shell/BackendMode";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { cancelSpeech } from "@/lib/alerts";
import { COPY } from "@/lib/copy";
import { getReadiness, resetDemoSessionId } from "@/lib/kavach";
import type { IncidentLink } from "@/lib/incidentFacts";
import type { IncidentResponse } from "@/lib/incidentTypes";
import type { Language, ReadinessResponse } from "@/lib/types";

type View = "home" | "payment" | "help";
type PendingLeave = "new_session" | "home" | null;

interface HelpSeed {
  key: number;
  link: IncidentLink | null;
  /** Open the incident held in memory instead of new questions. */
  resume: boolean;
}
interface JourneySeed {
  /** Changing the key starts a fresh journey (and discards the old one, including its screenshot preview). */
  key: number;
  mode: InputMode;
  sampleId: string | null;
}

/**
 * The application shell: header, language, sound preference, backend mode, navigation between the home screen, the
 * payment journey (PREVENT) and the help journey (PROTECT and RESOLVE), and the "new session" reset. One route, no
 * sensitive data in the URL or in browser storage: identifiers and the current incident live in memory only.
 */
export function KavachApp() {
  const [language, setLanguage] = useState<Language>("en");
  const [soundEnabled, setSoundEnabled] = useState(true);
  const [view, setView] = useState<View>("home");
  const [seed, setSeed] = useState<JourneySeed>({ key: 0, mode: "text", sampleId: null });
  /** The payment journey stays mounted (hidden) while linked help is open, so the customer can go back to it. */
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [helpSeed, setHelpSeed] = useState<HelpSeed | null>(null);
  const [helpKey, setHelpKey] = useState(0);
  /** The latest server copy of the incident created or opened in this session. Memory only. */
  const [currentIncident, setCurrentIncident] = useState<IncidentResponse | null>(null);
  const [journeyDirty, setJourneyDirty] = useState(false);
  const [journeyActive, setJourneyActive] = useState(false);
  const [helpDirty, setHelpDirty] = useState(false);
  const [helpActive, setHelpActive] = useState(false);
  const [pendingLeave, setPendingLeave] = useState<PendingLeave>(null);
  const [readiness, setReadiness] = useState<ReadinessResponse | null | undefined>(undefined);
  const copy = COPY[language];
  const backendMode = readiness?.modes.ai_execution_mode ?? null;
  const previousView = useRef<View>("home");
  /** The latest analysis and assessment identifiers of the payment journey, in memory only. */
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

  // Move focus to the visible screen's heading when the view changes (not on the first render).
  useEffect(() => {
    if (previousView.current !== view) {
      document.getElementById(`view-${view}`)?.querySelector<HTMLElement>("[data-screen-heading]")?.focus();
    }
    previousView.current = view;
  }, [view]);

  function startCheck(mode: InputMode, sampleId?: string) {
    setJourneyDirty(false);
    setSeed((current) => ({ key: current.key + 1, mode, sampleId: sampleId ?? null }));
    setPaymentOpen(true);
    setView("payment");
  }

  function startHelp(link: IncidentLink | null, resume = false) {
    setHelpDirty(false);
    setHelpActive(false);
    setHelpKey((key) => key + 1);
    setHelpSeed({ key: helpKey + 1, link, resume });
    setView("help");
  }

  /** "Get help" from a payment result. The same check reopens the help already started for it. */
  function helpFromPayment(link: IncidentLink) {
    if (helpSeed && helpSeed.link?.analysisId === link.analysisId && helpSeed.link?.assessmentId === link.assessmentId) {
      setView("help");
      return;
    }
    startHelp(link);
  }

  const resetEverything = useCallback(() => {
    cancelSpeech();
    resetDemoSessionId();
    paymentContext.current = null;
    setJourneyDirty(false);
    setJourneyActive(false);
    setHelpDirty(false);
    setHelpActive(false);
    setPaymentOpen(false);
    setHelpSeed(null);
    setCurrentIncident(null);
    setSeed((current) => ({ key: current.key + 1, mode: "text", sampleId: null }));
    setView("home");
  }, []);

  const dirty = (paymentOpen && journeyDirty) || (helpSeed !== null && helpDirty);

  function requestLeave(kind: Exclude<PendingLeave, null>) {
    if (view !== "home" && dirty) {
      setPendingLeave(kind);
      return;
    }
    if (kind === "new_session") resetEverything();
    else goHome();
  }

  /** Leave both journeys. The session and any incident record stay: Resume brings the incident back. */
  function goHome() {
    cancelSpeech();
    setJourneyDirty(false);
    setJourneyActive(false);
    setHelpDirty(false);
    setHelpActive(false);
    setPaymentOpen(false);
    setHelpSeed(null);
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

  const backToPayment = helpSeed?.link && paymentOpen ? () => setView("payment") : undefined;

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
        languageLocked={journeyActive || helpActive}
      />
      <div className="k-demo-strip">
        <p>{copy.demoStrip}</p>
      </div>

      <main id="main-content" className="k-main">
        {view === "home" ? (
          <div id="view-home">
            <HomeScreen
              copy={copy}
              language={language}
              onStartCheck={startCheck}
              onStartHelp={() => startHelp(null)}
              resume={
                currentIncident
                  ? { demoReference: currentIncident.demo_reference, onResume: () => startHelp(null, true) }
                  : null
              }
            />
          </div>
        ) : null}
        {paymentOpen ? (
          <div id="view-payment" className="k-journey-wrap" hidden={view !== "payment"}>
            <Button variant="tertiary" className="k-backhome" icon={<ChevronLeftIcon />} onClick={() => requestLeave("home")}>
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
              onRestart={() => goHome()}
              onStartOver={() => requestLeave("new_session")}
              onPaymentContextChange={rememberPaymentContext}
              onGetHelp={helpFromPayment}
            />
          </div>
        ) : null}
        {helpSeed ? (
          <div id="view-help" className="k-journey-wrap k-journey-wrap--help" hidden={view !== "help"}>
            <Button variant="tertiary" className="k-backhome" icon={<ChevronLeftIcon />} onClick={() => requestLeave("home")}>
              {copy.journey.backHome}
            </Button>
            <IncidentJourney
              key={helpSeed.key}
              copy={copy}
              language={language}
              link={helpSeed.link}
              resumeIncident={helpSeed.resume ? currentIncident : null}
              onIncidentChange={setCurrentIncident}
              onDirtyChange={setHelpDirty}
              onActivityChange={setHelpActive}
              onBackendTrouble={refreshReadiness}
              onHome={() => requestLeave("home")}
              onBackToPayment={backToPayment}
              onStartStandalone={() => startHelp(null)}
            />
          </div>
        ) : null}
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
