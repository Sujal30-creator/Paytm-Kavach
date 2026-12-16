import type { Copy } from "@/lib/copy";
import type { ReadinessResponse } from "@/lib/types";

/**
 * A discreet line saying which kind of backend the app is talking to. It reports the configured mode only. It does
 * not claim that a live AI request will succeed, and it shows no infrastructure detail.
 * `readiness` is undefined while the first check is pending and null when the backend could not be reached.
 */
export function BackendMode({ copy, readiness }: { copy: Copy; readiness: ReadinessResponse | null | undefined }) {
  if (readiness === undefined) return null;
  let label: string;
  if (readiness === null) label = copy.header.modeUnavailable;
  else if (readiness.status !== "ready") label = copy.header.modeNotReady;
  else label = readiness.modes.ai_execution_mode === "live" ? copy.header.modeLive : copy.header.modeMock;
  return (
    <span className="k-mode">
      {copy.header.modeLabel}: {label}
    </span>
  );
}
