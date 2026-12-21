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
// v1.5 화면용 (알림함 G3 · 빌려준 돈 S10–S15 · 이름 O1). 응답 모양은 backend/app/api 의 각 파일 그대로.
export type Notification = { notification_id: string; code: string; kind: "action" | "confirm"; title: string; body: string;
  target: { type: "case"; case_id: string; pass_id: string } | { type: "loan"; loan_id: string; case_id: string }; created_at: string; read: boolean };
export type Loan = { loan_id: string; role: "lender" | "borrower"; counterparty_ref: string; principal: number | null; due_on: string | null;
  interest: { kind: string; annual_rate_pct: number | null; basis_ref: string | null }; funded_status: string; terms_version: number;
  repayment_version: number; status: string; repayments: { repayment_id: string; amount: number; on: string; evidence_ref: string; status?: string }[] };
export type LoanCase = { case: { case_id: string; decision: "ACTION" | "HOLD" | "SILENT"; reasons: string[]; summary: string; checklist: string[]; created_at: string }; meta: { kind: string; invalidated: boolean } };
export type LoanView = { loan: Loan; balance: number | null; repayment_snapshot: { version: number; hash: string };
  preference: { reminder: "d3" | "d0" | "off" | null; tone: string | null; version: number }; cases?: LoanCase[] };
export type Profile = { display_name: string | null; profile_version: number };
export const v15 = {
  cases: (signal?: AbortSignal) => request<Case[]>("/api/cases", { signal }),
  notifications: (signal?: AbortSignal) => request<{ items: Notification[]; unread: number }>("/api/notifications", { signal }),
  read: (id: string) => request<{ read: boolean }>(`/api/notifications/${encodeURIComponent(id)}/read`, { method: "POST" }),
  loans: (signal?: AbortSignal) => request<LoanView[]>("/api/loans", { signal }),
  loan: (id: string, signal?: AbortSignal) => request<LoanView>(`/api/loans/${encodeURIComponent(id)}`, { signal }),
  createLoan: (body: { counterparty_ref: string; principal?: number; due_on?: string; interest_kind?: "none_explicit" | "agreed" | "unknown"; interest_basis?: string; funded?: boolean }) =>
    request<LoanView>("/api/loans", { method: "POST", body: JSON.stringify(body) }),
  repay: (id: string, body: { amount: number; on: string; evidence_ref: string }) =>
    request<LoanView>(`/api/loans/${encodeURIComponent(id)}/repayments`, { method: "POST", body: JSON.stringify(body) }),
  preference: (id: string, reminder: "d3" | "d0" | "off", tone?: "warm" | "plain" | "coordinating") =>
    request<LoanView["preference"]>(`/api/loans/${encodeURIComponent(id)}/preference`, { method: "PUT", body: JSON.stringify({ reminder, ...(tone ? { tone } : {}) }) }),
  profile: (signal?: AbortSignal) => request<Profile>("/api/profile", { signal }),
  saveProfile: (display_name: string | null, expected_version: number) =>
    request<Profile>("/api/profile", { method: "PATCH", body: JSON.stringify({ display_name, expected_version }) }),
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
    invalid_terms: "금액·날짜를 다시 확인해 주세요.", invalid_repayment: "받은 금액과 날짜, 증빙 위치를 확인해 주세요.",
    not_active: "진행 중인 약속에만 기록할 수 있어요.", invalid_name: "이름은 1~20자로 적어 주세요.",
  };
  if (error.data.error && messages[error.data.error]) return messages[error.data.error];
  return error.status === 404 ? "요청한 자료를 찾지 못했어요." : "자료를 불러오지 못했어요. 다시 시도해 주세요.";
}
