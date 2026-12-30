import type {
  DocumentUploadResponse,
  ResearchRunResponse,
  SessionResponse,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

type TokenProvider = () => Promise<string | null>;
type UnauthorizedHandler = () => void;

let tokenProvider: TokenProvider | null = null;
let unauthorizedHandler: UnauthorizedHandler | null = null;

export function setAuthTokenProvider(provider: TokenProvider | null): void {
  tokenProvider = provider;
}

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler;
}

function apiUrl(path: string): string {
  return API_BASE ? `${API_BASE}${path}` : path;
}

async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (tokenProvider && path.startsWith("/api/")) {
    const token = await tokenProvider();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }
  const res = await fetch(apiUrl(path), { ...init, headers });
  if (res.status === 401 && unauthorizedHandler) {
    unauthorizedHandler();
  }
  return res;
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // keep default detail
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export interface SessionListItem {
  session_id: string;
  created_at: string;
  updated_at: string;
  uploaded_document_count: number;
  research_status: string;
  latest_question: string;
  runs_count: number;
}

export async function listSessions(): Promise<SessionListItem[]> {
  const res = await apiFetch("/api/v1/sessions");
  return handleResponse<SessionListItem[]>(res);
}

export async function createSession(): Promise<SessionResponse> {
  const res = await apiFetch("/api/v1/sessions", { method: "POST" });
  return handleResponse<SessionResponse>(res);
}

export async function getSession(sessionId: string): Promise<SessionResponse> {
  const res = await apiFetch(
    `/api/v1/sessions/${encodeURIComponent(sessionId)}`
  );
  return handleResponse<SessionResponse>(res);
}

export interface SessionRunSummary {
  run_id: string;
  session_id: string;
  question: string;
  mode: string;
  status: string;
  documents_count: number;
  entries_count: number;
  total_tokens_used: number;
  created_at: string;
}

export async function getSessionResult(
  sessionId: string
): Promise<ResearchRunResponse | null> {
  const res = await apiFetch(
    `/api/v1/sessions/${encodeURIComponent(sessionId)}/result`
  );
  if (res.status === 404) {
    return null;
  }
  return handleResponse<ResearchRunResponse>(res);
}

export async function listSessionRuns(
  sessionId: string
): Promise<SessionRunSummary[]> {
  const res = await apiFetch(
    `/api/v1/sessions/${encodeURIComponent(sessionId)}/runs`
  );
  return handleResponse<SessionRunSummary[]>(res);
}

export async function getSessionRun(
  sessionId: string,
  runId: string
): Promise<ResearchRunResponse> {
  const res = await apiFetch(
    `/api/v1/sessions/${encodeURIComponent(sessionId)}/runs/${encodeURIComponent(runId)}`
  );
  return handleResponse<ResearchRunResponse>(res);
}

export async function uploadDocuments(
  sessionId: string,
  files: File[]
): Promise<DocumentUploadResponse> {
  const form = new FormData();
  form.append("session_id", sessionId);
  for (const file of files) {
    form.append("files", file);
  }
  const res = await apiFetch("/api/v1/documents/upload", {
    method: "POST",
    body: form,
  });
  return handleResponse<DocumentUploadResponse>(res);
}

export async function runResearch(
  sessionId: string,
  question: string,
  mode: "lightweight" | "full" = "lightweight",
  signal?: AbortSignal
): Promise<ResearchRunResponse> {
  const res = await apiFetch("/api/v1/research/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, question, mode }),
    signal,
  });
  return handleResponse<ResearchRunResponse>(res);
}

export async function cancelResearch(
  sessionId: string
): Promise<{ session_id: string; status: string; message?: string }> {
  const res = await apiFetch("/api/v1/research/cancel", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId }),
  });
  return handleResponse<{ session_id: string; status: string; message?: string }>(res);
}
