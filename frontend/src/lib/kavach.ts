import type {
  AnalysisResponse,
  ApiErrorBody,
  AssessmentRequest,
  AssessmentResponse,
  ConfirmationRequest,
  ConfirmationResponse,
  MerchantDirectory,
} from "./types";

const SESSION_KEY = "kavach-demo-session";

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
      retryAfterSeconds: number | null;
      error: ApiErrorBody["error"];
    };

function parseRetryAfter(headerValue: string | null): number | null {
  if (!headerValue) return null;
  const seconds = Number.parseInt(headerValue, 10);
  return Number.isFinite(seconds) && seconds > 0 ? seconds : null;
}

async function requestApi<T>(
  path: string,
  init: RequestInit = {},
  options: { includeSession?: boolean } = { includeSession: true },
): Promise<ApiResult<T>> {
  const headers = new Headers(init.headers);
  if (options.includeSession !== false) {
    headers.set("X-Demo-Session-Id", getDemoSessionId());
  }
  if (typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  headers.set("Accept", "application/json");

  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl()}${path}`, {
      ...init,
      headers,
    });
  } catch {
    return {
      ok: false,
      status: 0,
      retryAfterSeconds: null,
      error: {
        code: "network_error",
        message: "Could not reach the local Kavach API. Check that the backend server is running.",
        details: null,
        request_id: "client-network",
      },
    };
  }

  const requestId = response.headers.get("X-Request-ID");
  const retryAfterSeconds = parseRetryAfter(response.headers.get("Retry-After"));
  const location = response.headers.get("Location");

  let parsed: unknown = null;
  try {
    parsed = await response.json();
  } catch {
    parsed = null;
  }

  if (response.ok && parsed !== null) {
    return {
      ok: true,
      status: response.status,
      data: parsed as T,
      location,
      requestId,
    };
  }

  if (
    parsed &&
    typeof parsed === "object" &&
    "error" in parsed &&
    parsed.error &&
    typeof parsed.error === "object"
  ) {
    const errObj = (parsed as ApiErrorBody).error;
    return {
      ok: false,
      status: response.status,
      retryAfterSeconds,
      error: {
        code: errObj.code ?? "unknown_error",
        message: errObj.message ?? "Request failed.",
        details: errObj.details ?? null,
        request_id: errObj.request_id ?? requestId ?? "unknown",
      },
    };
  }

  return {
    ok: false,
    status: response.status,
    retryAfterSeconds,
    error: {
      code: response.status === 413 ? "payload_too_large" : "unexpected_response",
      message: "The server returned an unexpected response.",
      details: null,
      request_id: requestId ?? "unknown",
    },
  };
}

export const getMerchants = () =>
  requestApi<MerchantDirectory>("/demo/merchants", { method: "GET" }, { includeSession: false });

export const analyseText = (text: string) =>
  requestApi<AnalysisResponse>("/analysis/text", {
    method: "POST",
    body: JSON.stringify({ text }),
  });

export const analyseImage = (file: File) => {
  const form = new FormData();
  form.append("file", file);
  return requestApi<AnalysisResponse>("/analysis/image", {
    method: "POST",
    body: form,
  });
};

export const getAnalysis = (analysisId: string) =>
  requestApi<AnalysisResponse>(`/analysis/${analysisId}`, {
    method: "GET",
  });

export const confirmAmount = (analysisId: string, body: ConfirmationRequest) =>
  requestApi<ConfirmationResponse>(`/analysis/${analysisId}/confirm`, {
    method: "POST",
    body: JSON.stringify(body),
  });

export const assessPayment = (body: AssessmentRequest) =>
  requestApi<AssessmentResponse>("/payments/assess", {
    method: "POST",
    body: JSON.stringify(body),
  });

export const getAssessment = (assessmentId: string) =>
  requestApi<AssessmentResponse>(`/payments/assessments/${assessmentId}`, {
    method: "GET",
  });
