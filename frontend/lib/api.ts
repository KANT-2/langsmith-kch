import type { Case, Draft, OutboxItem, Pass, Record as ProcessingRecord } from "./types.ts";

export const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export type Failure = { error?: string; detail?: unknown; draft?: Draft; new_case_id?: string | null;
  new_draft_id?: string | null; missing_info?: string[]; retry_after_s?: number; words?: string[] };
export class ApiError extends Error {
  status: number;
  data: Failure;
  constructor(status: number, data: Failure) {
    super(`API ${status}`);
    this.status = status;
    this.data = data;
  }
}
// Only share session creation, never a caller's abort signal or a write.
let session: Promise<void> | undefined;
async function startSession() {
  const res = await fetch(`${API_BASE}/api/session`, {
    method: "POST", credentials: "include", cache: "no-store", signal: AbortSignal.timeout(15000),
  });
  if (!res.ok) throw new ApiError(res.status, {});
}
export function ensureSession() {
  return session ??= startSession().catch((error) => { session = undefined; throw error; });
}
export async function deleteSession() {
  if (session) await session;
  const res = await fetch(`${API_BASE}/api/session`, {
    method: "DELETE", credentials: "include", cache: "no-store", signal: AbortSignal.timeout(15000),
  });
  if (!res.ok) throw new ApiError(res.status, {});
  session = undefined;
}
export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  await ensureSession();
  init.signal?.throwIfAborted();
  const response = await fetch(`${API_BASE}${path}`, { ...init, credentials: "include", cache: "no-store",
    headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers } });
  if (response.status === 401) {
    session = undefined;
    // Old drafts must not be replayed into a new session.
    if (typeof window !== "undefined") window.dispatchEvent(new Event("session-expired"));
    throw new ApiError(401, {});
  }
  const data = await response.json();
  if (!response.ok) throw new ApiError(response.status, data);
  return data as T;
}
export async function getCase(id: string, signal?: AbortSignal): Promise<Case | null> {
  const result = await request<Case | { status: "running" }>(`/api/cases/${encodeURIComponent(id)}`, { signal });
  return "status" in result && result.status === "running" ? null : result as Case;
}
export const api = {
  passes: (signal?: AbortSignal) => request<Pass[]>("/api/passes", { signal }),
  records: (signal?: AbortSignal) => request<ProcessingRecord[]>("/api/records", { signal }),
  outbox: (signal?: AbortSignal) => request<OutboxItem[]>("/api/outbox", { signal }),
  drafts: (id: string, signal?: AbortSignal) => request<Draft[]>(`/api/cases/${encodeURIComponent(id)}/drafts`, { signal }),
  draft: (id: string) => request<Draft>(`/api/drafts/${encodeURIComponent(id)}`),
  notice: (pass_id: string, body: string, corrects_notice_id?: string) =>
    request<{ case_id: string; notice_id: string }>("/api/notices", { method: "POST",
      body: JSON.stringify({ pass_id, body, channel: "manual", ...(corrects_notice_id ? { corrects_notice_id } : {}) }) }),
  edit: (id: string, body: string) => request<Draft>(`/api/drafts/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify({ body }) }),
  act: (id: string, action: "approve" | "reject") => request<Draft>(`/api/drafts/${encodeURIComponent(id)}/${action}`, { method: "POST" }),
};
export function errorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.";
  if (error.status === 401) return "세션이 끝났어요. 홈에서 다시 시작해 주세요.";
  if (error.status === 429 || error.status === 503) return "지금은 새로 시작하기 어려워요. 잠시 후 다시 시도해 주세요.";
  const messages: { [key: string]: string } = {
    invalid_body: "요청서 본문을 1~5,000자로 입력해 주세요.",
    stale: "공지나 요청서가 바뀌었어요. 최신 내용을 확인해 주세요.",
    busy: "새 공지를 확인하고 있어요. 잠시 후 다시 시도해 주세요.",
    incomplete: "확인할 자료가 남아 있어 저장할 수 없어요.",
    rejected: "이미 거절한 요청서예요.", already_sent: "이미 모의 발송함에 저장된 요청서예요.",
    not_editable: "이 요청서는 수정할 수 없어요.", banned_words: "요청서 문구를 다시 확인해 주세요.",
  };
  if (error.data.error && messages[error.data.error]) return messages[error.data.error];
  return error.status === 404 ? "요청한 자료를 찾지 못했어요." : "자료를 불러오지 못했어요. 다시 시도해 주세요.";
}
