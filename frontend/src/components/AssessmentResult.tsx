"use client";

import { useState } from "react";
import {
  OUTCOME_META,
  labelAmountSource,
  labelRecipientStatus,
  labelRole,
  labelSeverity,
  labelSignalCode,
} from "@/lib/labels";
import { formatMoneyDisplay, normalizeInrInput } from "@/lib/money";
import type {
  AssessmentResponse,
  ConfirmationResponse,
  Language,
  Outcome,
} from "@/lib/types";
import {
  AlertCircleIcon,
  AlertTriangleIcon,
  ArrowRightIcon,
  HelpCircleIcon,
  NeutralCheckIcon,
  PencilIcon,
  RefreshIcon,
  ShieldIcon,
} from "./Icons";

interface AssessmentResultProps {
  assessment: AssessmentResponse;
  confirmation: ConfirmationResponse | null;
  language: Language;
  isConfirming: boolean;
  isLoadingSnapshot: boolean;
  confirmationError: string | null;
  staleConfirmationNotice: string | null;
  onConfirmCandidate: (candidateId: string) => void;
  onCorrectAmount: (normalizedAmount: string) => void;
  onReviewEdit: () => void;
  onCancelDemo: () => void;
  onRefreshSnapshot: () => void;
}

function OutcomeIcon({ outcome, className }: { outcome: Outcome; className?: string }) {
  if (outcome === "strong_warning") return <AlertTriangleIcon className={className} />;
  if (outcome === "review_required") return <AlertCircleIcon className={className} />;
  if (outcome === "confirmation_required") return <HelpCircleIcon className={className} />;
  if (outcome === "no_detected_mismatch") return <NeutralCheckIcon className={className} />;
  return <AlertCircleIcon className={className} />;
}

export function AssessmentResult({
  assessment,
  confirmation,
  language,
  isConfirming,
  isLoadingSnapshot,
  confirmationError,
  staleConfirmationNotice,
  onConfirmCandidate,
  onCorrectAmount,
  onReviewEdit,
  onCancelDemo,
  onRefreshSnapshot,
}: AssessmentResultProps) {
  const [selectedCandidateId, setSelectedCandidateId] = useState<string>("");
  const [correctionInput, setCorrectionInput] = useState<string>("");
  const [correctionInputError, setCorrectionInputError] = useState<string | null>(null);

  const meta = OUTCOME_META[assessment.outcome];
  const badgeText = language === "hi" ? meta.badgeHi : meta.badgeEn;
  const { amounts, recipient, warning, signals, confirmation: confState } = assessment;

  const hasAmountConflict =
    amounts.comparison !== null && !amounts.comparison.exact_match;
  const hasRecipientConflict = recipient.status === "mismatch";
  const bothConflictsApply = hasAmountConflict && hasRecipientConflict;

  const handleCandidateSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCandidateId || isConfirming) return;
    onConfirmCandidate(selectedCandidateId);
  };

  const handleCorrectionSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (isConfirming) return;
    const parsed = normalizeInrInput(correctionInput);
    if (!parsed.ok) {
      setCorrectionInputError(parsed.error);
      return;
    }
    setCorrectionInputError(null);
    onCorrectAmount(parsed.normalized);
  };

  const differenceSummary = (() => {
    const cmp = amounts.comparison;
    if (!cmp) return null;
    if (cmp.exact_match || cmp.direction === "equal") {
      return "Amounts match";
    }
    const formattedDiff = formatMoneyDisplay(cmp.difference, amounts.proposed.currency);
    const pct = cmp.relative_percent ? ` (${cmp.relative_percent}%)` : "";
    if (cmp.direction === "over") {
      return `+${formattedDiff} extra${pct}`;
    }
    return `-${formattedDiff} less${pct}`;
  })();

  const bannerAccent: Record<Outcome, string> = {
    strong_warning: "border-red-500 bg-gradient-to-br from-red-50 via-white to-red-50/40",
    review_required: "border-amber-400 bg-gradient-to-br from-amber-50 via-white to-amber-50/40",
    confirmation_required: "border-[#0284c7] bg-gradient-to-br from-sky-50 via-white to-blue-50/40",
    no_detected_mismatch: "border-slate-300 bg-gradient-to-br from-slate-50 via-white to-slate-50",
    insufficient_information:
      "border-slate-300 bg-gradient-to-br from-slate-50 via-white to-slate-100/60",
  };

  const iconBg: Record<Outcome, string> = {
    strong_warning: "bg-red-100 text-red-800 border-red-300",
    review_required: "bg-amber-100 text-amber-900 border-amber-300",
    confirmation_required: "bg-sky-100 text-[#002970] border-sky-300",
    no_detected_mismatch: "bg-slate-200/80 text-slate-800 border-slate-300",
    insufficient_information: "bg-slate-200 text-slate-700 border-slate-300",
  };

  return (
    <section
      aria-labelledby="assessment-result-heading"
      className={`kavach-result overflow-hidden rounded-2xl border-2 p-5 shadow-[0_2px_6px_rgba(15,23,42,0.06),0_16px_36px_-14px_rgba(0,41,112,0.14)] ${bannerAccent[assessment.outcome]}`}
    >
      {/* Outcome Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div
            className={`mt-0.5 flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border ${iconBg[assessment.outcome]}`}
          >
            <OutcomeIcon outcome={assessment.outcome} className="h-6 w-6" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-bold uppercase tracking-wide ${meta.badgeClass}`}
              >
                <span aria-hidden="true">{meta.symbol}</span>
                <span>{badgeText}</span>
              </span>
              <span className="rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-[11px] font-semibold text-slate-600">
                Demo payment · No money moved
              </span>
            </div>
            <h2
              id="assessment-result-heading"
              className="mt-2 text-lg font-extrabold leading-snug text-slate-950 sm:text-xl"
            >
              {warning.headline}
            </h2>
          </div>
        </div>
      </div>

      {/* Combined conflict highlight */}
      {bothConflictsApply && (
        <div
          role="alert"
          className="mt-3.5 flex items-start gap-2.5 rounded-xl border-2 border-red-700 bg-white p-3.5 text-sm font-semibold text-red-950 shadow-xs"
        >
          <AlertTriangleIcon className="mt-0.5 h-5 w-5 shrink-0 text-red-700" />
          <span>
            Both the amount and the recipient differ from the message ({differenceSummary};{" "}
            {recipient.expected?.display_name ?? "expected payee"} vs{" "}
            {recipient.proposed?.display_name ?? "chosen payee"}).
          </span>
        </div>
      )}

      {/* Stale 409 recovery notice */}
      {staleConfirmationNotice && (
        <div
          role="alert"
          className="mt-3.5 flex items-start gap-2.5 rounded-xl border border-amber-500 bg-amber-50 p-3.5 text-sm text-amber-950"
        >
          <AlertCircleIcon className="mt-0.5 h-5 w-5 shrink-0 text-amber-800" />
          <div>
            <span className="font-bold">Confirmation updated: </span>
            {staleConfirmationNotice}
          </div>
        </div>
      )}

      {/* Server warning body */}
      <p className="mt-3.5 rounded-xl border border-slate-200/90 bg-white p-4 text-sm leading-relaxed text-slate-800 shadow-2xs">
        {warning.body}
      </p>

      {/* Side-by-side Bill vs Payment Comparison Strip */}
      <div className="mt-4 rounded-xl border border-slate-200/90 bg-white p-4 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2.5">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Amount comparison
          </span>
          {differenceSummary && (
            <span
              className={`tabular-nums rounded-full border px-2.5 py-0.5 text-xs font-bold ${
                amounts.comparison?.exact_match
                  ? "border-slate-300 bg-slate-100 text-slate-800"
                  : amounts.comparison?.significant
                    ? "border-red-600 bg-red-50 text-red-900"
                    : "border-amber-500 bg-amber-50 text-amber-950"
              }`}
            >
              {differenceSummary}
            </span>
          )}
        </div>

        <div className="mt-3 grid items-center gap-3 sm:grid-cols-[1fr_auto_1fr]">
          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Expected from bill
            </div>
            {amounts.expected ? (
              <>
                <div className="tabular-nums mt-1 text-2xl font-extrabold text-slate-900">
                  {formatMoneyDisplay(amounts.expected.amount, amounts.expected.currency)}
                </div>
                <div className="mt-1 text-[11px] font-medium text-slate-600">
                  {labelAmountSource(amounts.expected.source, language)}
                </div>
                {amounts.expected.original_extracted_amount && (
                  <div className="mt-1 text-[11px] text-slate-500">
                    Original reading:{" "}
                    {formatMoneyDisplay(
                      amounts.expected.original_extracted_amount,
                      amounts.expected.currency,
                    )}
                  </div>
                )}
              </>
            ) : (
              <div className="mt-1 text-sm font-semibold text-slate-500">
                {assessment.outcome === "confirmation_required"
                  ? "Awaiting confirmation"
                  : "Not established"}
              </div>
            )}
          </div>

          <div className="hidden justify-center sm:flex">
            <div className="flex h-8 w-8 items-center justify-center rounded-full border border-slate-200 bg-slate-100 text-slate-500">
              <ArrowRightIcon className="h-4 w-4" />
            </div>
          </div>

          <div className="rounded-xl border border-[#002970]/20 bg-[#002970]/[0.03] p-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-[#002970]">
              Entered demo payment
            </div>
            <div className="tabular-nums mt-1 text-2xl font-extrabold text-[#002970]">
              {formatMoneyDisplay(amounts.proposed.amount, amounts.proposed.currency)}
            </div>
            <div className="mt-1 text-[11px] font-medium text-slate-600">
              Demo payment input
            </div>
          </div>
        </div>

        {amounts.expected && amounts.comparison && !amounts.comparison.exact_match && (
          <div className="difference-visual">
            <span>{amounts.comparison.direction === "over" ? (language === "hi" ? "संभावित अतिरिक्त भुगतान" : "Potential overpayment") : (language === "hi" ? "राशि का अंतर" : "Payment shortfall")}</span>
            <strong>{formatMoneyDisplay(amounts.comparison.difference, amounts.proposed.currency)}</strong>
            <div className="comparison-bars" aria-hidden="true">
              <div><i style={{width: `${100 * Number(amounts.expected.amount) / Math.max(Number(amounts.expected.amount), Number(amounts.proposed.amount), 1)}%`}} /></div>
              <div><i style={{width: `${100 * Number(amounts.proposed.amount) / Math.max(Number(amounts.expected.amount), Number(amounts.proposed.amount), 1)}%`}} /></div>
            </div>
            <small>{language === "hi" ? "मूल बिल / दर्ज राशि" : "Original bill / entered amount"}</small>
          </div>
        )}

        {/* Recipient Comparison */}
        <div className="mt-3.5 border-t border-slate-100 pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
              Recipient comparison
            </span>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${
                recipient.status === "mismatch"
                  ? "border-red-600 bg-red-50 text-red-900"
                  : recipient.status === "identifier_match"
                    ? "border-slate-300 bg-slate-100 text-slate-800"
                    : "border-amber-500 bg-amber-50 text-amber-950"
              }`}
            >
              {labelRecipientStatus(recipient.status, language)}
            </span>
          </div>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <div className="rounded-lg border border-slate-200/80 bg-slate-50 px-3 py-2 text-xs">
              <span className="block text-[11px] text-slate-500">Message points to</span>
              <span className="font-semibold text-slate-900">
                {recipient.expected?.display_name ?? "Not identified"}
              </span>
            </div>
            <div className="rounded-lg border border-slate-200/80 bg-slate-50 px-3 py-2 text-xs">
              <span className="block text-[11px] text-slate-500">Selected demo payee</span>
              <span className="font-semibold text-slate-900">
                {recipient.proposed?.display_name ?? "None selected"}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Confirmation Required Panel (never preselected) */}
      {assessment.outcome === "confirmation_required" && confState.candidates.length > 0 && (
        <div className="mt-4 rounded-2xl border-2 border-[#0284c7] bg-white p-4 shadow-sm">
          <div className="flex items-start gap-2.5">
            <HelpCircleIcon className="mt-0.5 h-5 w-5 shrink-0 text-[#0284c7]" />
            <div>
              <h3 className="text-base font-bold text-slate-900">
                Confirm the amount you were asked to pay
              </h3>
              <p className="mt-0.5 text-xs leading-relaxed text-slate-600">
                {assessment.analysis.input_type === "image"
                  ? "Screenshot readings are unverified. Select the amount shown on your bill, or enter the exact amount below."
                  : "Select which amount in the message applies, or enter the exact amount below."}
              </p>
            </div>
          </div>

          <form onSubmit={handleCandidateSubmit} className="mt-3.5 space-y-2.5">
            <fieldset className="space-y-2">
              <legend className="sr-only">Extracted amount candidates</legend>
              {confState.candidates.map((cand) => {
                const isSelected = selectedCandidateId === cand.candidate_id;
                return (
                  <label
                    key={cand.candidate_id}
                    className={`flex cursor-pointer items-center justify-between gap-3 rounded-xl border-2 p-3 transition ${
                      isSelected
                        ? "border-[#002970] bg-sky-50/70"
                        : "border-slate-200 bg-slate-50/60 hover:border-slate-300 hover:bg-slate-100/70"
                    }`}
                  >
                    <span className="flex items-center gap-3">
                      <input
                        type="radio"
                        name="candidate_id"
                        value={cand.candidate_id}
                        checked={isSelected}
                        onChange={() => setSelectedCandidateId(cand.candidate_id)}
                        className="h-4 w-4 accent-[#002970]"
                      />
                      <span>
                        <span className="tabular-nums block text-lg font-extrabold text-slate-900">
                          {formatMoneyDisplay(cand.amount, cand.currency)}
                        </span>
                        <span className="block text-xs text-slate-600">
                          {labelRole(cand.role)} ·{" "}
                          {cand.source === "ai_extracted"
                            ? "Read from screenshot — please confirm"
                            : "Found in message text"}
                        </span>
                      </span>
                    </span>
                    <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-500">
                      {cand.candidate_id}
                    </span>
                  </label>
                );
              })}
            </fieldset>

            <button
              type="submit"
              disabled={!selectedCandidateId || isConfirming}
              className="w-full rounded-xl bg-[#002970] px-4 py-3 text-sm font-bold text-white shadow-xs transition hover:bg-[#001f57] disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-500"
            >
              {isConfirming ? "Confirming & reassessing..." : "Confirm selected amount & reassess"}
            </button>
          </form>

          <form onSubmit={handleCorrectionSubmit} className="mt-4 border-t border-slate-200 pt-3.5">
            <label
              htmlFor="correct-amount-input"
              className="block text-xs font-bold uppercase tracking-wide text-slate-700"
            >
              Or enter the correct amount (INR)
            </label>
            <div className="mt-1.5 flex flex-col gap-2 sm:flex-row">
              <input
                id="correct-amount-input"
                type="text"
                inputMode="decimal"
                placeholder="e.g. 1250.00"
                value={correctionInput}
                onChange={(e) => {
                  setCorrectionInput(e.target.value);
                  setCorrectionInputError(null);
                }}
                className="tabular-nums flex-1 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm font-semibold text-slate-900 focus:border-[#002970] focus:outline-none focus:ring-2 focus:ring-sky-200"
              />
              <button
                type="submit"
                disabled={isConfirming}
                className="rounded-xl border border-slate-300 bg-slate-50 px-4 py-2.5 text-sm font-bold text-slate-900 transition hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-60"
              >
                Use corrected amount
              </button>
            </div>
            {correctionInputError && (
              <p role="alert" className="mt-1.5 text-xs font-semibold text-red-700">
                {correctionInputError}
              </p>
            )}
          </form>

          {confirmationError && (
            <p
              role="alert"
              className="mt-2.5 rounded-xl border border-red-300 bg-red-50 p-2.5 text-xs font-medium text-red-900"
            >
              {confirmationError}
            </p>
          )}
        </div>
      )}

      {/* Confirmation Notice */}
      {confirmation && (
        <div className="mt-3.5 flex items-start gap-2 rounded-xl border border-sky-300 bg-sky-50/70 p-3 text-xs text-slate-800">
          <ShieldIcon className="mt-0.5 h-4 w-4 shrink-0 text-[#002970]" />
          <div>
            <span className="font-bold">
              Customer confirmation (revision {confirmation.revision}):{" "}
            </span>
            {confirmation.notice}
          </div>
        </div>
      )}

      {/* Signals */}
      {signals.length > 0 && (
        <div className="mt-3.5 rounded-xl border border-slate-200/90 bg-white p-3.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Checks &amp; signals
          </div>
          <ul className="mt-2 flex flex-wrap gap-2">
            {signals.map((sig, idx) => {
              const sev = labelSeverity(sig.severity);
              return (
                <li
                  key={`${sig.code}-${idx}`}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold ${sev.className}`}
                >
                  <span aria-hidden="true" className="font-bold">
                    {sev.symbol}
                  </span>
                  <span>
                    {sev.text}: {labelSignalCode(sig.code)}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {/* Recommended Actions */}
      {warning.action_labels.length > 0 && (
        <div className="mt-3 rounded-xl border border-slate-200/90 bg-white p-3.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Suggested next steps
          </div>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs leading-relaxed text-slate-800 sm:text-sm">
            {warning.action_labels.map((action) => (
              <li key={action.code}>{action.text}</li>
            ))}
          </ul>
        </div>
      )}

      {/* About this check */}
      {warning.limitation_notes.length > 0 && (
        <div className="mt-3 rounded-xl border border-slate-200/80 bg-white/80 p-3.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            About this check
          </div>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs leading-relaxed text-slate-600">
            {warning.limitation_notes.map((note) => (
              <li key={note.code}>{note.text}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Bottom Action Bar (Review & Cancel — NO payment success screen) */}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-200/80 pt-4">
        <div className="flex flex-wrap gap-2.5">
          <button
            type="button"
            onClick={onReviewEdit}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#002970] px-4 py-2.5 text-sm font-bold text-white shadow-xs transition hover:bg-[#001f57]"
          >
            <PencilIcon className="h-4 w-4" />
            Review &amp; edit payment
          </button>
          <button
            type="button"
            onClick={onCancelDemo}
            className="rounded-xl border-2 border-red-700 bg-white px-4 py-2.5 text-sm font-bold text-red-800 transition hover:bg-red-50"
          >
            Cancel demo payment
          </button>
        </div>

        <button
          type="button"
          onClick={onRefreshSnapshot}
          disabled={isLoadingSnapshot}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-60"
        >
          <RefreshIcon className="h-3.5 w-3.5" />
          {isLoadingSnapshot ? "Verifying..." : "Reload saved snapshot"}
        </button>
      </div>

      <p className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
        <span>
          Assessment ID: <code className="font-mono">{assessment.assessment_id.slice(0, 8)}…</code>
        </span>
        <span>Simulation only — no payment was authorised or executed.</span>
      </p>
    </section>
  );
}
