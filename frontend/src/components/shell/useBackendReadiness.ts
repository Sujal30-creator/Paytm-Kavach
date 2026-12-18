"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getReadiness } from "@/lib/kavach";
import { createReadinessMonitor, INITIAL_READINESS, type ReadinessMonitor, type ReadinessState } from "@/lib/readiness";

/**
 * The backend readiness for the whole app. One bounded period of GET /health/ready checks starts when the app
 * opens. `recheck` starts another period only if none is running (used by "Try again" and after a request the
 * customer made could not reach the backend). Everything stops when the app unmounts.
 */
export function useBackendReadiness(): ReadinessState & { recheck: () => void } {
  const [state, setState] = useState<ReadinessState>(INITIAL_READINESS);
  const monitor = useRef<ReadinessMonitor | null>(null);

  useEffect(() => {
    const instance = createReadinessMonitor({ check: (signal) => getReadiness(signal), onChange: setState });
    monitor.current = instance;
    instance.start();
    return () => {
      instance.stop();
      if (monitor.current === instance) monitor.current = null;
    };
  }, []);

  const recheck = useCallback(() => monitor.current?.start(), []);
  return { ...state, recheck };
}
