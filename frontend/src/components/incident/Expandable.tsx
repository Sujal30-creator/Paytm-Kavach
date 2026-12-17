"use client";
import { useState, type ReactNode } from "react";
import { ChevronDownIcon } from "@/components/Icons";

interface ExpandableProps {
  id: string;
  showLabel: string;
  hideLabel: string;
  defaultOpen?: boolean;
  children: ReactNode;
}

/**
 * A secondary section the customer can open and close. A real button with aria-expanded and aria-controls, so it
 * works with the keyboard and screen readers. Closed content is not rendered.
 */
export function Expandable({ id, showLabel, hideLabel, defaultOpen = false, children }: ExpandableProps) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="k-expandable">
      <button
        type="button"
        className="k-disclosure__summary k-disclosure__button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        <span>{open ? hideLabel : showLabel}</span>
        <ChevronDownIcon aria-hidden="true" focusable="false" className={open ? "is-open" : undefined} />
      </button>
      {open ? (
        <div id={id} className="k-expandable__body">
          {children}
        </div>
      ) : null}
    </div>
  );
}
