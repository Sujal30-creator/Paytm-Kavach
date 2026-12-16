import type { ReactNode } from "react";

type AlertTone = "info" | "warning" | "critical" | "positive";

interface AlertProps {
  tone: AlertTone;
  children: ReactNode;
  /** "alert" interrupts a screen reader and is for errors. "status" is polite. */
  role?: "alert" | "status";
  action?: ReactNode;
}

export function Alert({ tone, children, role = "status", action }: AlertProps) {
  return (
    <div className={`k-alert k-alert--${tone}`} role={role}>
      <div className="k-alert__body">{children}</div>
      {action ? <div className="k-alert__action">{action}</div> : null}
    </div>
  );
}
