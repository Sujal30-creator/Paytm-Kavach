"use client";
import { useRef, useState, type KeyboardEvent } from "react";
import { AlertTriangleIcon, CheckIcon, HelpCircleIcon } from "@/components/Icons";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import type { IncidentCopy } from "@/lib/incidentCopy";
import { intakeFromIncident, isClosed, linkFromIncident } from "@/lib/incidentFacts";
import type { ExternalChannel, IncidentResponse } from "@/lib/incidentTypes";
import { formatMoneyDisplay } from "@/lib/money";
import {
  capabilities,
  INCIDENT_TABS,
  incidentStages,
  nextAction,
  tabAfterKey,
  type IncidentTab,
  type ResolveAction,
  type ResolveFailure,
  type StageKey,
} from "@/lib/resolve";
import type { Language } from "@/lib/types";
import { ComplaintPanel } from "./ComplaintPanel";
import { Expandable } from "./Expandable";
import { FactRows } from "./FactRows";
import { formatDateTime } from "./format";
import { ProtectionPlanView } from "./ProtectionPlanView";

interface IncidentOverviewProps {
  t: IncidentCopy;
  language: Language;
  incident: IncidentResponse;
  /** The visible section. Kept by the journey, so it survives editing and refreshing. */
  tab: IncidentTab;
  onTab: (tab: IncidentTab) => void;
  justCreated: boolean;
  savedNotice: boolean;
  refreshedNotice: boolean;
  busy: "refresh" | null;
  action: ResolveAction | null;
  backendMode: "mock" | "live" | null;
  resolveFailure: ResolveFailure | null;
  waitSeconds: number;
  onDismissFailure: () => void;
  onDraft: (mode: "template" | "ai", language: Language, consent: boolean) => Promise<boolean>;
  onReview: () => Promise<boolean>;
  onReport: (channel: ExternalChannel) => Promise<boolean>;
  onClose: () => Promise<boolean>;
  onEdit: () => void;
  onRefresh: () => void;
  onHome: () => void;
}

const STAGE_LABEL: Record<StageKey, keyof IncidentCopy["overview"]["progress"]> = {
  recorded: "recorded",
  guidance: "guidance",
  draft: "draft",
  reviewed: "reviewed",
  external: "external",
  closed: "closed",
};

/** Move to a heading once the section it is in has been shown. */
function focusHeading(id: string) {
  window.requestAnimationFrame(() => {
    const target = document.getElementById(id);
    if (!target) return;
    target.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    target.focus({ preventScroll: true });
  });
}

/**
 * "Your incident". A compact header (reference, status, expiry) and three sections: Overview, Protection and
 * Complaint, as an accessible tab list. All three stay mounted (hidden when not shown), so switching keeps every
 * answer, consent box and expanded section as it was, and never sends or reloads anything. Everything shown is
 * the server's record. Nothing is shown as filed, sent, verified or resolved.
 */
export function IncidentOverview({
  t,
  language,
  incident,
  tab,
  onTab,
  justCreated,
  savedNotice,
  refreshedNotice,
  busy,
  action,
  backendMode,
  resolveFailure,
  waitSeconds,
  onDismissFailure,
  onDraft,
  onReview,
  onReport,
  onClose,
  onEdit,
  onRefresh,
  onHome,
}: IncidentOverviewProps) {
  const o = t.overview;
  const r = t.resolve;
  const [confirmClose, setConfirmClose] = useState(false);
  const tabRefs = useRef<Record<IncidentTab, HTMLButtonElement | null>>({ overview: null, protection: null, complaint: null });
  const closed = isClosed(incident);
  const linked = linkFromIncident(incident) !== null;
  const can = capabilities(incident);
  const next = nextAction(incident);
  const stages = incidentStages(incident);
  const working = busy !== null || action !== null;
  const otherLanguage = incident.language !== language;
  const diff = incident.plan.discrepancy;
  const reported = incident.facts.reported_amount;
  const intended = incident.facts.intended_amount;
  const currency = incident.facts.currency ?? "INR";
  const closedAt = stages.find((stage) => stage.key === "closed")?.at ?? null;
  const immediate = incident.plan.actions.filter((item) => item.priority === "immediate");

  function show(target: IncidentTab, headingId?: string) {
    onTab(target);
    if (headingId) focusHeading(headingId);
  }
  function onTabKey(event: KeyboardEvent<HTMLButtonElement>) {
    const target = tabAfterKey(tab, event.key);
    if (!target) return;
    event.preventDefault();
    onTab(target);
    tabRefs.current[target]?.focus();
  }

  function stageText(key: StageKey, state: string, at: string | null, source: string | null): string | null {
    const when = at ? formatDateTime(at, language) : null;
    switch (key) {
      case "recorded":
        return when;
      case "draft":
        if (state === "done") return [source ? o.progress.source[source as keyof typeof o.progress.source] : null, when].filter(Boolean).join(" · ");
        return state === "attention" ? o.progress.draftStale : o.progress.draftPending;
      case "reviewed":
        return state === "done" ? when : o.progress.reviewedPending;
      case "external":
        return state === "done" ? [o.progress.externalNote, when].filter(Boolean).join(" · ") : o.progress.externalNot;
      case "closed":
        return state === "done" ? when : o.progress.closedPending;
      default:
        return null;
    }
  }

  const backToOverview = (
    <div className="k-actions k-actions--section">
      <Button variant="tertiary" onClick={() => show("overview", "incident-heading")}>
        {o.backToOverview}
      </Button>
    </div>
  );

  return (
    <section className="k-panel k-incident" aria-labelledby="incident-heading">
      <header className="k-incident__head">
        <div className="k-incident__title">
          {justCreated ? <p className="k-chip k-chip--info">{o.created}</p> : null}
          <h1 id="incident-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
            {o.heading}
          </h1>
        </div>
        <dl className="k-incident__facts">
          <div className="k-incident__ref">
            <dt>{o.demoReference}</dt>
            <dd>
              <span className="k-identity__code">{incident.demo_reference}</span>
            </dd>
          </div>
          <div>
            <dt>{o.statusLabel}</dt>
            <dd>
              <span className="k-chip k-chip--neutral k-chip--wrap" data-status={incident.status}>
                {o.status[incident.status]}
              </span>
            </dd>
          </div>
          <div>
            <dt>{o.expiresAt}</dt>
            <dd>{formatDateTime(incident.expires_at, language)}</dd>
          </div>
        </dl>
        <p className="k-hint">{o.referenceNote}</p>
        {otherLanguage ? (
          <div className="k-recordlang">
            <p className="k-chip k-chip--info k-chip--wrap">{o.recordLanguage(t.language[incident.language])}</p>
            <p className="k-hint">{o.recordLanguageNote}</p>
          </div>
        ) : null}
      </header>

      <div role="status" aria-live="polite" className="k-incident__notices">
        {savedNotice ? <Alert tone="info">{t.edit.saved}</Alert> : null}
        {refreshedNotice ? <p className="k-hint">{o.actions.refreshed}</p> : null}
      </div>
      {resolveFailure && tab !== "complaint" ? (
        <Alert tone="critical" role="alert">
          {r.errors[resolveFailure.message]}
          {resolveFailure.checked ? ` ${r.errors.checked}` : ""}
        </Alert>
      ) : null}
      {incident.warnings.includes("sensitive_value_removed") ? <Alert tone="info">{o.redacted}</Alert> : null}
      {incident.warnings.includes("description_truncated") ? <Alert tone="info">{o.truncated}</Alert> : null}

      <div className="k-tabs" role="tablist" aria-label={o.tabs.label}>
        {INCIDENT_TABS.map((key) => (
          <button
            key={key}
            ref={(element) => {
              tabRefs.current[key] = element;
            }}
            type="button"
            role="tab"
            id={`incident-tab-${key}`}
            className="k-tabs__tab"
            aria-selected={tab === key}
            aria-controls={`incident-panel-${key}`}
            tabIndex={tab === key ? 0 : -1}
            onClick={() => onTab(key)}
            onKeyDown={onTabKey}
          >
            {o.tabs[key]}
          </button>
        ))}
      </div>

      {/* ---------------------------------------------------------------- Overview */}
      <div
        id="incident-panel-overview"
        role="tabpanel"
        aria-labelledby="incident-tab-overview"
        tabIndex={0}
        hidden={tab !== "overview"}
        className="k-tabpanel"
      >
        <div className="k-incident__layout">
          <div className="k-incident__main">
            <section className={`k-card k-nextstep k-nextstep--${next}`} aria-labelledby="incident-next">
              <p className="k-nextstep__eyebrow">{o.nextTitle}</p>
              <h2 id="incident-next" className="k-h3">
                {o.next[next].title}
              </h2>
              <p>{closed && closedAt ? `${r.close.done(formatDateTime(closedAt, language))} ${o.next[next].body}` : o.next[next].body}</p>
              <Button variant={closed ? "secondary" : "primary"} onClick={() => show("complaint", "complaint-heading")}>
                {o.next[next].action}
              </Button>
            </section>

            {diff && diff.direction !== "equal" ? (
              <section className="k-card k-reported-diff k-reported-diff--incident" aria-labelledby="incident-diff">
                <h2 id="incident-diff" className="k-h3">
                  {o.diffTitle(formatMoneyDisplay(diff.difference, diff.currency))}
                </h2>
                {reported && intended ? (
                  <p className="k-reported-diff__sentence">{o.diffSentence(formatMoneyDisplay(reported, currency), formatMoneyDisplay(intended, currency))}</p>
                ) : null}
                <p className="k-hint">{t.plan.discrepancyBasis}</p>
              </section>
            ) : diff && diff.direction === "equal" ? (
              <p className="k-hint">{o.diffEqual}</p>
            ) : null}

            {immediate.length > 0 ? (
              <section className="k-card k-urgent" aria-labelledby="incident-urgent">
                <h2 id="incident-urgent" className="k-h3 k-actionsgroup__title">
                  <AlertTriangleIcon aria-hidden="true" />
                  {t.plan.immediate}
                </h2>
                <ul className="k-list k-urgent__list" lang={incident.plan.language}>
                  {immediate.map((item) => (
                    <li key={item.code}>{item.text}</li>
                  ))}
                </ul>
                <Button variant="secondary" onClick={() => show("protection", "incident-protection-heading")}>
                  {o.reviewSteps}
                </Button>
              </section>
            ) : null}

            <section className="k-card" aria-labelledby="incident-reported">
              <h2 id="incident-reported" className="k-h3">
                {o.reportedTitle}
              </h2>
              <Expandable id="incident-facts" showLabel={o.detailsToggle.show} hideLabel={o.detailsToggle.hide}>
                <FactRows
                  t={t}
                  state={intakeFromIncident(incident)}
                  language={language}
                  intendedProvenance={incident.intended_amount_provenance}
                  linked={linked}
                />
              </Expandable>
              {!closed ? (
                <Button variant="secondary" block onClick={onEdit} disabled={working}>
                  {o.actions.edit}
                </Button>
              ) : null}
            </section>
          </div>

          <aside className="k-incident__side" aria-label={o.manageTitle}>
            <section className="k-card" aria-labelledby="incident-progress">
              <h2 id="incident-progress" className="k-h3">
                {o.progressTitle}
              </h2>
              <ol className="k-stages">
                {stages.map((stage) => {
                  const text = stageText(stage.key, stage.state, stage.at, stage.source);
                  return (
                    <li key={stage.key} className={`k-stage k-stage--${stage.state}`} data-stage={stage.key} data-state={stage.state}>
                      <span className="k-stage__icon" aria-hidden="true">
                        {stage.state === "done" ? <CheckIcon /> : stage.state === "attention" ? <AlertTriangleIcon /> : <HelpCircleIcon />}
                      </span>
                      <span className="k-stage__text">
                        <strong>{o.progress[STAGE_LABEL[stage.key]] as string}</strong>
                        {text ? <small>{text}</small> : null}
                      </span>
                    </li>
                  );
                })}
              </ol>
              <Expandable id="incident-timeline" showLabel={o.timelineToggle.show} hideLabel={o.timelineToggle.hide}>
                <h3 className="k-h4">{o.timelineTitle}</h3>
                <ol className="k-timeline">
                  {incident.timeline.map((event, index) => (
                    <li key={`${event.code}-${index}`}>
                      <strong>
                        {o.timeline[event.code] ?? event.code}
                        {event.mode ? ` · ${o.timelineMode[event.mode]}` : ""}
                        {event.channel ? ` · ${r.external.channels[event.channel as ExternalChannel] ?? event.channel}` : ""}
                      </strong>
                      <small>
                        {formatDateTime(event.at, language)} · {o.actor[event.actor]}
                      </small>
                    </li>
                  ))}
                </ol>
              </Expandable>
            </section>

            <section className="k-card k-manage" aria-labelledby="incident-manage">
              <h2 id="incident-manage" className="k-h3">
                {o.manageTitle}
              </h2>
              {closed ? <p className="k-notice">{o.closedNote}</p> : null}
              <dl className="k-identity__grid k-identity__grid--compact">
                <div>
                  <dt>{o.createdAt}</dt>
                  <dd>{formatDateTime(incident.created_at, language)}</dd>
                </div>
                <div>
                  <dt>{o.updatedAt}</dt>
                  <dd>
                    {formatDateTime(incident.updated_at, language)} · {o.revision(incident.revision)}
                  </dd>
                </div>
              </dl>
              {/* The server's meta.notice is English only. The same statement is shown in the interface language. */}
              <p className="k-hint">{o.demoNotice}</p>
              <p className="k-hint">{o.persistence[incident.meta.persistence]}</p>
              {linked && incident.source.source_state === "available" ? <p className="k-hint">{o.linkedNote}</p> : null}
              {incident.source.source_state === "removed_early" ? <p className="k-hint">{o.sourceRemoved}</p> : null}
              <div className="k-actions">
                <Button variant="secondary" block onClick={onRefresh} loading={busy === "refresh"} disabled={action !== null}>
                  {busy === "refresh" ? o.actions.refreshing : o.actions.refresh}
                </Button>
                <Button variant="tertiary" block onClick={onHome}>
                  {o.actions.home}
                </Button>
                {can.canClose ? (
                  <Button variant="danger" block loading={action === "close"} disabled={working} onClick={() => setConfirmClose(true)}>
                    {action === "close" ? r.close.saving : r.close.action}
                  </Button>
                ) : null}
              </div>
            </section>
          </aside>
        </div>
      </div>

      {/* ---------------------------------------------------------------- Protection */}
      <div
        id="incident-panel-protection"
        role="tabpanel"
        aria-labelledby="incident-tab-protection"
        tabIndex={0}
        hidden={tab !== "protection"}
        className="k-tabpanel"
      >
        <section className="k-incident__plan" aria-labelledby="incident-protection-heading">
          <h2 id="incident-protection-heading" tabIndex={-1} className="k-h2">
            {o.guidanceTitle}
          </h2>
          {incident.plan.language !== language ? <p className="k-hint">{o.planLanguage(t.language[incident.plan.language])}</p> : null}
          <ProtectionPlanView t={t} plan={incident.plan} language={language} level={3} idPrefix="incident-plan" hideDiscrepancy />
        </section>
        {backToOverview}
      </div>

      {/* ---------------------------------------------------------------- Complaint */}
      <div
        id="incident-panel-complaint"
        role="tabpanel"
        aria-labelledby="incident-tab-complaint"
        tabIndex={0}
        hidden={tab !== "complaint"}
        className="k-tabpanel"
      >
        <ComplaintPanel
          key={incident.incident_id}
          t={t}
          language={language}
          incident={incident}
          action={action}
          refreshing={busy === "refresh"}
          backendMode={backendMode}
          failure={resolveFailure}
          waitSeconds={waitSeconds}
          onDismissFailure={onDismissFailure}
          onDraft={onDraft}
          onReview={onReview}
          onReport={onReport}
        />
        {backToOverview}
      </div>

      <ConfirmDialog
        open={confirmClose}
        title={r.close.title}
        body={r.close.body}
        confirmLabel={r.close.confirm}
        cancelLabel={r.close.cancel}
        tone="danger"
        onConfirm={() => {
          setConfirmClose(false);
          void onClose();
        }}
        onCancel={() => setConfirmClose(false)}
      />
    </section>
  );
}
