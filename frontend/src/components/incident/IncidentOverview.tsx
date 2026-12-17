"use client";
import { useState } from "react";
import { CheckIcon, ChevronDownIcon, HelpCircleIcon } from "@/components/Icons";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import type { IncidentCopy } from "@/lib/incidentCopy";
import { intakeFromIncident, isClosed, linkFromIncident } from "@/lib/incidentFacts";
import type { IncidentResponse } from "@/lib/incidentTypes";
import type { Language } from "@/lib/types";
import { FactRows } from "./FactRows";
import { ProtectionPlanView } from "./ProtectionPlanView";

interface IncidentOverviewProps {
  t: IncidentCopy;
  language: Language;
  incident: IncidentResponse;
  justCreated: boolean;
  savedNotice: boolean;
  refreshedNotice: boolean;
  busy: "refresh" | null;
  onEdit: () => void;
  onRefresh: () => void;
  onHome: () => void;
}

export function formatDateTime(value: string, language: Language): string {
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) return value;
  return new Intl.DateTimeFormat(language === "hi" ? "hi-IN" : "en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  }).format(parsed);
}

type StageState = "done" | "pending" | "attention";

/**
 * "Your incident". Everything shown is the server's record: the demo reference, status, times, facts, plan and
 * timeline. Stages are derived only from fields the server returns (status, draft_state, external_submission).
 * Nothing is shown as filed, sent or resolved. The complaint draft stage is a placeholder for the next update.
 */
export function IncidentOverview({
  t,
  language,
  incident,
  justCreated,
  savedNotice,
  refreshedNotice,
  busy,
  onEdit,
  onRefresh,
  onHome,
}: IncidentOverviewProps) {
  const o = t.overview;
  const [stepsOpen, setStepsOpen] = useState(true);
  const closed = isClosed(incident);
  const linked = linkFromIncident(incident) !== null;
  const draftStage: { state: StageState; text: string } =
    incident.draft_state === "current"
      ? { state: "done", text: o.progress.draftCurrent }
      : incident.draft_state === "stale"
        ? { state: "attention", text: incident.stale_draft_notice ?? o.progress.draftStale }
        : { state: "pending", text: o.progress.draftLater };
  const stages: { key: string; label: string; state: StageState; text: string | null }[] = [
    { key: "recorded", label: o.progress.recorded, state: "done", text: formatDateTime(incident.created_at, language) },
    { key: "guidance", label: o.progress.guidance, state: "done", text: null },
    { key: "draft", label: o.progress.draft, ...draftStage },
    incident.external_submission
      ? { key: "external", label: o.progress.external, state: "done", text: incident.external_submission.note }
      : { key: "external", label: o.progress.external, state: "pending", text: o.progress.externalNot },
  ];
  if (closed) stages.push({ key: "closed", label: o.progress.closed, state: "done", text: null });
  return (
    <section className="k-panel k-incident" aria-labelledby="incident-heading">
      <header className="k-panel__head">
        {justCreated ? <p className="k-chip k-chip--info">{o.created}</p> : null}
        <h1 id="incident-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
          {o.heading}
        </h1>
      </header>
      <div role="status" aria-live="polite" className="k-incident__notices">
        {savedNotice ? <Alert tone="info">{t.edit.saved}</Alert> : null}
        {refreshedNotice ? <p className="k-hint">{o.actions.refreshed}</p> : null}
      </div>
      {incident.warnings.includes("sensitive_value_removed") ? <Alert tone="info">{o.redacted}</Alert> : null}
      {incident.warnings.includes("description_truncated") ? <Alert tone="info">{o.truncated}</Alert> : null}
      {closed ? <Alert tone="info">{o.closedNote}</Alert> : null}
      <section className="k-card k-identity" aria-labelledby="incident-identity">
        <h2 id="incident-identity" className="k-sr-only">
          {o.noticeTitle}
        </h2>
        <dl className="k-identity__grid">
          <div className="k-identity__ref">
            <dt>{o.demoReference}</dt>
            <dd>
              <span className="k-identity__code">{incident.demo_reference}</span>
              <small>{o.referenceNote}</small>
            </dd>
          </div>
          <div>
            <dt>{o.statusLabel}</dt>
            <dd>
              <span className="k-chip k-chip--neutral">{o.status[incident.status]}</span>
            </dd>
          </div>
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
          <div>
            <dt>{o.expiresAt}</dt>
            <dd>{formatDateTime(incident.expires_at, language)}</dd>
          </div>
        </dl>
        {/* The server's meta.notice is English only. The same statement is shown in the interface language. */}
        <p className="k-hint">{o.demoNotice}</p>
        <p className="k-hint">{o.persistence[incident.meta.persistence]}</p>
        {linked && incident.source.source_state === "available" ? <p className="k-hint">{o.linkedNote}</p> : null}
        {incident.source.source_state === "removed_early" ? <p className="k-hint">{o.sourceRemoved}</p> : null}
      </section>
      <div className="k-incident__grid">
        <section className="k-card" aria-labelledby="incident-reported">
          <h2 id="incident-reported" className="k-h3">
            {o.reportedTitle}
          </h2>
          <FactRows
            t={t}
            state={intakeFromIncident(incident)}
            language={language}
            intendedProvenance={incident.intended_amount_provenance}
            linked={linked}
          />
        </section>
        <section className="k-card" aria-labelledby="incident-progress">
          <h2 id="incident-progress" className="k-h3">
            {o.progressTitle}
          </h2>
          <ol className="k-stages">
            {stages.map((stage) => (
              <li key={stage.key} className={`k-stage k-stage--${stage.state}`}>
                <span className="k-stage__icon" aria-hidden="true">
                  {stage.state === "done" ? <CheckIcon /> : <HelpCircleIcon />}
                </span>
                <span className="k-stage__text">
                  <strong>{stage.label}</strong>
                  {stage.text ? <small>{stage.text}</small> : null}
                </span>
              </li>
            ))}
          </ol>
          <h3 className="k-h4">{o.timelineTitle}</h3>
          <ol className="k-timeline">
            {incident.timeline.map((event, index) => (
              <li key={`${event.code}-${index}`}>
                <strong>{o.timeline[event.code] ?? event.code}</strong>
                <small>
                  {formatDateTime(event.at, language)} · {o.actor[event.actor]}
                </small>
              </li>
            ))}
          </ol>
        </section>
      </div>
      <div className="k-actions k-actions--incident">
        {!closed ? (
          <Button variant="primary" size="lg" block onClick={onEdit} disabled={busy !== null}>
            {o.actions.edit}
          </Button>
        ) : null}
        <Button variant="secondary" block onClick={onRefresh} loading={busy === "refresh"}>
          {busy === "refresh" ? o.actions.refreshing : o.actions.refresh}
        </Button>
        <Button variant="tertiary" block onClick={onHome}>
          {o.actions.home}
        </Button>
      </div>
      <section className="k-incident__plan" aria-labelledby="incident-plan-toggle">
        <h2 className="k-h2">
          <button
            id="incident-plan-toggle"
            type="button"
            className="k-disclosure__summary k-disclosure__button"
            aria-expanded={stepsOpen}
            aria-controls="incident-plan"
            onClick={() => setStepsOpen((open) => !open)}
          >
            <span>{stepsOpen ? o.actions.hideSteps : o.actions.steps}</span>
            <ChevronDownIcon aria-hidden="true" focusable="false" className={stepsOpen ? "is-open" : undefined} />
          </button>
        </h2>
        {stepsOpen ? (
          <div id="incident-plan">
            {incident.plan.language !== language ? <p className="k-hint">{t.overview.planLanguage(t.language[incident.plan.language])}</p> : null}
            <ProtectionPlanView t={t} plan={incident.plan} language={language} level={3} idPrefix="incident-plan" />
          </div>
        ) : null}
      </section>
    </section>
  );
}
