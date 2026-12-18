import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import type { Copy } from "@/lib/copy";
import type { ReadinessPhase } from "@/lib/readiness";

/**
 * A calm line at the top of every screen while the backend is getting ready or could not be reached. The live
 * region is always present so the change is announced politely. Nothing on the page is disabled or cleared by it:
 * the customer can keep reading and typing. It never guesses the cause (for example "asleep").
 */
export function ReadinessNotice({
  copy,
  phase,
  justBecameReady,
  onRetry,
}: {
  copy: Copy;
  phase: ReadinessPhase;
  justBecameReady: boolean;
  onRetry: () => void;
}) {
  const t = copy.readiness;
  let content: React.ReactNode = null;
  if (phase === "waiting") {
    content = (
      <div className="k-readiness k-readiness--waiting" data-readiness="waiting">
        <Spinner className="k-readiness__spinner" />
        <div className="k-readiness__text">
          <p className="k-readiness__title">{t.waitingTitle}</p>
          <p className="k-hint">{t.waitingBody}</p>
        </div>
      </div>
    );
  } else if (phase === "unavailable") {
    content = (
      <div className="k-readiness k-readiness--unavailable" data-readiness="unavailable">
        <div className="k-readiness__text">
          <p className="k-readiness__title">{t.unavailableTitle}</p>
          <p className="k-hint">{t.unavailableBody}</p>
        </div>
        <Button variant="secondary" className="k-readiness__retry" onClick={onRetry}>
          {t.retry}
        </Button>
      </div>
    );
  } else if (phase === "ready" && justBecameReady) {
    content = (
      <div className="k-readiness k-readiness--ready" data-readiness="ready">
        <p className="k-readiness__title">{t.readyTitle}</p>
      </div>
    );
  }
  return (
    <div className="k-readiness-region" role="status" aria-live="polite">
      {content}
    </div>
  );
}
