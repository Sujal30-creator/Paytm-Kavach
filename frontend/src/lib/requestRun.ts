/**
 * Keeps track of "the latest request" so that a late or cancelled answer cannot overwrite newer state.
 *
 * `begin()` starts a run and aborts the previous one. A result is applied only if `isCurrent(id)` is still true when
 * it arrives. `cancel()` abandons the current run (the customer pressed Cancel, started a new session, or left).
 */
export interface Run {
  id: number;
  signal: AbortSignal;
}
export function createRunTracker() {
  let latest = 0;
  let controller: AbortController | null = null;
  return {
    begin(): Run {
      controller?.abort();
      latest += 1;
      controller = new AbortController();
      return { id: latest, signal: controller.signal };
    },
    isCurrent(id: number): boolean {
      return id === latest && controller !== null && !controller.signal.aborted;
    },
    cancel(): void {
      latest += 1;
      controller?.abort();
      controller = null;
    },
  };
}
export type RunTracker = ReturnType<typeof createRunTracker>;
