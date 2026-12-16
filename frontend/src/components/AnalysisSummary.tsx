"use client";

import { labelEnum, labelRole } from "@/lib/labels";
import { formatMoneyDisplay } from "@/lib/money";
import type { AnalysisResponse } from "@/lib/types";
import { AlertCircleIcon, MessageIcon, PencilIcon, UploadImageIcon } from "./Icons";

interface AnalysisSummaryProps {
  analysis: AnalysisResponse;
  onEditSource: () => void;
}

export function AnalysisSummary({ analysis, onEditSource }: AnalysisSummaryProps) {
  const { result, status, input_type, meta } = analysis;
  const isInsufficient = status === "insufficient_input";

  const amountState = result.requested_amount
    ? "clear"
    : result.amount_ambiguity
      ? "ambiguous"
      : "not_stated";

  const recipientUncertainty = result.ambiguity_indicators.filter(
    (ind) => ind === "recipient_unclear" || ind === "organisation_unclear",
  );

  return (
    <section
      aria-labelledby="analysis-summary-heading"
      className="overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.05),0_10px_28px_-14px_rgba(0,41,112,0.12)]"
    >
      <div className="h-1.5 w-full bg-gradient-to-r from-[#002970] via-[#0284c7] to-[#00baf2]" />

      <div className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[#002970]/8 px-2.5 py-1 text-xs font-semibold text-[#002970]">
                {input_type === "image" ? (
                  <UploadImageIcon className="h-3.5 w-3.5" />
                ) : (
                  <MessageIcon className="h-3.5 w-3.5" />
                )}
                {input_type === "image" ? "Screenshot reading" : "Message extraction"}
              </span>
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                {meta.execution_mode === "mock" ? "Offline mock AI" : "Live Gemini AI"}
              </span>
              {isInsufficient && (
                <span className="inline-flex items-center gap-1 rounded-full border border-amber-400 bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-950">
                  ! Insufficient input
                </span>
              )}
            </div>
            <h2 id="analysis-summary-heading" className="mt-2.5 text-lg font-bold text-slate-900">
              Extracted from {input_type === "image" ? "screenshot" : "message"}
            </h2>
          </div>

          <button
            type="button"
            onClick={onEditSource}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:border-slate-300 hover:bg-slate-100"
          >
            <PencilIcon className="h-3.5 w-3.5" />
            Edit source
          </button>
        </div>

        {/* Hero extraction cards */}
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl border border-slate-200/80 bg-gradient-to-br from-slate-50 to-white p-4">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Expected amount
            </div>

            {amountState === "clear" && result.requested_amount && (
              <div className="mt-1.5">
                <div className="tabular-nums text-3xl font-extrabold tracking-tight text-[#002970]">
                  {formatMoneyDisplay(
                    result.requested_amount.amount,
                    result.requested_amount.currency,
                  )}
                </div>
                {result.requested_amount_grounding === "not_checkable" ? (
                  <p className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-amber-400 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-950">
                    <AlertCircleIcon className="h-3.5 w-3.5 shrink-0" />
                    Unverified reading ({input_type === "image" ? "screenshot" : "words"}) — confirm
                    next
                  </p>
                ) : (
                  <p className="mt-1.5 text-xs font-medium text-slate-600">
                    Grounded directly in the message text
                  </p>
                )}
              </div>
            )}

            {amountState === "ambiguous" && (
              <div className="mt-2">
                <p className="inline-flex items-center gap-1.5 text-xs font-bold text-amber-900">
                  <AlertCircleIcon className="h-4 w-4 shrink-0" />
                  Competing amounts detected
                </p>
                <ul className="mt-2 space-y-1.5">
                  {result.amounts.map((item, idx) => (
                    <li
                      key={`${item.amount}-${idx}`}
                      className="flex items-center justify-between rounded-lg border border-amber-200 bg-amber-50/70 px-2.5 py-1.5 text-xs"
                    >
                      <span className="tabular-nums font-bold text-slate-900">
                        {formatMoneyDisplay(item.amount, item.currency)}
                      </span>
                      <span className="font-medium text-slate-600">{labelRole(item.role)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {amountState === "not_stated" && (
              <div className="mt-1.5">
                <div className="text-base font-bold text-slate-700">No requested amount found</div>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">
                  {result.missing_information[0] ?? "The input did not specify an amount to pay."}
                </p>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-4">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Context &amp; claimed payee
            </div>
            <dl className="mt-2 space-y-2 text-xs">
              <div className="flex items-start justify-between gap-3">
                <dt className="text-slate-500">Purpose</dt>
                <dd className="text-right font-semibold text-slate-900">
                  {result.payment_purpose ?? labelEnum(result.message_category)}
                </dd>
              </div>
              <div className="flex items-start justify-between gap-3">
                <dt className="text-slate-500">Intent</dt>
                <dd className="text-right font-semibold text-slate-900">
                  {labelEnum(result.financial_intent)}
                </dd>
              </div>
              <div className="flex items-start justify-between gap-3">
                <dt className="text-slate-500">Claimed org</dt>
                <dd className="text-right font-semibold text-slate-900">
                  {result.claimed_organisation ?? <span className="text-slate-400">Not named</span>}
                </dd>
              </div>
              <div className="flex items-start justify-between gap-3">
                <dt className="text-slate-500">Claimed payee</dt>
                <dd className="text-right font-semibold text-slate-900 break-all">
                  {result.claimed_recipient?.handle ? (
                    <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] text-[#002970] ring-1 ring-slate-200">
                      {result.claimed_recipient.handle}
                    </code>
                  ) : (
                    result.claimed_recipient?.name ?? (
                      <span className="text-slate-400">Not named</span>
                    )
                  )}
                </dd>
              </div>
            </dl>
          </div>
        </div>

        {/* All amounts pill strip */}
        {result.amounts.length > 0 && (
          <div className="mt-3 rounded-xl border border-slate-200/80 bg-white p-3">
            <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              All amounts in source
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              {result.amounts.map((item, idx) => (
                <div
                  key={`${item.role}-${item.amount}-${idx}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs"
                >
                  <span className="tabular-nums font-bold text-slate-900">
                    {formatMoneyDisplay(item.amount, item.currency)}
                  </span>
                  <span className="text-slate-500">·</span>
                  <span className="font-medium text-slate-700">{labelRole(item.role)}</span>
                  {item.grounding !== "grounded" && (
                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-900">
                      {labelEnum(item.grounding)}
                    </span>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Explanation & uncertainty */}
        <div className="mt-3 space-y-2.5 text-sm">
          <p className="rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 text-xs leading-relaxed text-slate-800 sm:text-sm">
            {result.explanation}
          </p>

          {(recipientUncertainty.length > 0 || result.missing_information.length > 0) && (
            <div className="rounded-xl border border-amber-300 bg-amber-50/80 p-3.5 text-amber-950">
              <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide">
                <AlertCircleIcon className="h-4 w-4 shrink-0" />
                Missing or uncertain details
              </h3>
              <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs leading-relaxed">
                {recipientUncertainty.map((code) => (
                  <li key={code}>
                    {code === "recipient_unclear"
                      ? "Recipient unclear — the message does not clearly state who receives the money."
                      : "Sender / organisation unclear — the claiming organisation is not confirmed."}
                  </li>
                ))}
                {result.missing_information.map((item, idx) => (
                  <li key={`${idx}-${item}`}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {result.inferred_concerns.length > 0 && (
            <div className="rounded-xl border border-amber-300/80 bg-white p-3.5">
              <h3 className="text-xs font-bold uppercase tracking-wide text-amber-950">
                Concerns noted (interpretations, not established facts)
              </h3>
              <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs leading-relaxed text-slate-700">
                {result.inferred_concerns.map((concern, idx) => (
                  <li key={`${idx}-${concern}`}>{concern}</li>
                ))}
              </ul>
            </div>
          )}

          {(result.deadlines.length > 0 || result.urgency_indicators.length > 0) && (
            <div className="flex flex-wrap gap-2 text-xs">
              {result.deadlines.map((d) => (
                <span
                  key={d}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 font-medium text-slate-700"
                >
                  Deadline: {d}
                </span>
              ))}
              {result.urgency_indicators.map((u) => (
                <span
                  key={u}
                  className="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1 font-medium text-amber-950"
                >
                  Urgency cue: &ldquo;{u}&rdquo;
                </span>
              ))}
            </div>
          )}
        </div>

        <p className="mt-3.5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-[11px] text-slate-500">
          <span>
            Analysis ID: <code className="font-mono">{analysis.analysis_id.slice(0, 8)}…</code>
          </span>
          <span>Extracts context only — never confirms sender authenticity.</span>
        </p>
      </div>
    </section>
  );
}
