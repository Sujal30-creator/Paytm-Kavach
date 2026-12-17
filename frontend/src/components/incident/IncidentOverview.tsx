"use client";
import { useState } from "react";
import { AlertTriangleIcon, CheckIcon, HelpCircleIcon } from "@/components/Icons";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import type { IncidentCopy } from "@/lib/incidentCopy";
import { intakeFromIncident, isClosed, linkFromIncident } from "@/lib/incidentFacts";
import type { ExternalChannel, IncidentResponse } from "@/lib/incidentTypes";
import { formatMoneyDisplay } from "@/lib/money";
import { capabilities, incidentStages, nextAction, type ResolveAction, type ResolveFailure, type StageKey } from "@/lib/resolve";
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

function focusComplaint() {
  const target = document.getElementById("complaint-heading");
  if (!target) return;
  target.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  target.focus({ preventScroll: true });
}

/**
 * "Your incident". Everything shown is the server's record. Order of importance: reference and status, the next
 * step, the difference the customer reported, complaint preparation, protection steps, then details, progress and
 * supporting information. Nothing is shown as filed, sent, verified or resolved.
 */
export function IncidentOverview({
  t,
  language,
  incident,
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
  const closedAt = stages.find((stage) => stage.key === "closed")?.at ?? null;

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
        {otherLanguage ? (
          <div className="k-recordlang">
            <p className="k-chip k-chip--info k-chip--wrap">{o.recordLanguage(t.language[incident.language])}</p>
            <p className="k-hint">{o.recordLanguageNote}</p>
          </div>
        ) : null}
      </section>

      <section className={`k-card k-nextstep k-nextstep--${next}`} aria-labelledby="incident-next">
        <p className="k-nextstep__eyebrow">{o.nextTitle}</p>
        <h2 id="incident-next" className="k-h3">
          {o.next[next].title}
        </h2>
        <p>{closed && closedAt ? `${r.close.done(formatDateTime(closedAt, language))} ${o.next[next].body}` : o.next[next].body}</p>
        <Button variant={closed ? "secondary" : "primary"} onClick={focusComplaint}>
          {o.next[next].action}
        </Button>
      </section>

      {diff && diff.direction !== "equal" ? (
        <section className="k-card k-reported-diff k-reported-diff--incident" aria-labelledby="incident-diff">
          <h2 id="incident-diff" className="k-h3">
            {o.diffTitle(formatMoneyDisplay(diff.difference, diff.currency))}
          </h2>
          {reported && intended ? (
            <p className="k-reported-diff__sentence">
              {o.diffSentence(formatMoneyDisplay(reported, incident.facts.currency ?? "INR"), formatMoneyDisplay(intended, incident.facts.currency ?? "INR"))}
            </p>
          ) : null}
          <p className="k-hint">{t.plan.discrepancyBasis}</p>
        </section>
      ) : diff && diff.direction === "equal" ? (
        <p className="k-hint">{o.diffEqual}</p>
      ) : null}

      <div className="k-incident__layout">
        <div className="k-incident__main">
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

          <section className="k-incident__plan" aria-labelledby="incident-plan-heading">
            <h2 id="incident-plan-heading" className="k-h2">
              {o.guidanceTitle}
            </h2>
            {incident.plan.language !== language ? <p className="k-hint">{o.planLanguage(t.language[incident.plan.language])}</p> : null}
            <ProtectionPlanView t={t} plan={incident.plan} language={language} level={3} idPrefix="incident-plan" hideDiscrepancy compact />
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
