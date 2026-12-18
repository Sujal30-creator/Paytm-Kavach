"use client";

import type { GuidedScenario } from "@/lib/guidedScenarios";
import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeftIcon } from "@/components/Icons";
import { HomeScreen, type InputMode } from "@/components/home/HomeScreen";
import { IncidentJourney } from "@/components/incident/IncidentJourney";
import { AnomalySimulator } from "@/components/payment/AnomalySimulator";
import { PaymentJourney, type PaymentContext } from "@/components/payment/PaymentJourney";
import { AppHeader } from "@/components/shell/AppHeader";
import { BackendMode } from "@/components/shell/BackendMode";
import { ReadinessNotice } from "@/components/shell/ReadinessNotice";
import { useBackendReadiness } from "@/components/shell/useBackendReadiness";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { cancelSpeech } from "@/lib/alerts";
import { COPY } from "@/lib/copy";
import { resetDemoSessionId } from "@/lib/kavach";
import type { IncidentLink } from "@/lib/incidentFacts";
import type { IncidentResponse } from "@/lib/incidentTypes";
import type { Language } from "@/lib/types";

type View = "home" | "payment" | "help" | "anomaly";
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
  /** A guided scenario (synthetic input and a checkout suggestion), or null for a normal check. */
  scenarioId: string | null;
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
  const [seed, setSeed] = useState<JourneySeed>({ key: 0, mode: "text", sampleId: null, scenarioId: null });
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
  const { readiness, phase: readinessPhase, justBecameReady, recheck: refreshReadiness } = useBackendReadiness();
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

  // Move focus to the visible screen's heading when the view changes (not on the first render).
  useEffect(() => {
    if (previousView.current !== view) {
      document.getElementById(`view-${view}`)?.querySelector<HTMLElement>("[data-screen-heading]")?.focus();
    }
    previousView.current = view;
  }, [view]);

  function startCheck(mode: InputMode, sampleId?: string) {
    setJourneyDirty(false);
    setSeed((current) => ({ key: current.key + 1, mode, sampleId: sampleId ?? null, scenarioId: null }));
    setPaymentOpen(true);
    setView("payment");
  }

  /** A guided scenario opens a fresh payment check with its synthetic input; the customer runs every step. */
  function startScenario(scenario: GuidedScenario) {
    if (scenario.start.kind !== "text" && scenario.start.kind !== "image") return;
    setJourneyDirty(false);
    const sampleId = scenario.start.kind === "text" ? scenario.start.sampleId : null;
    const mode: InputMode = scenario.start.kind === "image" ? "image" : "text";
    setSeed((current) => ({ key: current.key + 1, mode, sampleId, scenarioId: scenario.id }));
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
    setSeed((current) => ({ key: current.key + 1, mode: "text", sampleId: null, scenarioId: null }));
    setView("home");
  }, []);

  const dirty = (paymentOpen && journeyDirty) || (helpSeed !== null && helpDirty);
  const pending = journeyActive || helpActive;
  /** What a new session would take away from the customer. Any of these asks first. */
  const sessionLoss = { incident: currentIncident?.demo_reference ?? null, work: dirty, pending };
  const [focusHome, setFocusHome] = useState(0);

  function requestLeave(kind: Exclude<PendingLeave, null>) {
    if (kind === "new_session") {
      if (sessionLoss.incident || sessionLoss.work || sessionLoss.pending) {
        setPendingLeave(kind);
        return;
      }
      resetEverything();
      setFocusHome((n) => n + 1);
      return;
    }
    // Going home never resets the session. It asks only when answers on screen or a running request would be lost.
    if (view !== "home" && (dirty || pending)) {
      setPendingLeave(kind);
      return;
    }
    goHome();
  }

  // After a confirmed reset, focus the home heading (also when the home screen was already showing).
  useEffect(() => {
    if (focusHome > 0) document.querySelector<HTMLElement>("#view-home [data-screen-heading]")?.focus();
  }, [focusHome]);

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
    if (kind === "new_session") {
      // The session id rotates exactly once. The journeys unmount, which cancels their requests, so a late answer
      // from the old session can never restore old state.
      resetEverything();
      setFocusHome((n) => n + 1);
    } else if (kind === "home") goHome();
  }

  const leaveCopy =
    pendingLeave === "home"
      ? {
          title: copy.leave.title,
          body: [dirty ? copy.leave.body : null, pending ? copy.leave.pending : null].filter(Boolean).join(" ") || copy.leave.body,
          confirm: copy.leave.confirm,
          cancel: copy.leave.cancel,
        }
      : {
          title: copy.reset.title,
          body:
            [
              sessionLoss.incident ? copy.reset.incident(sessionLoss.incident) : null,
              sessionLoss.work ? copy.reset.work : null,
              sessionLoss.pending ? copy.reset.pending : null,
              sessionLoss.incident ? null : copy.reset.noServerChange,
            ]
              .filter(Boolean)
              .join(" ") || copy.reset.body,
          confirm: copy.reset.confirm,
          cancel: copy.reset.cancel,
        };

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
        <ReadinessNotice copy={copy} phase={readinessPhase} justBecameReady={justBecameReady} onRetry={refreshReadiness} />
        {view === "home" ? (
          <div id="view-home">
            <HomeScreen
              copy={copy}
              language={language}
              onStartCheck={startCheck}
              onStartHelp={() => startHelp(null)}
              onStartAnomalyDemo={() => setView("anomaly")}
              onStartScenario={startScenario}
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
              initialScenarioId={seed.scenarioId}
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
              backendMode={backendMode}
              onHome={() => requestLeave("home")}
              onBackToPayment={backToPayment}
              onStartStandalone={() => startHelp(null)}
            />
          </div>
        ) : null}
        {view === "anomaly" ? (
          <div id="view-anomaly" className="k-journey-wrap">
            <Button variant="tertiary" className="k-backhome" icon={<ChevronLeftIcon />} onClick={() => setView("home")}>
              {copy.journey.backHome}
            </Button>
            <AnomalySimulator language={language} onDone={() => setView("home")} />
          </div>
        ) : null}
      </main>

      <footer className="k-footer">
        <p>{copy.footer}</p>
        <BackendMode copy={copy} readiness={readiness} phase={readinessPhase} />
      </footer>

      <ConfirmDialog
        open={pendingLeave !== null}
        title={leaveCopy.title}
        body={leaveCopy.body}
        confirmLabel={leaveCopy.confirm}
        cancelLabel={leaveCopy.cancel}
        tone="danger"
        onConfirm={confirmLeave}
        onCancel={() => setPendingLeave(null)}
      />
    </div>
  );
}
