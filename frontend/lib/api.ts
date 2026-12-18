import type { Case, Draft, OutboxItem, Pass, Record as ProcessingRecord } from "./types.ts";
import type { AnswerIn, ConfirmIn, Outcome, ReceiptIn, RefundContext, RefundDetail, RefundView } from "./refunds.ts";
import { FixtureError, fixtureServer } from "./refund-fixtures.ts";
import { localBusinessName } from "./pass-names.ts";

export const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export type Failure = { error?: string; detail?: unknown; draft?: Draft; new_case_id?: string | null;
  new_draft_id?: string | null; missing_info?: string[]; retry_after_s?: number; words?: string[]; message?: string; terms_version?: number };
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
/** quiet401: 401이어도 "세션 끝남" 화면을 띄우지 않고 오류만 던집니다(읽기 재시도용). */
export async function request<T>(path: string, init: RequestInit = {}, opts: { quiet401?: boolean } = {}): Promise<T> {
  await ensureSession();
  init.signal?.throwIfAborted();
  const response = await fetch(`${API_BASE}${path}`, { ...init, credentials: "include", cache: "no-store",
    headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers } });
  if (response.status === 401) {
    session = undefined;
    // Old drafts must not be replayed into a new session.
    if (!opts.quiet401 && typeof window !== "undefined") window.dispatchEvent(new Event("session-expired"));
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
// 환불 후속 추적(S17). NEXT_PUBLIC_REFUND_SOURCE = "api"(서버만) | "fixture"(연습용 자료만) | 비움(자동).
// 자동이면 서버에 먼저 묻고, 서버가 꺼져 있거나 /api/refunds 경로가 아직 없을 때만 연습용 자료로 돕니다.
// 연습용 자료일 때는 화면에 그 사실을 표시합니다(refundSource()).
type RefundSource = "api" | "fixture";
const REFUND_ENV = process.env.NEXT_PUBLIC_REFUND_SOURCE;
let refundMode: RefundSource | undefined = REFUND_ENV === "api" || REFUND_ENV === "fixture" ? REFUND_ENV : undefined;
export const refundSource = () => refundMode;
/** 경로 자체가 없는 404·405(FastAPI 기본 응답)나 연결 실패만 "서버에 환불 기능이 없음"으로 봅니다. */
function routeMissing(error: unknown) {
  if (!(error instanceof ApiError)) return !(error instanceof DOMException && error.name === "AbortError");
  return (error.status === 404 || error.status === 405) && !error.data.error && typeof error.data.detail === "string";
}
async function refundCall<T>(viaApi: () => Promise<T>, viaFixture: () => T, signal?: AbortSignal): Promise<T> {
  if (refundMode !== "fixture") {
    try {
      const result = await viaApi();
      refundMode = "api";
      return result;
    } catch (error) {
      if (refundMode === "api" || !routeMissing(error)) throw error;
      refundMode = "fixture";
    }
  }
  signal?.throwIfAborted();
  try {
    return viaFixture();
  } catch (error) {
    if (error instanceof FixtureError) throw new ApiError(error.status, { error: error.code });
    throw error;
  }
}
const refundPath = (id: string, action?: string) => `/api/refunds/${encodeURIComponent(id)}${action ? `/${action}` : ""}`;
/** 읽기는 401이면 세션을 새로 받아 한 번 더 묻습니다. 쓰기는 다시 보내지 않습니다(새 세션에는 그 약속이 없어요). */
async function read<T>(path: string, signal?: AbortSignal): Promise<T> {
  try {
    return await request<T>(path, { signal }, { quiet401: true });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return request<T>(path, { signal });
    throw error;
  }
}
/** 버튼 한 번 = Idempotency-Key 하나. 같은 제출을 다시 보낼 때는 화면이 같은 키를 넘깁니다. */
const write = <T,>(path: string, body: unknown, key: string) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": key } });

export const refundApi = {
  list: (signal?: AbortSignal) => refundCall(() => read<RefundView[]>("/api/refunds", signal), fixtureServer.list, signal),
  get: (id: string, signal?: AbortSignal) => refundCall(() => read<RefundDetail>(refundPath(id), signal), () => fixtureServer.get(id), signal),
  confirm: (id: string, body: ConfirmIn, key: string) => refundCall(() => write<RefundView>(refundPath(id, "confirm"), body, key), () => fixtureServer.confirm(id, body)),
  answer: (id: string, body: AnswerIn, key: string) => refundCall(() => write<Outcome>(refundPath(id, "answer"), body, key), () => fixtureServer.answer(id, body)),
  receipt: (id: string, body: ReceiptIn, key: string) => refundCall(() => write<Outcome>(refundPath(id, "receipts"), body, key), () => fixtureServer.receipts(id, body)),
  /** 서버가 주지 않는 화면 정보: 업체 이름(이용권 자료)과 요청서 준비일(사건의 요청서). 못 가져오면 비워 둡니다. */
  async context(view: RefundView, signal?: AbortSignal): Promise<RefundContext> {
    if (refundMode === "fixture") {
      try { return fixtureServer.context(view.refund.refund_id); } catch { return {}; }
    }
    const [passes, drafts] = await Promise.all([
      api.passes(signal).catch(() => [] as Pass[]),
      api.drafts(view.refund.origin_case_id, signal).catch(() => [] as Draft[]),
    ]);
    const pass = passes.find((p) => p.pass_id === view.refund.pass_id);
    const first = drafts.map((d) => d.created_at).sort()[0];
    return {
      business_name: pass ? [pass.business.name, pass.business.branch].filter(Boolean).join(" ") : localBusinessName(view.refund.pass_id),
      request_drafted_on: first ?? null,
    };
  },
};
/** 환불 화면 오류 문구. 서버가 준 message가 있으면 그대로 씁니다. */
export function refundErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.data.error === "stale_terms") return "다른 화면에서 조건이 먼저 바뀌었어요. 최신 내용을 다시 불러왔어요.";
    if (error.status === 404) return "환불 진행을 찾지 못했어요. 홈에서 다시 열어 주세요.";
    if (error.status !== 401 && error.data.message) return error.data.message;
  }
  return errorMessage(error);
}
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
    due_required: "업체가 안내한 날짜를 입력해 주세요.", invalid_receipt: "받은 금액과 날짜를 다시 확인해 주세요.",
  };
  if (error.data.error && messages[error.data.error]) return messages[error.data.error];
  return error.status === 404 ? "요청한 자료를 찾지 못했어요." : "자료를 불러오지 못했어요. 다시 시도해 주세요.";
}
