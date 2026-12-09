import type {
  AIQueryResponse,
  ApiErrorPayload,
  KpisResponse,
  LoginResponse,
  MeResponse,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");

export class ApiRequestError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  token?: string
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const text = await res.text();
  let parsed: Record<string, unknown> = {};
  if (text) {
    try {
      parsed = JSON.parse(text) as Record<string, unknown>;
    } catch {
      parsed = { detail: text };
    }
  }

  if (!res.ok) {
    const detail =
      typeof parsed.detail === "string"
        ? parsed.detail
        : `HTTP ${res.status} ${res.statusText}`;
    throw new ApiRequestError(res.status, detail);
  }

  return parsed as unknown as T;
}

export function login(email: string, password: string): Promise<LoginResponse> {
  return requestJson<LoginResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function fetchMe(token: string): Promise<MeResponse> {
  return requestJson<MeResponse>("/api/me", {}, token);
}

export function fetchKpis(token: string): Promise<KpisResponse> {
  return requestJson<KpisResponse>("/api/kpis", {}, token);
}

export function fetchTableEndpoint(
  endpoint: string,
  token: string
): Promise<{ items: Record<string, unknown>[] }> {
  return requestJson<{ items: Record<string, unknown>[] }>(endpoint, {}, token);
}

export function queryCopilot(
  question: string,
  token: string
): Promise<AIQueryResponse> {
  return requestJson<AIQueryResponse>(
    "/api/ai/query",
    {
      method: "POST",
      body: JSON.stringify({ question }),
    },
    token
  );
}

export function toApiErrorPayload(err: unknown): ApiErrorPayload {
  if (err instanceof ApiRequestError) {
    return { status: err.status, detail: err.detail };
  }
  return {
    status: 0,
    detail: err instanceof Error ? err.message : "Network or unexpected error",
  };
}
