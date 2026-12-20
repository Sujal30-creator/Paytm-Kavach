"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { useCooldown } from "@/hooks/useCooldown";
import type { Copy } from "@/lib/copy";
import { INCIDENT_COPY } from "@/lib/incidentCopy";
import {
  buildFacts,
  EMPTY_INTAKE,
  factsKey,
  intakeFromIncident,
  linkFromIncident,
  planIncidentError,
  type FactProblems,
  type IncidentErrorMessage,
  type IncidentLink,
  type IncidentOperation,
  type IntakeState,
} from "@/lib/incidentFacts";
import type { CustomerFacts, ExternalChannel, IncidentCategory, IncidentResponse, ProtectionPlan, Provenance } from "@/lib/incidentTypes";
import { createIncident, draftIncident, getIncident, getProtectionPlan, patchIncident, type ApiResult } from "@/lib/kavach";
import { Saathi } from "./Saathi";
import { GuideContext, GuidePrompt } from "./HelpGuide";
import { capabilities, draftRequest, planDraftError, planLifecycleError, type IncidentTab, type ResolveAction, type ResolveErrorPlan, type ResolveFailure } from "@/lib/resolve";
import { normalizeInrInput } from "@/lib/money";
import { createRunTracker } from "@/lib/requestRun";
import type { Language } from "@/lib/types";
import type { FactStep } from "./FactRows";
import { IncidentOverview } from "./IncidentOverview";
import { IncidentReview } from "./IncidentReview";
import { CategoryStep, DetailsStep, SensitiveStep, StatusStep } from "./IntakeSteps";
import { ProtectionPlanView } from "./ProtectionPlanView";

type Screen = "intake" | "plan" | "review" | "overview" | "edit" | "edit_review" | "gone";
const STEP_ORDER: FactStep[] = ["status", "category", "sensitive", "details"];
type Busy = "plan" | "create" | "update" | "refresh" | "link" | null;
type Failure = Extract<ApiResult<unknown>, { ok: false }>;

interface IncidentJourneyProps {
  copy: Copy;
  language: Language;
  /** A linked payment check. Only a starting point: it never implies that a payment was made. */
  link: IncidentLink | null;
  /** An incident from this session, kept in memory by the app, to resume. */
  resumeIncident: IncidentResponse | null;
  /** The latest server copy of the incident, or null when it is gone. Kept in memory only. */
  onIncidentChange: (incident: IncidentResponse | null) => void;
  onDirtyChange: (dirty: boolean) => void;
  onActivityChange: (active: boolean) => void;
  onBackendTrouble: () => void;
  /** The backend's AI execution mode from readiness, or null when unknown. Used only for the AI disclosure. */
  backendMode: "mock" | "live" | null;
  onHome: () => void;
  /** Present when the payment review this help started from is still open. */
  onBackToPayment?: () => void;
  onStartStandalone: () => void;
}

/** The facts without their language: a plan in the other language is still a plan for the same answers. */
function planKey(facts: CustomerFacts): string {
  const { language: _language, ...rest } = facts;
  void _language;
  return factsKey(rest);
}

/**
 * The PROTECT journey and the start of RESOLVE: questions, the server's protection plan, review, the incident
 * record, its overview and edits. All requests go through the shared API client. Nothing is retried automatically.
 * Reads (plan, incident) ignore late answers. Changes (create, edit) are one at a time and, after an unknown
 * outcome, the incident is read back instead of being sent again.
 */
export function IncidentJourney({
  copy,
  language,
  link: initialLink,
  resumeIncident,
  onIncidentChange,
  onDirtyChange,
  onActivityChange,
  onBackendTrouble,
  backendMode,
  onHome,
  onBackToPayment,
  onStartStandalone,
}: IncidentJourneyProps) {
  const t = INCIDENT_COPY[language];
  const [autoRead,setAutoRead]=useState(false);
  const [guided,setGuided] = useState(false);
  const [active,setActive] = useState("");
  const [screen, setScreen] = useState<Screen>(resumeIncident ? "overview" : "intake");
  const [stepIndex, setStepIndex] = useState(0);
  const [state, setState] = useState<IntakeState>(EMPTY_INTAKE);
  const [notSure, setNotSure] = useState(false);
  const [problems, setProblems] = useState<FactProblems>({});
  const [missing, setMissing] = useState(false);
  const [link, setLink] = useState<IncidentLink | null>(initialLink);
  const [linkState, setLinkState] = useState<"checking" | "ok" | "gone" | null>(initialLink ? "checking" : null);
  const [linkContext, setLinkContext] = useState<ProtectionPlan["context"] | null>(null);
  const [plan, setPlan] = useState<{ key: string; plan: ProtectionPlan } | null>(null);
  const [suggested, setSuggested] = useState<IncidentCategory | null>(null);
  const [incident, setIncident] = useState<IncidentResponse | null>(resumeIncident);
  const [justCreated, setJustCreated] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const [refreshedNotice, setRefreshedNotice] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [showErrors, setShowErrors] = useState(false);
  const [recordLanguage, setRecordLanguage] = useState<Language>(language);
  const [editBase, setEditBase] = useState<string | null>(null);
  const [unchanged, setUnchanged] = useState(false);
  const [busy, setBusy] = useState<Busy>(null);
  const [action, setAction] = useState<ResolveAction | null>(null);
  const [resolveFailure, setResolveFailure] = useState<ResolveFailure | null>(null);
  const [incidentTab, setIncidentTab] = useState<IncidentTab>("overview");
  const [failure, setFailure] = useState<{ message: IncidentErrorMessage; outcomeUnknown: boolean; operation: IncidentOperation } | null>(null);
  const [nowMs] = useState(() => Date.now());
  const containerRef = useRef<HTMLDivElement | null>(null);
  const lock = useRef(false);
  const [reads] = useState(createRunTracker);
  const [writes] = useState(createRunTracker);
  const cooldown = useCooldown();
  const editing = screen === "edit" || screen === "edit_review";

  useEffect(
    () => () => {
      reads.cancel();
      writes.cancel();
    },
    [reads, writes],
  );

  useEffect(() => {
    const answered = state.paymentStatus !== null || state.category !== null || state.sensitive !== null || state.description !== "";
    onDirtyChange(answered && screen !== "overview" && screen !== "gone");
  }, [state, screen, onDirtyChange]);

  useEffect(() => {
    onActivityChange(busy !== null || action !== null);
  }, [busy, action, onActivityChange]);
  /** The incident on screen now. A late answer for another incident is never applied. */
  const incidentIdRef = useRef<string | null>(resumeIncident?.incident_id ?? null);
  useEffect(() => {
    incidentIdRef.current = incident?.incident_id ?? null;
  }, [incident]);

  useEffect(() => {
    containerRef.current?.querySelector<HTMLElement>("[data-screen-heading]")?.focus();
  }, [screen, stepIndex]);

  /** Apply a failed request: message, wait, and the screen it leads to. */
  const applyFailure = useCallback(
    (result: Failure, operation: IncidentOperation): "reload" | "handled" => {
      const plan = planIncidentError(result, operation);
      if (plan.effect === "none") return "handled";
      if (plan.waitSeconds) cooldown.start(plan.waitSeconds);
      if (plan.backendTrouble) onBackendTrouble();
      if (plan.message && plan.effect !== "incident_gone") {
        setFailure({ message: plan.message, outcomeUnknown: plan.outcomeUnknown, operation });
      }
      if (plan.effect === "incident_gone") {
        setFailure(null);
        setIncident(null);
        onIncidentChange(null);
        setScreen("gone");
      }
      if (plan.effect === "source_gone") setLinkState("gone");
      return plan.effect === "reload" ? "reload" : "handled";
    },
    [cooldown, onBackendTrouble, onIncidentChange],
  );

  /** Read the incident back. Used for refresh, resume and after any change whose outcome is unknown. */
  const refresh = useCallback(
    async (id: string, options: { quiet?: boolean } = {}) => {
      const run = reads.begin();
      setBusy("refresh");
      const result = await getIncident(id, run.signal);
      if (!reads.isCurrent(run.id)) return false;
      setBusy(null);
      if (!result.ok) {
        applyFailure(result, "get");
        return false;
      }
      setIncident(result.data);
      onIncidentChange(result.data);
      if (!options.quiet) setRefreshedNotice(true);
      return true;
    },
    [reads, applyFailure, onIncidentChange],
  );

  // Resuming: confirm the incident still exists (a GET is always safe to send).
  const resumeId = resumeIncident?.incident_id ?? null;
  useEffect(() => {
    if (!resumeId) return;
    const controller = new AbortController();
    getIncident(resumeId, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok) {
        setIncident(result.data);
        onIncidentChange(result.data);
      } else {
        applyFailure(result, "get");
      }
    });
    return () => controller.abort();
    // Read once when the journey opens to resume. Later refreshes are the customer's own action.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resumeId]);

  // A linked start: read the context of the earlier check once (amounts are labelled, nothing is assumed).
  const linkAnalysis = initialLink?.analysisId ?? null;
  const linkAssessment = initialLink?.assessmentId ?? null;
  useEffect(() => {
    if (!linkAnalysis) return;
    const controller = new AbortController();
    getProtectionPlan({ analysis_id: linkAnalysis, assessment_id: linkAssessment, language }, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      if (result.ok) {
        setLinkContext(result.data.context);
        setLinkState("ok");
      } else if (result.kind !== "aborted") {
        const effect = planIncidentError(result, "plan").effect;
        setLinkState(effect === "source_gone" ? "gone" : "ok");
        if (effect !== "source_gone") setFailure({ message: planIncidentError(result, "plan").message ?? "unexpected", outcomeUnknown: false, operation: "plan" });
      }
    });
    return () => controller.abort();
    // The context is read once for the link the journey started with. The language of this read does not matter.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [linkAnalysis, linkAssessment]);

  function changeState(next: IntakeState) {
    setState(next);
    setProblems({});
    setMissing(false);
    setUnchanged(false);
  }

  function buildCurrent(lang: Language) {
    return buildFacts(state, { language: lang, link: editing ? (incident ? linkFromIncident(incident) : null) : link, nowMs });
  }

  async function loadPlan(facts: CustomerFacts) {
    const key = planKey(facts);
    const run = reads.begin();
    setBusy("plan");
    setFailure(null);
    const result = await getProtectionPlan(facts, run.signal);
    if (!reads.isCurrent(run.id)) return;
    setBusy(null);
    if (!result.ok) {
      applyFailure(result, "plan");
      return;
    }
    setPlan({ key, plan: result.data });
    setSuggested(result.data.classification.suggested_primary);
  }

  function next() {
    const step = STEP_ORDER[stepIndex];
    if ((step === "status" && !state.paymentStatus) || (step === "sensitive" && !state.sensitive)) {
      setMissing(true);
      return;
    }
    if (step !== "details") {
      setStepIndex(stepIndex + 1);
      return;
    }
    const built = buildCurrent(language);
    if (!built.ok) {
      setProblems(built.problems);
      return;
    }
    if (editing) {
      setConfirmed(false);
      setShowErrors(false);
      setScreen("edit_review");
      return;
    }
    setScreen("plan");
    if (plan?.key !== planKey(built.facts)) void loadPlan(built.facts);
  }

  function back() {
    setMissing(false);
    if (stepIndex > 0) {
      setStepIndex(stepIndex - 1);
      return;
    }
    if (editing) {
      setScreen("overview");
      return;
    }
    if (onBackToPayment) onBackToPayment();
    else onHome();
  }

  function goToStep(step: FactStep) {
    setStepIndex(STEP_ORDER.indexOf(step));
    setScreen(editing ? "edit" : "intake");
  }

  function intendedProvenance(): Provenance | null {
    const prefill = linkContext?.prefilled_intended_amount;
    const parsed = normalizeInrInput(state.intendedAmount);
    if (!state.intendedAmount.trim() || !parsed.ok) return null;
    return prefill && link && prefill.amount === parsed.normalized ? prefill.provenance : "customer_entered";
  }

  async function create() {
    if (lock.current) return;
    setShowErrors(true);
    if (!state.category || !confirmed || !state.paymentStatus || !state.sensitive) return;
    const built = buildCurrent(recordLanguage);
    if (!built.ok) {
      setProblems(built.problems);
      setScreen("intake");
      setStepIndex(3);
      return;
    }
    lock.current = true;
    const run = writes.begin();
    setBusy("create");
    setFailure(null);
    try {
      const result = await createIncident(
        {
          ...built.facts,
          primary_category: state.category,
          payment_status: state.paymentStatus,
          sensitive_info_shared: state.sensitive,
          customer_confirmed: true,
        },
        run.signal,
      );
      if (!writes.isCurrent(run.id)) return;
      if (!result.ok) {
        applyFailure(result, "create");
        return;
      }
      setIncident(result.data);
      onIncidentChange(result.data);
      setJustCreated(true);
      setConfirmed(false);
      setShowErrors(false);
      setScreen("overview");
    } finally {
      if (writes.isCurrent(run.id)) {
        lock.current = false;
        setBusy(null);
      }
    }
  }

  function startEdit() {
    if (!incident) return;
    const base = intakeFromIncident(incident);
    setState(base);
    setNotSure(false);
    setProblems({});
    setRecordLanguage(incident.language);
    const built = buildFacts(base, { language: incident.language, link: linkFromIncident(incident), nowMs });
    setEditBase(built.ok ? factsKey(built.facts) : null);
    setUnchanged(false);
    setSavedNotice(false);
    setRefreshedNotice(false);
    setJustCreated(false);
    setResolveFailure(null);
    setStepIndex(0);
    setFailure(null);
    setScreen("edit");
  }

  async function saveEdit() {
    if (!incident || lock.current) return;
    setShowErrors(true);
    if (!confirmed || !state.category) return;
    const built = buildCurrent(recordLanguage);
    if (!built.ok) {
      setProblems(built.problems);
      setScreen("edit");
      setStepIndex(3);
      return;
    }
    if (editBase && factsKey(built.facts) === editBase) {
      setUnchanged(true);
      return;
    }
    const id = incident.incident_id;
    lock.current = true;
    const run = writes.begin();
    setBusy("update");
    setFailure(null);
    let reload = false;
    try {
      const result = await patchIncident(id, { action: "update_facts", customer_confirmed: true, facts: built.facts }, run.signal);
      if (!writes.isCurrent(run.id)) return;
      if (!result.ok) {
        reload = applyFailure(result, "update") === "reload";
        return;
      }
      setIncident(result.data);
      onIncidentChange(result.data);
      setSavedNotice(true);
      setIncidentTab("overview");
      setConfirmed(false);
      setShowErrors(false);
      setScreen("overview");
    } finally {
      if (writes.isCurrent(run.id)) {
        lock.current = false;
        setBusy(null);
      }
    }
    // The outcome is unknown or the action was refused: read the incident back. The change is not sent again.
    if (reload) {
      setScreen("overview");
      await refresh(id, { quiet: true });
    }
  }

  /**
   * One RESOLVE change (draft, review, external submission, close). One at a time, never repeated. A failure that
   * may have changed the server (unknown outcome, AI error, invalid transition) is followed by a GET, and the
   * buttons are then drawn from the server's answer.
   */
  async function runResolve(
    kind: ResolveAction,
    send: (id: string, signal: AbortSignal) => Promise<ApiResult<IncidentResponse>>,
    planError: (failure: Failure) => ResolveErrorPlan,
  ): Promise<boolean> {
    if (!incident || lock.current) return false;
    const id = incident.incident_id;
    lock.current = true;
    const run = writes.begin();
    setAction(kind);
    setResolveFailure(null);
    setRefreshedNotice(false);
    setSavedNotice(false);
    setJustCreated(false);
    let reload = false;
    let applied = false;
    try {
      const result = await send(id, run.signal);
      if (!writes.isCurrent(run.id) || incidentIdRef.current !== id) return false;
      if (result.ok) {
        if (result.data.incident_id !== id) return false;
        setIncident(result.data);
        onIncidentChange(result.data);
        applied = true;
        return true;
      }
      const plan = planError(result);
      if (plan.effect === "none") return false;
      if (plan.effect === "incident_gone") {
        setIncident(null);
        onIncidentChange(null);
        setScreen("gone");
        return false;
      }
      if (plan.waitSeconds) cooldown.start(plan.waitSeconds);
      if (plan.backendTrouble) onBackendTrouble();
      setResolveFailure({ message: plan.message ?? "unexpected", offerTemplate: plan.offerTemplate, checked: false });
      reload = plan.effect === "reload";
    } finally {
      if (writes.isCurrent(run.id)) {
        lock.current = false;
        setAction(null);
      }
    }
    if (reload && !applied && incidentIdRef.current === id) {
      const fresh = await refresh(id, { quiet: true });
      if (fresh) setResolveFailure((current) => (current ? { ...current, checked: true } : current));
    }
    return applied;
  }
  function requestDraft(mode: "template" | "ai", draftLanguage: Language, consent: boolean): Promise<boolean> {
    const body = draftRequest(mode, draftLanguage, consent);
    if (!body) return Promise.resolve(false); // no consent, no AI request: never a silent template either
    return runResolve(
      mode === "ai" ? "draft_ai" : "draft_template",
      (id, signal) => draftIncident(id, body, signal),
      (failure) => planDraftError(failure, mode),
    );
  }
  const markReviewed = () =>
    runResolve("review", (id, signal) => patchIncident(id, { action: "mark_reviewed" }, signal), planLifecycleError);
  const reportSubmission = (channel: ExternalChannel) =>
    runResolve("report", (id, signal) => patchIncident(id, { action: "report_external_submission", channel }, signal), planLifecycleError);
  const closeIncident = () => runResolve("close", (id, signal) => patchIncident(id, { action: "close" }, signal), planLifecycleError);

  function continueStandalone() {
    setLink(null);
    setLinkContext(null);
    setLinkState(null);
    setFailure(null);
    setPlan(null);
  }

  const waiting = cooldown.remainingSeconds > 0;
  const intakeSteps = editing ? 5 : 6;
  const progressIndex = screen === "plan" ? 4 : screen === "review" ? 5 : screen === "edit_review" ? 4 : stepIndex;
  const progressLabels = editing
    ? [t.steps.status, t.steps.category, t.steps.sensitive, t.steps.details, t.steps.review]
    : [t.steps.status, t.steps.category, t.steps.sensitive, t.steps.details, t.steps.plan, t.steps.review];
  const showProgress = screen === "intake" || screen === "plan" || screen === "review" || editing;
  const builtForPlan = screen === "plan" ? buildCurrent(language) : null;
  const currentPlan = builtForPlan?.ok && plan && plan.key === planKey(builtForPlan.facts) ? plan.plan : null;

  const hi = language === "hi";
  const cap = incident ? capabilities(incident) : null;
  const stage = screen === "intake" || screen === "edit" ? STEP_ORDER[stepIndex]
    : screen === "plan" ? "plan"
    : screen !== "overview" ? "review"
    : cap?.closed ? "closed" : incidentTab !== "complaint" ? incidentTab
    : cap?.reported ? "reported" : cap?.stale ? "stale" : cap?.reviewed ? "reviewed"
    : cap?.hasCurrentDraft ? "draft" : "complaint";
  const guideStage = stage === "details" && (state.paymentStatus==="not_made" || state.paymentStatus==="unknown")
    ? "unpaidDetails" : stage === "complaint" && cap?.aiExhausted ? "templateOnly" : stage;
  const answer = stage==="status" && state.paymentStatus ? t.status.options[state.paymentStatus].label
    : stage==="category" ? (state.category ? t.category.options[state.category].label : notSure ? t.category.notSure : "")
    : stage==="sensitive" && state.sensitive ? t.sensitive.options[state.sensitive].label : "";
  const progress = showProgress ? t.stepOf(progressIndex+1,intakeSteps,progressLabels[progressIndex]) : t.overview.tabs[incidentTab];
  const locked = busy !== null || action !== null;
  const scope = [language,screen,stage,incidentTab,stepIndex,incident?.updated_at].join("/");
  const open = (id:string) => setActive(id ? scope + ":" + id : "");
  const enabled = guided && screen !== "gone";
  return (
    <GuideContext.Provider value={enabled ? {language,locked,active: !locked && active.startsWith(scope+":") ? active.slice(scope.length+1) : "",open} : null}>
    <div onChangeCapture={e=>{if (!(e.target instanceof Element && e.target.closest(".kv-saathi"))) setActive("");}} onClickCapture={e=>{if (active && e.target instanceof Element && !e.target.closest(".kv-turn")) setActive("");}} className="k-journey k-incident-journey" ref={containerRef}>
      {screen !== "gone" && <section className={enabled?"kv-guide kv-guided":"kv-guide"}>
        <strong>{hi?"कवच साथी":"Kavach Saathi"}</strong>
        <button type="button" disabled={locked} aria-pressed={enabled} onClick={()=>{setActive("");setAutoRead(false);setGuided(!guided);}}>
          {enabled ? (hi?"खुद भरें":"Switch to manual") : (hi?"आवाज़ से मदद लें":"Guide me by voice")}
        </button>
        {enabled && <GuidePrompt key={scope} stage={guideStage} answer={answer} progress={progress} auto={autoRead} setAuto={setAutoRead}/>}
        {enabled && screen === "intake" && stepIndex === 0 && (
          <Saathi key={"chat-"+scope} state={state} apply={suggestion=>{
            if (suggestion.category) setNotSure(false);
            changeState({ ...state, ...suggestion });
          }}/>
        )}
        {!enabled && <p>{hi?"खुद भरें या हर कदम पर मदद लें।":"Fill in the form yourself or get help at each step."}</p>}
      </section>}
      {showProgress ? (
        <nav className="k-progress" aria-label={t.progressLabel}>
          <p className="k-progress__summary">{t.stepOf(progressIndex + 1, intakeSteps, progressLabels[progressIndex])}</p>
          <ol className="k-steps">
            {progressLabels.map((label, position) => (
              <li
                key={label}
                className={position < progressIndex ? "is-complete" : position === progressIndex ? "is-current" : ""}
                aria-current={position === progressIndex ? "step" : undefined}
              >
                <span className="k-steps__label">{label}</span>
              </li>
            ))}
          </ol>
        </nav>
      ) : null}

      <div className="k-sr-only" role="status" aria-live="polite">
        {busy === "plan" ? t.plan.loading : busy === "create" ? t.review.creating : busy === "update" ? t.edit.saving : ""}
      </div>

      {failure ? (
        <Alert
          tone={failure.message === "sourceNotFound" ? "warning" : "critical"}
          role="alert"
          action={
            <Button variant="tertiary" onClick={() => setFailure(null)}>
              {copy.errors.dismiss}
            </Button>
          }
        >
          {t.errors[failure.message]}
          {failure.outcomeUnknown && failure.operation === "create" ? ` ${t.errors.unknownOutcomeCreate}` : ""}
          {failure.message === "rateLimited" && waiting ? ` (${cooldown.remainingSeconds})` : ""}
        </Alert>
      ) : null}

      {linkState === "gone" && !editing && screen !== "overview" && screen !== "gone" ? (
        <Alert
          tone="warning"
          action={
            <Button variant="secondary" onClick={continueStandalone}>
              {t.errors.continueStandalone}
            </Button>
          }
        >
          {t.errors.sourceNotFound}
        </Alert>
      ) : null}

      {screen === "intake" || screen === "edit" ? (
        <section className="k-panel k-intake" aria-labelledby="intake-heading">
          <header className="k-panel__head">
            <h1 id="intake-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
              {editing ? t.edit.heading : t.intro.heading}
            </h1>
            <p className="k-muted">{editing ? t.edit.lead : t.intro.lead}</p>
            {!editing && link && linkState !== "gone" ? <p className="k-notice">{t.intro.linked}</p> : null}
            {!editing && stepIndex === 0 ? <p className="k-hint">{t.intro.calm}</p> : null}
          </header>
          {STEP_ORDER[stepIndex] === "status" ? <StatusStep t={t} state={state} onChange={changeState} disabled={busy !== null} missing={missing} /> : null}
          {STEP_ORDER[stepIndex] === "category" ? (
            <CategoryStep t={t} state={state} onChange={changeState} disabled={busy !== null} notSureChosen={notSure} onNotSure={setNotSure} />
          ) : null}
          {STEP_ORDER[stepIndex] === "sensitive" ? <SensitiveStep t={t} state={state} onChange={changeState} disabled={busy !== null} missing={missing} /> : null}
          {STEP_ORDER[stepIndex] === "details" ? (
            <DetailsStep
              t={t}
              appCopy={copy}
              language={language}
              state={state}
              onChange={changeState}
              disabled={busy !== null}
              problems={problems}
              context={!editing && link ? linkContext : null}
              nowMs={nowMs}
            />
          ) : null}
          <div className="k-actions k-actions--row k-actions--intake">
            <Button variant="secondary" onClick={back} disabled={busy !== null}>
              {stepIndex === 0 && !editing && onBackToPayment ? t.backToPayment : t.back}
            </Button>
            <Button variant="primary" size="lg" onClick={next} disabled={busy !== null}>
              {t.next}
            </Button>
          </div>
        </section>
      ) : null}

      {screen === "plan" ? (
        <section className="k-panel k-planscreen" aria-labelledby="plan-heading" aria-busy={busy === "plan" || undefined}>
          <header className="k-panel__head">
            <h1 id="plan-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
              {t.plan.heading}
            </h1>
            <p className="k-hint">{t.plan.noRecord}</p>
          </header>
          {busy === "plan" ? <p className="k-muted">{t.plan.loading}</p> : null}
          {currentPlan ? (
            <>
              {currentPlan.language !== language ? (
                <div className="k-langnote">
                  <p className="k-hint">{t.plan.languageNote}</p>
                  <Button
                    variant="tertiary"
                    disabled={busy !== null}
                    onClick={() => builtForPlan?.ok && loadPlan(builtForPlan.facts)}
                  >
                    {t.plan.showIn[language]}
                  </Button>
                </div>
              ) : null}
              <ProtectionPlanView
                t={t}
                plan={currentPlan}
                language={language}
                idPrefix="plan"
                jump={{
                  onCreate: () => {
                    const target = document.getElementById("plan-create");
                    target?.scrollIntoView({ block: "center" });
                    target?.focus({ preventScroll: true });
                  },
                }}
              />
              <div className="k-actions">
                <Button
                  id="plan-create"
                  variant="primary"
                  size="lg"
                  block
                  onClick={() => {
                    setRecordLanguage(language);
                    setConfirmed(false);
                    setShowErrors(false);
                    setScreen("review");
                  }}
                >
                  {t.plan.createRecord}
                </Button>
                <p className="k-hint k-hint--center">{t.plan.createRecordNote}</p>
                <Button variant="secondary" block onClick={() => goToStep("status")}>
                  {t.plan.editAnswers}
                </Button>
                <Button variant="tertiary" block onClick={onHome}>
                  {t.plan.done}
                </Button>
                <Button
                  variant="tertiary"
                  block
                  onClick={() => {
                    const heading = document.getElementById("plan-heading");
                    heading?.scrollIntoView({ block: "start" });
                    heading?.focus({ preventScroll: true });
                  }}
                >
                  {t.plan.toTop}
                </Button>
              </div>
            </>
          ) : busy !== "plan" ? (
            <div className="k-actions">
              <Button
                variant="primary"
                onClick={() => builtForPlan?.ok && loadPlan(builtForPlan.facts)}
                disabled={waiting}
              >
                {t.errors.tryAgain}
              </Button>
              <Button variant="secondary" onClick={() => goToStep("details")}>
                {t.back}
              </Button>
            </div>
          ) : null}
        </section>
      ) : null}

      {screen === "review" || screen === "edit_review" ? (
        <>
          {unchanged ? <Alert tone="info">{t.edit.unchanged}</Alert> : null}
          <IncidentReview
            t={t}
            language={language}
            mode={screen === "review" ? "create" : "edit"}
            state={state}
            suggestedCategory={suggested}
            onCategory={(category) => changeState({ ...state, category })}
            intendedProvenance={editing ? (incident?.intended_amount_provenance ?? intendedProvenance()) : intendedProvenance()}
            linked={editing ? Boolean(incident && linkFromIncident(incident)) : Boolean(link)}
            recordLanguage={recordLanguage}
            onRecordLanguage={(value) => {
              setRecordLanguage(value);
              setUnchanged(false);
            }}
            confirmed={confirmed}
            onConfirmed={setConfirmed}
            showErrors={showErrors}
            busy={busy === "create" || busy === "update" || waiting}
            onEdit={goToStep}
            onSubmit={screen === "review" ? create : saveEdit}
            onCancel={() => (screen === "review" ? setScreen("plan") : setScreen("overview"))}
          />
        </>
      ) : null}

      {screen === "overview" && incident ? (
        <IncidentOverview
          t={t}
          language={language}
          incident={incident}
          tab={incidentTab}
          onTab={setIncidentTab}
          justCreated={justCreated}
          savedNotice={savedNotice}
          refreshedNotice={refreshedNotice}
          busy={busy === "refresh" ? "refresh" : null}
          action={action}
          backendMode={backendMode}
          resolveFailure={resolveFailure}
          waitSeconds={cooldown.remainingSeconds}
          onDismissFailure={() => setResolveFailure(null)}
          onDraft={requestDraft}
          onReview={markReviewed}
          onReport={reportSubmission}
          onClose={closeIncident}
          onEdit={startEdit}
          onRefresh={() => {
            setRefreshedNotice(false);
            setSavedNotice(false);
            setResolveFailure(null);
            void refresh(incident.incident_id);
          }}
          onHome={onHome}
        />
      ) : null}

      {screen === "overview" && !incident ? <p className="k-muted">{t.overview.actions.refreshing}</p> : null}

      {screen === "gone" ? (
        <section className="k-panel" aria-labelledby="gone-heading">
          <h1 id="gone-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
            {t.overview.heading}
          </h1>
          <p>{t.errors.incidentNotFound}</p>
          <div className="k-actions">
            <Button variant="primary" size="lg" block onClick={onStartStandalone}>
              {t.errors.startAgain}
            </Button>
            <Button variant="secondary" block onClick={onHome}>
              {t.overview.actions.home}
            </Button>
          </div>
        </section>
      ) : null}
    </div>
    </GuideContext.Provider>
  );
}
