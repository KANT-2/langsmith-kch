import type { Case, Draft, OutboxItem, Pass, Record as ProcessingRecord } from "./types.ts";

export const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export type Failure = { error?: string; detail?: unknown; current_version?: number; latest?: unknown; draft?: Draft; new_case_id?: string | null;
  new_draft_id?: string | null; missing_info?: string[]; retry_after_s?: number; words?: string[]; info_issues?: string[] };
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
  // multipart(FormData)는 브라우저가 경계값을 붙이도록 Content-Type을 비워 둬요.
  const json = typeof init.body === "string";
  const response = await fetch(`${API_BASE}${path}`, { ...init, credentials: "include", cache: "no-store",
    headers: { ...(json ? { "Content-Type": "application/json" } : {}), ...init.headers } });
  if (response.status === 401) {
    session = undefined;
    // Old drafts must not be replayed into a new session.
    if (typeof window !== "undefined") window.dispatchEvent(new Event("session-expired"));
    throw new ApiError(401, {});
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => ({}));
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
  // source_trust를 비우면 서버가 커뮤니티 출처로 보고 HOLD(missing_notice_source)로 둔다.
  notice: (pass_id: string, body: string, corrects_notice_id?: string, source_trust?: "official" | "sms" | "community") =>
    request<{ case_id: string; notice_id: string }>("/api/notices", { method: "POST",
      body: JSON.stringify({ pass_id, body, channel: "manual", ...(source_trust ? { source_trust } : {}), ...(corrects_notice_id ? { corrects_notice_id } : {}) }) }),
  edit: (id: string, body: string) => request<Draft>(`/api/drafts/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify({ body }) }),
  act: (id: string, action: "approve" | "reject") => request<Draft>(`/api/drafts/${encodeURIComponent(id)}/${action}`, { method: "POST" }),
};
// v1.5 화면용 (알림함 G3 · 빌려준 돈 S10–S15 · 이름 O1). 응답 모양은 backend/app/api 의 각 파일 그대로.
export type Notification = { notification_id: string; code: string; kind: "action" | "confirm" | "info"; title: string; body: string;
  target: NotificationTarget; created_at: string; read: boolean };
export type NotificationTarget = { type: "case"; case_id: string; pass_id: string } | { type: "loan"; loan_id: string; case_id: string }
  | { type: "refund"; case_id: string; pass_id: string; expected_refund_on?: string } | { type: "pass"; pass_id: string } | { type: string; [key: string]: unknown };
export type Loan = { loan_id: string; role: "lender" | "borrower"; counterparty_ref: string; principal: number | null; due_on: string | null;
  interest: { kind: string; annual_rate_pct: number | null; basis_ref: string | null }; funded_status: string; terms_version: number;
  repayment_version: number; status: string; repayments: { repayment_id: string; amount: number; on: string; evidence_ref: string; status?: string }[] };
export type LoanCase = { case: { case_id: string; decision: "ACTION" | "HOLD" | "SILENT"; reasons: string[]; summary: string; checklist: string[]; created_at: string; artifact_ids?: string[] }; meta: { kind: string; invalidated: boolean; event_id?: string; recommendation?: string | null; extracted?: { intent: string; proposed_due_on?: string } } };
export type LoanArtifact = { artifact_id: string; case_id: string; kind: string; title: string; body: string; status: string; version: number };
export type LoanView = { loan: Loan; balance: number | null; repayment_snapshot: { version: number; hash: string };
  preference: { reminder: "d3" | "d0" | "off" | null; tone: string | null; goal?: "deadline_matters" | "flexible" | null; version: number }; cases?: LoanCase[] };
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
  // expected_version: 화면이 읽은 선호 버전. 그새 다른 화면이 바꿨으면 409 version_conflict (UI-02)
  preference: (id: string, reminder: "d3" | "d0" | "off", tone?: string | null, expected_version?: number) =>
    request<LoanView["preference"]>(`/api/loans/${encodeURIComponent(id)}/preference`, { method: "PUT", body: JSON.stringify({ reminder, ...(tone ? { tone } : {}), ...(expected_version !== undefined ? { expected_version } : {}) }) }),
  loanMessage: (id: string, text: string, corrects_event_id?: string) =>
    request<LoanCase>(`/api/loans/${encodeURIComponent(id)}/messages`, { method: "POST", body: JSON.stringify({ text, occurred_at: new Date().toISOString(), ...(corrects_event_id ? { corrects_event_id } : {}) }) }),
  // tone을 빼고 보내면 서버가 말투를 지운다 — 화면은 지금 말투를 같이 보낸다
  loanGoal: (id: string, reminder: "d3" | "d0" | "off" | null, goal: "deadline_matters" | "flexible" | null, expected_version?: number, tone?: string | null) =>
    request<LoanView["preference"]>(`/api/loans/${encodeURIComponent(id)}/preference`, { method: "PUT", body: JSON.stringify({ reminder, goal, ...(tone ? { tone } : {}), ...(expected_version !== undefined ? { expected_version } : {}) }) }),
  loanArtifact: (id: string, signal?: AbortSignal) => request<LoanArtifact>(`/api/loan-artifacts/${encodeURIComponent(id)}`, { signal }),
  loanArtifactAct: (id: string, act: "approve" | "decline") => request<unknown>(`/api/loan-artifacts/${encodeURIComponent(id)}/${act}`, { method: "POST" }),
  profile: (signal?: AbortSignal) => request<Profile>("/api/profile", { signal }),
  saveProfile: (display_name: string | null, expected_version: number) =>
    request<Profile>("/api/profile", { method: "PATCH", body: JSON.stringify({ display_name, expected_version }) }),
};
export function errorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.";
  if (error.status === 401) return "세션이 끝났어요. 홈에서 다시 시작해 주세요.";
  if (error.status === 403) return "이 자료를 볼 권한이 없어요. 홈에서 다시 시작해 주세요.";
  const messages: { [key: string]: string } = {
    invalid_body: "요청서 본문을 1~5,000자로 입력해 주세요.",
    stale: "공지나 요청서가 바뀌었어요. 최신 내용을 확인해 주세요.",
    busy: "새 공지를 확인하고 있어요. 잠시 후 다시 시도해 주세요.",
    incomplete: "확인할 자료가 남아 있어 저장할 수 없어요.",
    rejected: "이미 거절한 요청서예요.", already_sent: "이미 모의 발송함에 저장된 요청서예요.",
    not_editable: "이 요청서는 수정할 수 없어요.", banned_words: "요청서 문구를 다시 확인해 주세요.",
    invalid_terms: "금액·날짜를 다시 확인해 주세요.", invalid_repayment: "받은 금액과 날짜, 증빙 위치를 확인해 주세요.",
    not_active: "진행 중인 약속에만 기록할 수 있어요.", invalid_name: "이름은 1~20자로 적어 주세요.",
    // v1.5 Wave 1~4 화면 (기억·설정·환불 확인·등록·대화)
    invalid_quiet_hours: "조용한 시간을 확인해 주세요. 시작과 끝은 같을 수 없어요.",
    invalid_daily_limit: "하루 알림 수는 0~10 사이로 골라 주세요.",
    invalid_memory: "기억 내용을 다시 확인해 주세요.", invalid_until: "미룰 시각을 다시 골라 주세요.",
    not_refund_case: "요청서를 준비한 사건에만 환불 예정일을 적을 수 있어요.",
    already_resolved: "이미 다 받았다고 기록한 약속이에요.", superseded: "정정 공지로 새 사건이 생겼어요. 최신 사건에서 확인해 주세요.",
    already_answered: "이미 답한 확인이에요.", invalid_route: "이 사건에 없는 요청 경로예요.",
    not_due: "아직 예정일이 지나지 않았어요. 예정일이 지나면 여쭤볼게요.", no_refund_plan: "환불 예정일을 먼저 적어 주세요.",
    invalid_amount: "받은 금액이 남은 금액보다 클 수 없어요.", no_sent_draft: "모의 발송함에 저장한 요청서가 없어요.",
    pending_draft: "다시 준비한 요청서가 이미 있어요. 사건 화면에서 확인해 주세요.",
    pass_exists: "같은 이용권이 이미 있어요.", invalid_pass: "이용권 정보를 다시 확인해 주세요.",
    missing_fields: "비어 있거나 잘못된 항목을 채워 주세요.", invalid_usage: "사용 횟수를 다시 확인해 주세요.",
    empty_file: "빈 파일이에요. 다른 파일을 골라 주세요.", file_too_large: "파일이 너무 커요. 10MB 이하로 골라 주세요.",
    unsupported_file_type: "JPG·PNG·WEBP·PDF 파일만 읽을 수 있어요.",
    invalid_message: "메시지를 1~2,000자로 적어 주세요.",
    request_budget_exceeded: "이번 시간에 대화를 많이 했어요. 잠시 쉬었다가 다시 물어봐 주세요.",
    token_budget_exceeded: "이번 시간에 대화를 많이 했어요. 잠시 쉬었다가 다시 물어봐 주세요.",
    tts_failed: "음성을 만들지 못했어요. 글로 된 브리핑을 먼저 읽어 주세요.", audio_disabled: "지금은 음성을 만들 수 없어요.",
    stt_failed: "음성을 글자로 바꾸지 못했어요. 다시 말하거나 글로 입력해 주세요.",
    voice_not_configured: "음성 기능이 아직 설정되지 않았어요. 글로 입력해 주세요.",
    voice_budget_exceeded: "음성은 한 시간에 정해진 횟수까지만 쓸 수 있어요. 잠시 뒤 다시 해 주세요.",
    version_conflict: "다른 화면에서 설정이 먼저 바뀌었어요. 새로 고친 뒤 다시 골라 주세요.",
    not_connected: "연결 안 된 서비스예요.", unknown_provider: "모르는 연결 서비스예요.",
  };
  if (error.data.error && messages[error.data.error]) return messages[error.data.error];
  if (error.status === 429 || error.status === 503) return "지금은 새로 시작하기 어려워요. 잠시 후 다시 시도해 주세요.";
  if (error.status === 422) return "입력한 값을 다시 확인해 주세요.";
  return error.status === 404 ? "요청한 자료를 찾지 못했어요." : "자료를 불러오지 못했어요. 다시 시도해 주세요.";
}

// ── v1.5 남은 화면 (기억 M1·M2 · 알림 설정 G1 · H9 환불 확인 · 등록 A2 · 대화 V3 · 계정 · 주간 브리핑) ──
// 응답 모양은 backend/app/api/{memory,personal,notifications,refunds,passes,voice,auth,connectors,briefings}.py 그대로.
export type Memory = { memory_id: string; tier: "M1" | "M2"; scope: "global" | "pass"; pass_id: string | null; kind: string; content: string;
  confirmed_at: string | null; created_at: string; updated_at: string; source: string | null; active_for_judgment: boolean };
export type MemoryInput = { scope: "global" | "pass"; pass_id?: string; kind: string; content: string; confirmed?: boolean };
export type Tone = "warm" | "plain" | "coordinating";
export type QuietHours = { enabled: boolean; start: string; end: string };
export type PersonalProfile = { profile_version: number; display_name: string | null; default_tone: Tone | null;
  quiet_hours: QuietHours; daily_notification_limit: number; updated_at: string };
export type ProfilePatch = { display_name?: string | null; default_tone?: Tone | null; quiet_hours?: QuietHours; daily_notification_limit?: number };
export type NotificationSettings = { quiet_hours: QuietHours; daily_notification_limit: number; profile_version: number;
  effective: { quiet_hours: QuietHours; daily_notification_limit: number; overrides: { [id: string]: { source: string } } } };
export type Snooze = { notification_id: string; reason: string; defer_until: string; queued: boolean; duplicate: boolean };
export type RefundStatus = "waiting" | "received" | "partial" | "not_received" | "later" | "superseded";
export type RefundStep = { step: number; kind: string; code: string; title: string; detail: string; action: string; available: boolean };
export type RefundHistory = { response: "received" | "partial" | "not_received" | "later"; at: string; expected_refund_on: string | null;
  // 회차별: 이 응답에서 받은 금액 / 이 응답 뒤 남은 금액 / 이 응답까지 받은 누적 금액
  received_amount: number | null; remaining_amount: number | null; received_total?: number | null; snooze_until: string | null };
export type RefundCheck = { case_id: string; pass_id: string; expected_refund_on: string; route: string; status: RefundStatus;
  checked_event_id: string | null; checked_at: string | null; responded_at: string | null; next_steps: string[]; next_steps_detail: RefundStep[];
  installment_dispute: { months: number; paid_count: number; remaining_count: number; remaining_amount: number | null; next_billing_on: string | null } | null;
  // #68 계약: expected_refund_amount=최초 예상액(새 예정일에도 유지) · received_amount=누적 수령액 · remaining_amount=최초−누적
  expected_refund_amount: number | null; received_amount: number | null; remaining_amount: number | null; snooze_until: string | null; history: RefundHistory[] };
export type RefundReply = "received" | "partial" | "not_received" | "later";
export type PassDraft = { business?: { name?: string; branch?: string | null }; contract?: { product_name?: string; total_sessions?: number | null; price?: number | null; signed_on?: string; expires_on?: string | null };
  payment?: { method?: Pass["payment"]["method"]; amount?: number; paid_on?: string; installment?: { months: number; paid_count: number; next_billing_on?: string | null } | null }; usage?: { used_sessions?: number | null } };
export type Intake = { intake_id: string; status: string; filename: string; parser: string; draft: PassDraft; missing_fields: string[]; warnings: string[]; text_preview: string };
export type PendingConfirmation = { confirmation_id: string; action: string; summary: string; requires_confirmation: boolean; status: string; expires_at: string };
export type AgentReply = { reply: string; intent: string; pending_confirmation: PendingConfirmation | null; blocked: { reason: string; detail: string } | null;
  budget: { requests_used: number; requests_limit: number } };
export type VoiceTranscription = { transcript: string; duration_s: number; provider: string; format: string; warning: string | null };
export type VoiceBriefing = { script: string; provider: string; audio_content_type: string | null; audio_base64: string | null; item_count: number; warning: string | null };
export type GoalStep = { step_id: string; kind: string; title: string; status: "pending" | "running" | "done" | "waiting_approval" | "waiting_external" | "blocked" | "failed" | "skipped" | "cancelled";
  tools: string[]; evidence: { tool: string; ok: boolean; error?: string }[]; result: Record<string, unknown>; attempts: number; error: string | null; started_at: string | null; finished_at: string | null };
export type Goal = { goal_id: string; kind: string; title: string; pass_id: string; case_ids: string[]; status: string; plan_version: number; steps: GoalStep[];
  replan_reasons: { at: string; version: number; reason: string }[]; approval: { draft_ids: string[]; plan_version: number | null; approved_draft_ids: string[] };
  next_check_on: string | null; planner: { kind: string; model_calls: number }; created_at: string; updated_at: string; completed_at: string | null;
  history: { at: string; message: string; step?: string }[]; progress: { done: number; total: number; current: string | null }; needs_approval: boolean; version?: number };
export type VoiceOption = { voice_id: string; label: string; description: string };
export type VoicePrefs = { voice: string; proactive_voice: boolean; privacy: "summary" | "full"; version: number; voices: VoiceOption[]; styles: string[] };
export type VoicePrefsPatch = Partial<Pick<VoicePrefs, "voice" | "proactive_voice" | "privacy">>;
export type VoicePreview = { voice: string; script: string; provider: string; audio_content_type: string | null; audio_base64: string | null; warning: string | null };
export type ProactiveVoice = { item: { notification_id: string; script: string; style: string; expression: string; privacy: "summary" | "full"; voice: string } | null; reason: string | null };
export type Me = { authenticated: boolean; user: { email: string | null; name: string | null; provider: string } | null };
export type ConnectorStatus = { connectors: { provider: string; connected: boolean; scopes: string[]; connected_at: string | null; needs_reauth: boolean; capabilities: string[] }[]; oauth_mode: string; mcp_servers: number };
export type WeeklyBriefing = { week_start: string; week_end: string; summary: string;
  counts: { deadlines: number; refunds_in_progress: number; refunds_partial: number; refunds_not_received: number; resolved: number };
  deadlines: { type: string; title: string; date: string; pass_id?: string | null }[] };

const enc = encodeURIComponent;
const send = (method: string, body?: unknown): RequestInit => ({ method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
export const wave = {
  memories: (signal?: AbortSignal) => request<Memory[]>("/api/memories", { signal }),
  addMemory: (body: MemoryInput) => request<Memory>("/api/memories", send("POST", body)),
  confirmMemory: (id: string, confirmed: boolean) => request<Memory>(`/api/memories/${enc(id)}`, send("PATCH", { confirmed })),
  deleteMemory: (id: string) => request<void>(`/api/memories/${enc(id)}`, send("DELETE")),
  personal: (signal?: AbortSignal) => request<PersonalProfile>("/api/personal/profile", { signal }),
  savePersonal: (patch: ProfilePatch, expected_version: number) => request<PersonalProfile>("/api/personal/profile", send("PATCH", { ...patch, expected_version })),
  notificationSettings: (signal?: AbortSignal) => request<NotificationSettings>("/api/notifications/settings", { signal }),
  snooze: (id: string, days = 7) => request<Snooze>(`/api/notifications/${enc(id)}/snooze`, send("POST", { reason: "user_snooze", days })),
  snoozed: (signal?: AbortSignal) => request<{ active: { notification_id: string; reason: string; defer_until: string; title?: string; body?: string; code?: string }[] }>("/api/notifications/queue", { signal }),
  unsnooze: (id: string) => request<{ cleared: boolean }>(`/api/notifications/${enc(id)}/snooze`, send("DELETE")),
  // 환불 달력: 이 세션의 환불 확인 문서 전체 (읽기만 — 점검 실행 POST는 부르지 않아요).
  refundChecks: (signal?: AbortSignal) => request<{ seen: string[]; checks: RefundCheck[] }>("/api/passes/refund-checks", { signal }),
  refundPlan: (caseId: string, signal?: AbortSignal) => request<RefundCheck>(`/api/cases/${enc(caseId)}/refund-plan`, { signal }),
  saveRefundPlan: (caseId: string, expected_refund_on: string) => request<RefundCheck>(`/api/cases/${enc(caseId)}/refund-plan`, send("PUT", { expected_refund_on })),
  answerRefund: (caseId: string, response: RefundReply, received_amount?: number, client_request_id?: string) =>
    request<{ status: string; remaining_amount: number | null }>(`/api/cases/${enc(caseId)}/refund-check`, send("POST", { response, ...(received_amount ? { received_amount } : {}), ...(client_request_id ? { client_request_id } : {}) })),
  reRequest: (caseId: string) => request<Draft>(`/api/cases/${enc(caseId)}/re-request`, send("POST")),
  pass: (id: string, signal?: AbortSignal) => request<Pass>(`/api/passes/${enc(id)}`, { signal }),
  createPass: (body: PassDraft) => request<Pass>("/api/passes", send("POST", body)),
  patchPass: (id: string, body: PassDraft, expected_version: number) => request<Pass>(`/api/passes/${enc(id)}`, send("PATCH", { ...body, expected_version })),
  upload: (file: File) => { const form = new FormData(); form.append("file", file); return request<Intake>("/api/passes/intake/uploads", { method: "POST", body: form }); },
  confirmIntake: (id: string, body: PassDraft) => request<Pass>(`/api/passes/intake/${enc(id)}/confirm`, send("POST", body)),
  chat: (message: string, channel: "text" | "voice" = "text") => request<AgentReply>("/api/agent/chat", send("POST", { message, channel })),
  voiceBriefing: () => request<VoiceBriefing>("/api/voice/briefing", send("POST", { scope: "today", focus: "full", include_audio: true, response_format: "json" })),
  // 답변 읽어 주기: 같은 TTS 경로에 대본(script)만 넘겨요.
  speak: (script: string) => request<VoiceBriefing>("/api/voice/briefing", send("POST", { script: script.slice(0, 4000), include_audio: true, response_format: "json" })),
  transcribe: (audio: Blob, filename: string) => { const form = new FormData(); form.append("file", audio, filename);
    return request<VoiceTranscription>("/api/voice/transcribe", { method: "POST", body: form }); },
  // 맡긴 일 (작업 위임·지속 추적·재계획). 진행 상태는 서버 단계 상태 그대로예요.
  goals: (signal?: AbortSignal) => request<Goal[]>("/api/goals", { signal }),
  goal: (id: string, signal?: AbortSignal) => request<Goal>(`/api/goals/${enc(id)}`, { signal }),
  startGoal: (case_id: string) => request<Goal>("/api/goals", send("POST", { case_id })),
  goalAction: (id: string, action: "advance" | "pause" | "resume" | "cancel") => request<Goal>(`/api/goals/${enc(id)}/${action}`, send("POST")),
  // 음성 3·4단계: 목소리·능동 음성 설정 (목록에 있는 값만 서버가 받아요)
  voicePrefs: (signal?: AbortSignal) => request<VoicePrefs>("/api/voice/preferences", { signal }),
  saveVoicePrefs: (patch: VoicePrefsPatch, expected_version: number) => request<VoicePrefs>("/api/voice/preferences", send("PATCH", { ...patch, expected_version })),
  voicePreview: (voice: string) => request<VoicePreview>("/api/voice/preview", send("POST", { voice })),
  proactiveVoice: (signal?: AbortSignal) => request<ProactiveVoice>("/api/voice/proactive", { signal }),
  ackProactive: (id: string) => request<{ ok: boolean }>(`/api/voice/proactive/${enc(id)}/ack`, send("POST")),
  speakAs: (script: string, style?: string) => request<VoiceBriefing>("/api/voice/briefing", send("POST", { script: script.slice(0, 4000), ...(style ? { style } : {}), include_audio: true, response_format: "json" })),
  me: (signal?: AbortSignal) => request<Me>("/api/me", { signal }),
  logout: () => request<{ logged_out: boolean }>("/api/auth/logout", send("POST")),
  connectors: (signal?: AbortSignal) => request<ConnectorStatus>("/api/connectors/status", { signal }),
  lawStatus: (signal?: AbortSignal) => request<{ configured: boolean; priority_laws: string[]; corpus_laws: string[] }>("/api/law/status", { signal }),
  disconnect: (provider: string) => request<{ disconnected: boolean }>(`/api/connectors/${enc(provider)}`, send("DELETE")),
  weekly: (signal?: AbortSignal) => request<WeeklyBriefing>("/api/briefings/weekly", { signal }),
};
export const loginUrl = `${API_BASE}/api/auth/google/login`;
