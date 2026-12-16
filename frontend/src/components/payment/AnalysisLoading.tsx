import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import type { Copy } from "@/lib/copy";
import type { InputMode } from "@/components/home/HomeScreen";
import type { BackendMode } from "./RequestStep";
interface AnalysisLoadingProps {
  copy: Copy;
  mode: InputMode;
  backendMode: BackendMode;
  onCancel: () => void;
}
/**
 * Shown while the analysis request is running. It reports only what is known: a request is in flight. There is no
 * progress bar, no percentage and no staged "reading, thinking, checking" messages, because the backend reports none.
 * The cancel button aborts the request, and any late answer is ignored.
 */
export function AnalysisLoading({ copy, mode, backendMode, onCancel }: AnalysisLoadingProps) {
  const t = copy.request;
  const title = mode === "image" ? t.loadingTitleImage : t.loadingTitleText;
  return (
    <section className="k-panel k-loading" aria-labelledby="loading-heading" aria-busy="true">
      <Spinner className="k-spinner--lg" />
      <h1 id="loading-heading" tabIndex={-1} data-screen-heading className="k-h1 k-h1--step">
        {title}
      </h1>
      <p className="k-muted">{t.loadingBody}</p>
      {backendMode === "mock" ? <p className="k-hint">{t.loadingMock}</p> : null}
      {backendMode === "live" ? <p className="k-hint">{t.loadingLive}</p> : null}
      <Button variant="secondary" onClick={onCancel}>
        {t.loadingCancel}
      </Button>
    </section>
  );
}
