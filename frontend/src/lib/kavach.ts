import type {
  AnalysisResponse,
  ApiErrorBody,
  AssessmentRequest,
  AssessmentResponse,
  ConfirmationRequest,
  ConfirmationResponse,
  Language,
  MerchantDirectory,
  ReadinessResponse,
  SemanticMatchResponse,
} from "./types";
import type {
  PaymentAnomalyRequest,
  PaymentAnomalyResponse,
  ProfileDirectoryResponse,
} from "./anomalyTypes";
import type {
  ImpersonationCheckRequest,
  ImpersonationCheckResponse,
  IntentCheckRequest,
  IntentCheckResponse,
} from "./protectionCheckTypes";
import type {
  CreateIncidentRequest,
  DraftRequest,
  IncidentResponse,
  PatchRequest,
  PlanRequest,
  ProtectionPlan,
} from "./incidentTypes";

const SESSION_KEY = "kavach-demo-session";

/**
 * Request time limits. Reads and deterministic checks are quick. Operations that may call an AI model
 * (analysis today, complaint drafting later) get at least a minute: the backend allows up to 45 seconds
 * of AI time plus database time, and a live complaint draft has been observed at about 30 seconds.
 */
export const TIMEOUT_QUICK_MS = 15_000;
export const TIMEOUT_AI_MS = 75_000;

function apiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
  const trimmed = configured.replace(/\/+$/, "");
  return `${trimmed}/api/v1`;
}

/**
 * One demo session UUID per browser tab session.
 * This is a demonstration isolation header, not authentication.
 * Raw messages and images are never stored in browser storage.
 */
export function getDemoSessionId(): string {
  if (typeof window === "undefined") {
    return "";
  }
  let existing = window.sessionStorage.getItem(SESSION_KEY);
  if (!existing) {
    existing = window.crypto.randomUUID();
    window.sessionStorage.setItem(SESSION_KEY, existing);
  }
  return existing;
}

export function resetDemoSessionId(): string {
  if (typeof window === "undefined") {
    return "";
  }
  const next = window.crypto.randomUUID();
  window.sessionStorage.setItem(SESSION_KEY, next);
  return next;
}

/**
 * What kind of failure this was, in terms the interface can act on.
 * - network: the backend could not be reached.
 * - timeout: the request exceeded its time limit and was cancelled. The outcome on the server is unknown.
 * - aborted: the caller cancelled the request (for example the customer reset the session).
 * - validation: 422. not_found: 404 (missing, expired or another session). conflict: 409.
 * - too_large: 413. unsupported_media: 415. rate_limited: 429. provider: 502 or 504 (the AI service).
 * - unavailable: 503. server: any other 5xx. unexpected: an answer that is not the documented error body.
 */
export type ErrorKind =
  | "network"
  | "timeout"
  | "aborted"
  | "validation"
  | "not_found"
  | "conflict"
  | "too_large"
  | "unsupported_media"
  | "rate_limited"
  | "provider"
  | "unavailable"
  | "server"
  | "unexpected";

export type ApiResult<T> =
  | {
      ok: true;
      status: number;
      data: T;
      location: string | null;
      requestId: string | null;
    }
  | {
      ok: false;
      status: number;
      kind: ErrorKind;
      retryAfterSeconds: number | null;
      error: ApiErrorBody["error"];
    };

export function classifyStatus(status: number, hasErrorBody: boolean): ErrorKind {
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 413) return "too_large";
  if (status === 415) return "unsupported_media";
  if (status === 422) return "validation";
  if (status === 429) return "rate_limited";
  if (status === 502 || status === 504) return "provider";
  if (status === 503) return "unavailable";
  if (status >= 500) return "server";
  return hasErrorBody ? "validation" : "unexpected";
}

export function parseRetryAfter(headerValue: string | null): number | null {
  if (!headerValue) return null;
  const seconds = Number.parseInt(headerValue, 10);
  return Number.isFinite(seconds) && seconds > 0 ? seconds : null;
}

interface RequestOptions {
  /** Send X-Demo-Session-Id. Default true. */
  includeSession?: boolean;
  /** Time limit for the whole request including reading the body. */
  timeoutMs?: number;
  /** Lets the caller cancel the request, for example when the customer resets the session. */
  signal?: AbortSignal;
}

function failure(
  status: number,
  kind: ErrorKind,
  code: string,
  message: string,
  retryAfterSeconds: number | null = null,
  requestId = "client",
): ApiResult<never> {
  return {
    ok: false,
    status,
    kind,
    retryAfterSeconds,
    error: { code, message, details: null, request_id: requestId },
  };
}

/**
 * One HTTP request. It is never repeated automatically: callers decide whether a person may try again, because
 * repeating a request that changes data could create a duplicate.
 */
async function requestApi<T>(
  path: string,
  init: RequestInit = {},
  options: RequestOptions = {},
): Promise<ApiResult<T>> {
  const { includeSession = true, timeoutMs = TIMEOUT_QUICK_MS, signal } = options;
  if (signal?.aborted) {
    return failure(0, "aborted", "client_aborted", "The request was cancelled.");
  }

  const headers = new Headers(init.headers);
  if (includeSession) {
    headers.set("X-Demo-Session-Id", getDemoSessionId());
  }
  if (typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  headers.set("Accept", "application/json");

  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const forwardAbort = () => controller.abort();
  signal?.addEventListener("abort", forwardAbort, { once: true });

  try {
    let response: Response;
    try {
      response = await fetch(`${apiBaseUrl()}${path}`, { ...init, headers, signal: controller.signal });
    } catch {
      return interrupted(timedOut, signal);
    }

    const requestId = response.headers.get("X-Request-ID");
    const retryAfterSeconds = parseRetryAfter(response.headers.get("Retry-After"));
    const location = response.headers.get("Location");

    let parsed: unknown = null;
    try {
      parsed = await response.json();
    } catch {
      if (controller.signal.aborted) return interrupted(timedOut, signal);
      parsed = null;
    }

    if (response.ok && parsed !== null) {
      return { ok: true, status: response.status, data: parsed as T, location, requestId };
    }

    if (parsed && typeof parsed === "object" && "error" in parsed && parsed.error && typeof parsed.error === "object") {
      const envelope = (parsed as ApiErrorBody).error;
      return {
        ok: false,
        status: response.status,
        kind: classifyStatus(response.status, true),
        retryAfterSeconds,
        error: {
          code: envelope.code ?? "unknown_error",
          message: envelope.message ?? "Request failed.",
          details: envelope.details ?? null,
          request_id: envelope.request_id ?? requestId ?? "unknown",
        },
      };
    }

    const kind = response.ok ? "unexpected" : classifyStatus(response.status, false);
    return failure(
      response.status,
      kind,
      response.status === 413 ? "payload_too_large" : "unexpected_response",
      "The server returned an unexpected response.",
      retryAfterSeconds,
      requestId ?? "unknown",
    );
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", forwardAbort);
  }
}

function interrupted(timedOut: boolean, signal: AbortSignal | undefined): ApiResult<never> {
  if (timedOut) {
    return failure(0, "timeout", "client_timeout", "The request took too long and was cancelled.");
  }
  if (signal?.aborted) {
    return failure(0, "aborted", "client_aborted", "The request was cancelled.");
  }
  return failure(
    0,
    "network",
    "network_error",
    "Could not reach the Kavach API. Check that the backend server is running.",
    null,
    "client-network",
  );
}

export const getMerchants = (signal?: AbortSignal) =>
  requestApi<MerchantDirectory>("/demo/merchants", { method: "GET" }, { includeSession: false, signal });

export const getDemoProfiles = (signal?: AbortSignal) =>
  requestApi<ProfileDirectoryResponse>("/demo/profiles", { method: "GET" }, { includeSession: false, signal });

export const assessPaymentAnomaly = (body: PaymentAnomalyRequest, signal?: AbortSignal) =>
  requestApi<PaymentAnomalyResponse>(
    "/payments/anomaly",
    { method: "POST", body: JSON.stringify(body) },
    { signal },
  );

export const checkRecipientImpersonation = (body: ImpersonationCheckRequest, signal?: AbortSignal) =>
  requestApi<ImpersonationCheckResponse>(
    "/payments/impersonation-check",
    { method: "POST", body: JSON.stringify(body) },
    { signal },
  );

export const checkPaymentIntent = (body: IntentCheckRequest, signal?: AbortSignal) =>
  requestApi<IntentCheckResponse>(
    "/payments/intent-check",
    { method: "POST", body: JSON.stringify(body) },
    { signal },
  );

export const analyseText = (text: string, signal?: AbortSignal, language: Language = "en") =>
  requestApi<AnalysisResponse>(
    "/analysis/text",
    { method: "POST", body: JSON.stringify({ text, language }) },
    { timeoutMs: TIMEOUT_AI_MS, signal },
  );

export const matchSemanticPatterns = (text: string, signal?: AbortSignal) =>
  requestApi<SemanticMatchResponse>(
    "/analysis/semantic-match",
    { method: "POST", body: JSON.stringify({ text }) },
    { signal },
  );

export const analyseImage = (file: File, signal?: AbortSignal, language: Language = "en") => {
  const form = new FormData();
  form.append("file", file);
  const path = language === "hi" ? "/analysis/image?language=hi" : "/analysis/image";
  return requestApi<AnalysisResponse>(
    path,
    { method: "POST", body: form },
    { timeoutMs: TIMEOUT_AI_MS, signal },
  );
};

export const getAnalysis = (analysisId: string, signal?: AbortSignal) =>
  requestApi<AnalysisResponse>(`/analysis/${analysisId}`, { method: "GET" }, { signal });

export const confirmAmount = (analysisId: string, body: ConfirmationRequest, signal?: AbortSignal) =>
  requestApi<ConfirmationResponse>(
    `/analysis/${analysisId}/confirm`,
    { method: "POST", body: JSON.stringify(body) },
    { signal },
  );

export const assessPayment = (body: AssessmentRequest, signal?: AbortSignal) =>
  requestApi<AssessmentResponse>(
    "/payments/assess",
    { method: "POST", body: JSON.stringify(body) },
    { signal },
  );

export const getAssessment = (assessmentId: string, signal?: AbortSignal) =>
  requestApi<AssessmentResponse>(`/payments/assessments/${assessmentId}`, { method: "GET" }, { signal });

// ---- Phase 3: protect and resolve -------------------------------------------------------------------
// None of these is ever retried automatically. The protection plan is stateless and never calls AI, so it uses the
// quick timeout. Creating, changing and drafting change stored records: after a timeout their outcome is unknown and
// the caller must read the incident back (GET) instead of repeating them. Only the draft may call an AI model.

/** POST /protection/plan. Stores nothing, never calls AI. */
export const getProtectionPlan = (body: PlanRequest, signal?: AbortSignal) =>
  requestApi<ProtectionPlan>("/protection/plan", { method: "POST", body: JSON.stringify(body) }, { signal });

/** POST /incidents. Not idempotent: never repeat after an unknown outcome. */
export const createIncident = (body: CreateIncidentRequest, signal?: AbortSignal) =>
  requestApi<IncidentResponse>("/incidents", { method: "POST", body: JSON.stringify(body) }, { signal });

/** GET /incidents/{id}. Safe to repeat. A missing, expired or other session's incident is the same 404. */
export const getIncident = (incidentId: string, signal?: AbortSignal) =>
  requestApi<IncidentResponse>(`/incidents/${encodeURIComponent(incidentId)}`, { method: "GET" }, { signal });

/** PATCH /incidents/{id}. update_facts replaces the complete set of facts. */
export const patchIncident = (incidentId: string, body: PatchRequest, signal?: AbortSignal) =>
  requestApi<IncidentResponse>(
    `/incidents/${encodeURIComponent(incidentId)}`,
    { method: "PATCH", body: JSON.stringify(body) },
    { signal },
  );

/**
 * POST /incidents/{id}/draft. Sent only when the customer presses a draft button, never repeated automatically.
 * An "ai" draft may reach an AI provider, so it gets the long timeout.
 */
export const draftIncident = (incidentId: string, body: DraftRequest, signal?: AbortSignal) =>
  requestApi<IncidentResponse>(
    `/incidents/${encodeURIComponent(incidentId)}/draft`,
    { method: "POST", body: JSON.stringify(body) },
    { timeoutMs: body.mode === "ai" ? TIMEOUT_AI_MS : TIMEOUT_QUICK_MS, signal },
  );

/**
 * GET /api/v1/health/ready. The backend answers 503 with the same readiness body when it is not ready, so that
 * body is returned as data for both statuses. Returns null when the backend cannot be reached or answers
 * with anything else. One call is one attempt. Repeats are bounded and scheduled only by `readiness.ts`
 * (when the app opens, on "Try again", and after a connection failure), never on an open-ended timer.
 */
export async function getReadiness(signal?: AbortSignal): Promise<ReadinessResponse | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_QUICK_MS);
  const forwardAbort = () => controller.abort();
  signal?.addEventListener("abort", forwardAbort, { once: true });
  try {
    const response = await fetch(`${apiBaseUrl()}/health/ready`, {
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    const body: unknown = await response.json();
    if (
      body &&
      typeof body === "object" &&
      "status" in body &&
      "modes" in body &&
      (response.status === 200 || response.status === 503)
    ) {
      return body as ReadinessResponse;
    }
    return null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", forwardAbort);
  }
}
