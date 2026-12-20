"use client";
import { useContext, useId, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { Spinner } from "@/components/ui/Spinner";
import type { IncidentCopy } from "@/lib/incidentCopy";
import type { ExternalChannel, IncidentResponse } from "@/lib/incidentTypes";
import { aiDisclosure, capabilities, EXTERNAL_CHANNELS, lastEvent, type ResolveAction, type ResolveFailure } from "@/lib/resolve";
import type { Language } from "@/lib/types";
import { RadioGroup } from "./ChoiceGroup";
import { GuideContext, PracticeSend } from "./HelpGuide";
import { DraftPreview } from "./DraftPreview";
import { formatDateTime } from "./format";

interface ComplaintPanelProps {
  t: IncidentCopy;
  language: Language;
  incident: IncidentResponse;
  action: ResolveAction | null;
  refreshing: boolean;
  backendMode: "mock" | "live" | null;
  failure: ResolveFailure | null;
  waitSeconds: number;
  onDismissFailure: () => void;
  onDraft: (mode: "template" | "ai", language: Language, consent: boolean) => Promise<boolean>;
  onReview: () => Promise<boolean>;
  onReport: (channel: ExternalChannel) => Promise<boolean>;
}

/**
 * RESOLVE on the incident page: complaint draft (standard template or AI with consent), preview and copy, the
 * customer's own review, and what the customer reports doing outside Kavach. Every button is drawn from the
 * server's record (status, draft_state, ai_drafts). No draft is requested on load or after creation, nothing is
 * retried, and an AI failure never turns into a template by itself.
 */
export function ComplaintPanel({
  t,
  language,
  incident,
  action,
  refreshing,
  backendMode,
  failure,
  waitSeconds,
  onDismissFailure,
  onDraft,
  onReview,
  onReport,
}: ComplaintPanelProps) {
  const guide = useContext(GuideContext);
  const r = t.resolve;
  const ids = useId();
  const can = capabilities(incident);
  const [draftLanguage, setDraftLanguage] = useState<Language>(incident.language);
  const [aiOpen, setAiOpen] = useState(false);
  const [consent, setConsent] = useState(false);
  const [consentMissing, setConsentMissing] = useState(false);
  const [replace, setReplace] = useState<"template" | "ai" | null>(null);
  const [channel, setChannel] = useState<ExternalChannel | null>(null);
  const [channelMissing, setChannelMissing] = useState(false);
  /** With a current draft the generation choices are one press away ("Prepare another draft"). */
  const [optionsOpen, setOptionsOpen] = useState(false);
  const showOptions = !can.hasCurrentDraft || optionsOpen;
  const busy = action !== null || refreshing;
  const waiting = waitSeconds > 0;
  const drafting = action === "draft_template" || action === "draft_ai";
  const disclosure = aiDisclosure(backendMode);

  async function send(mode: "template" | "ai") {
    // Consent is for this one request: it is cleared whatever the outcome, and asked again next time.
    const agreed = mode === "ai" && consent;
    if (mode === "ai") setConsent(false);
    const done = await onDraft(mode, draftLanguage, agreed);
    if (done) {
      setAiOpen(false);
      setOptionsOpen(false);
      // Show the new draft: its heading takes focus, so a screen reader announces it.
      window.requestAnimationFrame(() => {
        const heading = document.querySelector<HTMLElement>(".k-resolve .k-draftdoc h3");
        heading?.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
        heading?.focus({ preventScroll: true });
      });
    }
  }
  function request(mode: "template" | "ai") {
    if (busy) return;
    if (mode === "ai" && !consent) {
      setConsentMissing(true);
      return;
    }
    setConsentMissing(false);
    if (can.replacesCurrent) {
      setReplace(mode);
      return;
    }
    void send(mode);
  }

  const reviewedAt = can.reviewed ? lastEvent(incident, "draft_reviewed")?.at : null;
  const external = incident.external_submission;

  return (
    <section className="k-card k-resolve" aria-labelledby="complaint-heading" aria-busy={drafting || undefined}>
      <h2 id="complaint-heading" tabIndex={-1} className="k-h2">
        {r.heading}
      </h2>
      {guide && !can.closed && !can.reported && (
        <nav className="kv-route" aria-label={language==="hi"?"मसौदे के चरण":"Complaint steps"}>
          {(language==="hi"?["मसौदा बनाएँ","समीक्षा करें","भेजने का अभ्यास"]:["Prepare","Review","Practise sending"]).map((label,i)=>{
            const current=!can.hasCurrentDraft?0:can.reviewed?2:1;
            const target=[ids+"-options-body",ids+"-review",ids+"-practice"][i];
            return i===current ?
              <button type="button" disabled={busy} aria-current="step" key={label} onClick={()=>{
                const el=document.getElementById(target);
                el?.focus({preventScroll:true});el?.scrollIntoView({block:"center"});
              }}>{i+1}. {label} ↓</button> :
              <span key={label}>{i<current?"✓":(i+1)+"."} {label}</span>;
          })}
        </nav>
      )}
      <p>{r.lead}</p>
      <p className="k-hint k-resolve__about">{r.about}</p>

      {failure ? (
        <Alert
          tone={failure.message === "draftLimit" ? "warning" : "critical"}
          role="alert"
          action={
            <Button variant="tertiary" onClick={onDismissFailure}>
              {r.errors.dismiss}
            </Button>
          }
        >
          {r.errors[failure.message]}
          {failure.checked ? ` ${r.errors.checked}` : ""}
          {waiting ? ` (${waitSeconds})` : ""}
        </Alert>
      ) : null}
      {failure?.offerTemplate && can.canDraft ? (
        <div className="k-actions">
          <Button variant="secondary" block disabled={busy} onClick={() => request("template")}>
            {r.errors.useTemplate}
          </Button>
        </div>
      ) : null}

      <div className="k-sr-only" role="status" aria-live="polite">
        {drafting ? `${r.loading.title}${action === "draft_ai" ? ` ${r.loading.ai}` : ""}` : ""}
      </div>
      {drafting ? (
        <div className="k-loadingnote" aria-hidden="true">
          <Spinner />
          <span>
            <strong>{r.loading.title}</strong>
            {action === "draft_ai" ? <small>{r.loading.ai}</small> : null}
          </span>
        </div>
      ) : null}

      {can.stale ? (
        <div className="k-alert k-alert--warning k-resolve__stale" role="status">
          <div>
            <h3 className="k-h3">
              {r.stale.title} <span className="k-chip k-chip--warning">{r.preview.stale}</span>
            </h3>
            <p lang={incident.stale_draft_notice ? incident.language : undefined}>{incident.stale_draft_notice ?? r.stale.fallback}</p>
            <p className="k-hint">{r.stale.hidden}</p>
          </div>
        </div>
      ) : null}

      {can.hasCurrentDraft && incident.draft ? (
        <>
          <DraftPreview key={incident.draft.generated_at} t={t} language={language} draft={incident.draft} reviewed={can.reviewed} />
          {can.reviewed && !can.closed && !can.reported && !busy && (
            <div id={ids+"-practice"} tabIndex={-1}><PracticeSend key={incident.draft.generated_at} text={incident.draft.copy_text}/></div>
          )}
          {can.reviewed ? (
            <Alert tone="positive">
              {reviewedAt ? r.review.done(formatDateTime(reviewedAt, language)) : r.preview.reviewed} {r.review.doneNote}
            </Alert>
          ) : can.canReview ? (
            <section className="k-draftreview" aria-labelledby={`${ids}-review`}>
              <h3 tabIndex={-1} id={`${ids}-review`} className="k-h3">
                {r.review.title}
              </h3>
              <p>{r.review.lead}</p>
              <ul className="k-list k-checklist">
                {r.review.checklist.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
              <Button variant="primary" block loading={action === "review"} disabled={busy} onClick={() => void onReview()}>
                {action === "review" ? r.review.saving : r.review.action}
              </Button>
            </section>
          ) : null}
        </>
      ) : null}

      {can.canDraft && can.hasCurrentDraft ? (
        <Button
          variant="secondary"
          block
          aria-expanded={optionsOpen}
          aria-controls={`${ids}-options-body`}
          disabled={busy && !optionsOpen}
          onClick={() => {
            if (optionsOpen) {
              setConsent(false);
              setAiOpen(false);
            }
            setOptionsOpen(!optionsOpen);
          }}
        >
          {optionsOpen ? r.hideOptions : r.prepareAnother}
        </Button>
      ) : null}
      {can.canDraft && can.hasCurrentDraft && !optionsOpen ? (
        <p className="k-hint" data-ai-remaining={incident.ai_drafts.remaining}>
          {can.aiExhausted ? r.ai.exhausted : r.ai.allowance(incident.ai_drafts.remaining, incident.ai_drafts.limit)}
        </p>
      ) : null}
      {can.canDraft && showOptions ? (
        <section tabIndex={-1} id={`${ids}-options-body`} className="k-draftoptions" aria-labelledby={`${ids}-options`}>
          <h3 id={`${ids}-options`} className="k-sr-only">
            {r.heading}
          </h3>
          <RadioGroup<Language>
            legend={r.languageLegend}
            hint={r.languageHint}
            options={(["en", "hi"] as const).map((value) => ({ value, label: t.language[value] }))}
            value={draftLanguage}
            onChange={setDraftLanguage}
            disabled={busy}
          />
          <p className="k-hint">{r.sameFacts}</p>
          <div className="k-draftoptions__grid">
            <article className="k-draftoption" aria-labelledby={`${ids}-template`}>
              <h4 id={`${ids}-template`} className="k-h4">
                {r.template.title}
              </h4>
              <p>{r.template.body}</p>
              <Button variant="primary" block loading={action === "draft_template"} disabled={busy} onClick={() => request("template")}>
                {can.hasCurrentDraft || can.stale ? r.template.again : r.template.action}
              </Button>
            </article>
            <article className="k-draftoption" aria-labelledby={`${ids}-ai`}>
              <h4 id={`${ids}-ai`} className="k-h4">
                {r.ai.title}
              </h4>
              <p>{r.ai.body}</p>
              <p className="k-hint k-hint--strong" data-ai-remaining={incident.ai_drafts.remaining}>
                {r.ai.allowance(incident.ai_drafts.remaining, incident.ai_drafts.limit)}
              </p>
              <p className="k-hint">{r.ai.allowanceNote}</p>
              {can.aiExhausted ? (
                <p className="k-notice" role="status">
                  {r.ai.exhausted}
                </p>
              ) : !aiOpen ? (
                <Button
                  variant="secondary"
                  block
                  disabled={busy || waiting}
                  aria-expanded={false}
                  aria-controls={`${ids}-consent`}
                  onClick={() => {
                    setConsent(false);
                    setConsentMissing(false);
                    setAiOpen(true);
                  }}
                >
                  {can.hasCurrentDraft || can.stale ? r.ai.again : r.ai.action}
                </Button>
              ) : (
                <div id={`${ids}-consent`} className="k-consent" role="group" aria-labelledby={`${ids}-consent-title`}>
                  <h5 id={`${ids}-consent-title`} className="k-h4">
                    {r.ai.consentTitle}
                  </h5>
                  <p data-disclosure={disclosure}>{r.ai.disclosure[disclosure]}</p>
                  <p className="k-hint">{r.ai.consentEach}</p>
                  <div className={`k-confirmbox${consentMissing ? " is-invalid" : ""}`}>
                    <label className="k-confirmbox__label" htmlFor={`${ids}-consent-box`}>
                      <input
                        id={`${ids}-consent-box`}
                        type="checkbox"
                        checked={consent}
                        disabled={busy}
                        aria-invalid={consentMissing ? true : undefined}
                        aria-describedby={consentMissing ? `${ids}-consent-error` : undefined}
                        onChange={(event) => {
                          setConsent(event.target.checked);
                          if (event.target.checked) setConsentMissing(false);
                        }}
                      />
                      <span>{r.ai.consentLabel}</span>
                    </label>
                    {consentMissing ? (
                      <p id={`${ids}-consent-error`} className="k-field__error" role="alert">
                        {r.ai.consentRequired}
                      </p>
                    ) : null}
                  </div>
                  <div className="k-actions">
                    <Button variant="primary" block loading={action === "draft_ai"} disabled={busy || waiting} onClick={() => request("ai")}>
                      {r.ai.action}
                    </Button>
                    <Button
                      variant="tertiary"
                      block
                      disabled={busy}
                      onClick={() => {
                        setConsent(false);
                        setConsentMissing(false);
                        setAiOpen(false);
                      }}
                    >
                      {r.ai.cancel}
                    </Button>
                  </div>
                </div>
              )}
            </article>
          </div>
        </section>
      ) : !can.canDraft ? (
        <p className="k-hint">{r.close.readOnly}</p>
      ) : null}

      {external || can.canReport ? (
        <section className="k-external" aria-labelledby={`${ids}-external`}>
          <h3 id={`${ids}-external`} className="k-h3">
            {r.external.title}
          </h3>
          {external ? (
            <div className="k-external__recorded">
              <p>
                <strong>{r.external.recordedTitle}</strong>
              </p>
              <p>
                {r.external.recorded(
                  r.external.channels[external.channel as ExternalChannel] ?? external.channel,
                  formatDateTime(external.reported_at, language),
                )}
              </p>
              <p lang={incident.language}>{external.note}</p>
              <p className="k-chip k-chip--neutral k-chip--wrap" data-verified={String(external.verified)}>
                {r.external.notVerified}
              </p>
            </div>
          ) : (
            <>
              <p>{r.external.lead}</p>
              <RadioGroup<ExternalChannel>
                legend={r.external.legend}
                options={EXTERNAL_CHANNELS.map((value) => ({ value, label: r.external.channels[value] }))}
                value={channel}
                onChange={(value) => {
                  setChannel(value);
                  setChannelMissing(false);
                }}
                error={channelMissing ? r.external.required : null}
                disabled={busy}
              />
              <Button
                variant="secondary"
                block
                loading={action === "report"}
                disabled={busy}
                onClick={() => {
                  if (!channel) {
                    setChannelMissing(true);
                    return;
                  }
                  void onReport(channel);
                }}
              >
                {action === "report" ? r.external.saving : r.external.action}
              </Button>
            </>
          )}
        </section>
      ) : null}

      <ConfirmDialog
        open={replace !== null}
        title={r.replace.title}
        body={r.replace.body}
        confirmLabel={r.replace.confirm}
        cancelLabel={r.replace.cancel}
        onConfirm={() => {
          const mode = replace;
          setReplace(null);
          if (mode) void send(mode);
        }}
        onCancel={() => {
          // Consent belongs to the request the customer just declined: ask again next time.
          if (replace === "ai") setConsent(false);
          setReplace(null);
        }}
      />
    </section>
  );
}
