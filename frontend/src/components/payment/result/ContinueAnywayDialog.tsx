"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import type { ContinueOverridePrompt } from "@/lib/continueOverride";

interface ContinueAnywayDialogProps {
  open: boolean;
  prompt: ContinueOverridePrompt;
  onGoBack: () => void;
  onProceed: () => void;
}

/**
 * Confirmation modal shown when a customer selects "Continue anyway" below a warning.
 * Uses native <dialog role="alertdialog">: Escape and backdrop click always close as "Go back",
 * "Go back and check" receives initial focus and primary styling, and important warnings
 * require ticking an explicit acknowledgement checkbox before enabling "Continue with <amount>".
 */
export function ContinueAnywayDialog({
  open,
  prompt,
  onGoBack,
  onProceed,
}: ContinueAnywayDialogProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const titleId = useId();
  const descId = useId();
  const [acknowledged, setAcknowledged] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      openerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      dialog.showModal();
    }
    if (!open && dialog.open) {
      dialog.close();
      const opener = openerRef.current;
      openerRef.current = null;
      if (opener?.isConnected) opener.focus();
    }
  }, [open]);

  function handleGoBack() {
    setAcknowledged(false);
    onGoBack();
  }

  function handleProceed() {
    if (prompt.requiresAcknowledgement && !acknowledged) return;
    setAcknowledged(false);
    onProceed();
  }

  return (
    <dialog
      ref={dialogRef}
      role="alertdialog"
      className="k-dialog k-dialog--override"
      aria-labelledby={titleId}
      aria-describedby={descId}
      onCancel={(event) => {
        event.preventDefault();
        handleGoBack();
      }}
      onClick={(event) => {
        if (event.target === dialogRef.current) {
          handleGoBack();
        }
      }}
    >
      <h2 id={titleId} className="k-dialog__title">
        {prompt.title}
      </h2>
      <p id={descId} className="k-dialog__body">
        {prompt.description}
      </p>
      {prompt.extraNote ? <p className="k-dialog__note">{prompt.extraNote}</p> : null}
      <p className="k-hint k-dialog__control">{prompt.controlNote}</p>

      {prompt.requiresAcknowledgement ? (
        <label className="k-dialog__ack">
          <input
            type="checkbox"
            checked={acknowledged}
            onChange={(event) => setAcknowledged(event.target.checked)}
          />
          <span>{prompt.checkboxLabel}</span>
        </label>
      ) : null}

      <div className="k-dialog__actions k-dialog__actions--stack">
        <Button variant="primary" size="lg" block autoFocus onClick={handleGoBack}>
          {prompt.goBackLabel}
        </Button>
        <Button
          variant="secondary"
          block
          disabled={prompt.requiresAcknowledgement && !acknowledged}
          onClick={handleProceed}
        >
          {prompt.proceedLabel}
        </Button>
      </div>
    </dialog>
  );
}
