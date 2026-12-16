import type { Copy } from "@/lib/copy";

export type JourneyStep = "request" | "understand" | "checkout" | "result";
export const JOURNEY_STEPS: JourneyStep[] = ["request", "understand", "checkout", "result"];

/**
 * Contextual progress for the payment check. It only exists inside the journey, never on the home screen.
 * A text summary ("Step 2 of 4: Review") is always visible. The numbered list shows all steps on wide screens.
 */
export function JourneyProgress({ copy, current }: { copy: Copy; current: JourneyStep }) {
  const index = JOURNEY_STEPS.indexOf(current);
  return (
    <nav className="k-progress" aria-label={copy.journey.progressLabel}>
      <p className="k-progress__summary">
        {copy.journey.stepOf(index + 1, JOURNEY_STEPS.length, copy.journey.steps[current])}
      </p>
      <ol className="k-steps">
        {JOURNEY_STEPS.map((step, position) => (
          <li
            key={step}
            className={position < index ? "is-complete" : position === index ? "is-current" : ""}
            aria-current={step === current ? "step" : undefined}
          >
            <span className="k-steps__number" aria-hidden="true">
              {position + 1}
            </span>
            <span className="k-steps__label">{copy.journey.steps[step]}</span>
          </li>
        ))}
      </ol>
    </nav>
  );
}
