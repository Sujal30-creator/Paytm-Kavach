"use client";
import { useId, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import type { IncidentCopy } from "@/lib/incidentCopy";
import type { DraftView } from "@/lib/incidentTypes";
import { copyExactText, draftSource } from "@/lib/resolve";
import type { Language } from "@/lib/types";
import { formatDateTime } from "./format";

interface DraftPreviewProps {
  t: IncidentCopy;
  /** The interface language, for labels and dates. The draft text stays in the draft's own language. */
  language: Language;
  draft: DraftView;
  reviewed: boolean;
}

/**
 * The server's current complaint draft, shown as a document for the customer to review. Every value is the server's
 * plain text, rendered as text (no HTML). Nothing is added, translated or recalculated. "Copy complaint" writes the
 * server's exact `copy_text`, only when pressed, and is never treated as reviewing or sending.
 */
export function DraftPreview({ t, language, draft, reviewed }: DraftPreviewProps) {
  const r = t.resolve;
  const p = r.preview;
  const ids = useId();
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const [showExact, setShowExact] = useState(false);
  const [large, setLarge] = useState(false);
  const textRef = useRef<HTMLTextAreaElement | null>(null);
  const source = draftSource(draft);
  const textLang = draft.language;

  async function copy() {
    setCopyState("idle");
    const outcome = await copyExactText(draft.copy_text, typeof navigator === "undefined" ? null : navigator.clipboard);
    setCopyState(outcome);
    if (outcome === "failed") {
      setShowExact(true);
      // Let the text appear, then select it so the customer can copy it themselves.
      window.setTimeout(() => {
        textRef.current?.focus();
        textRef.current?.select();
      }, 0);
    }
  }

  return (
    <article className="k-draftdoc" aria-labelledby={`${ids}-title`}>
      <header className="k-draftdoc__head">
        <h3 id={`${ids}-title`} tabIndex={-1} className="k-h2 k-draftdoc__title">
          {p.title}
        </h3>
        <p className="k-chip k-chip--info k-chip--wrap">{p.badge}</p>
        <p className={`k-chip k-chip--wrap ${reviewed ? "k-chip--positive" : "k-chip--neutral"}`} data-draft-state={reviewed ? "reviewed" : "current"}>
          {reviewed ? p.reviewed : p.current}
        </p>
      </header>
      <dl className="k-draftdoc__meta">
        <div>
          <dt>{p.kindLabel}</dt>
          <dd>{p.kind[draft.draft_kind]}</dd>
        </div>
        <div>
          <dt>{p.sourceLabel}</dt>
          <dd>
            <span className={`k-chip k-chip--wrap ${source === "template" ? "k-chip--neutral" : "k-chip--info"}`} data-source={source}>
              {p.source[source]}
            </span>
          </dd>
        </div>
        <div>
          <dt>{p.languageLabel}</dt>
          <dd>{t.language[draft.language]}</dd>
        </div>
        <div>
          <dt>{p.createdLabel}</dt>
          <dd>{formatDateTime(draft.generated_at, language)}</dd>
        </div>
      </dl>
      <p className="k-hint" lang={textLang}>
        {draft.generation_notice}
      </p>

      <div className="k-draftdoc__actions">
        <Button variant="primary" size="lg" onClick={copy}>
          {r.copy.action}
        </Button>
        <Button variant="tertiary" aria-pressed={large} onClick={() => setLarge((value) => !value)}>
          {p.larger}
        </Button>
        <p className="k-hint" role="status" aria-live="polite">
          {copyState === "copied" ? r.copy.copied : copyState === "failed" ? r.copy.failed : ""}
        </p>
      </div>
      <div className={`k-draftdoc__paper${large ? " k-draftdoc__paper--large" : ""}`} lang={textLang}>
        <p className="k-draftdoc__subject">
          <span className="k-draftdoc__label" lang={language}>
            {p.subject}
          </span>
          <strong className="k-draftdoc__subjecttext">{draft.subject}</strong>
        </p>
        <p>{draft.summary}</p>
        <h4 className="k-h4" lang={language}>
          {p.details}
        </h4>
        <dl className="k-draftdoc__details">
          {draft.confirmed_details.map((row) => (
            <div key={row.code}>
              <dt>{row.label}</dt>
              <dd>
                {row.value}
                {row.provenance_note ? <small> ({row.provenance_note})</small> : null}
              </dd>
            </div>
          ))}
        </dl>
        {draft.discrepancy ? (
          <section className="k-draftdoc__diff" aria-label={p.difference}>
            <p>{draft.discrepancy.text}</p>
            <p>{draft.discrepancy.direction_text}</p>
          </section>
        ) : null}
        <h4 className="k-h4" lang={language}>
          {p.assistance}
        </h4>
        <p>{draft.requested_assistance}</p>
        {draft.missing_information_text.length > 0 ? (
          <>
            <h4 className="k-h4" lang={language}>
              {p.missing}
            </h4>
            <ul className="k-list">
              {draft.missing_information_text.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </>
        ) : null}
        {draft.evidence_checklist.length > 0 ? (
          <>
            <h4 className="k-h4" lang={language}>
              {p.evidence}
            </h4>
            <ul className="k-list">
              {draft.evidence_checklist.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </>
        ) : null}
        <p className="k-notice">{draft.review_notice}</p>
      </div>

      <section className="k-draftdoc__limits" aria-labelledby={`${ids}-limits`}>
        <h4 id={`${ids}-limits`} className="k-h4">
          {p.limits}
        </h4>
        <ul className="k-list" lang={textLang}>
          {draft.limitations.map((limitation) => (
            <li key={limitation.code}>{limitation.text}</li>
          ))}
        </ul>
      </section>

      <div className="k-expandable">
        <button
          type="button"
          className="k-disclosure__summary k-disclosure__button"
          aria-expanded={showExact}
          aria-controls={`${ids}-exact`}
          onClick={() => setShowExact((open) => !open)}
        >
          <span>{showExact ? p.exactHide : p.exactShow}</span>
        </button>
        {showExact ? (
          <div id={`${ids}-exact`} className="k-expandable__body">
            <p className="k-hint" id={`${ids}-exact-hint`}>
              {p.exactHint}
            </p>
            <label className="k-label" htmlFor={`${ids}-exact-text`}>
              {p.exactLabel}
            </label>
            <textarea
              id={`${ids}-exact-text`}
              ref={textRef}
              className="k-textarea k-draftdoc__exact"
              readOnly
              lang={textLang}
              value={draft.copy_text}
              rows={12}
              aria-describedby={`${ids}-exact-hint`}
            />
            <Button
              variant="secondary"
              onClick={() => {
                textRef.current?.focus();
                textRef.current?.select();
              }}
            >
              {r.copy.select}
            </Button>
          </div>
        ) : null}
      </div>
    </article>
  );
}
