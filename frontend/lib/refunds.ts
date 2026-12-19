// 환불 후속 추적(S17) 화면용 타입과 표시 규칙.
// 서버 계약: docs/refund-api.md (backend 브랜치 claude/be-refund-api-13fdf8). 서버 응답은 RefundView 그대로 받고,
// toRefund()가 화면 한 장에 쓰기 좋은 모양(Refund)으로 옮깁니다. 값을 새로 판단하지 않고 자리만 옮깁니다.
// 판단(완료·부분 수령·재알림 여부)은 서버가 합니다. 이 파일은 서버가 준 상태를 문구·단계로 바꾸기만 합니다.
import type { Decision, DraftStatus } from "./types.ts";
import { formatDate, formatMoney } from "./copy.ts";

export type RefundStatus = "pending_review" | "active" | "completed" | "cancelled";
export type DueBasis = "explicit_date" | "relative_resolved" | "unresolved";
export type ReceiptStatus = "pending" | "confirmed" | "reversed";
export type RefundReasonCode =
  | "duplicate_event" | "already_completed" | "reminder_off" | "stale_terms" | "already_asked_this_cycle"
  | "request_unconfirmed" | "due_unresolved" | "amount_unknown" | "amount_conflict" | "receipt_unverified"
  | "promise_candidate" | "receipt_check_due" | "not_received_followup" | "partial_receipt" | "fully_received"
  | "correction_received";

/* ---------- 서버 계약 (backend/app/schemas/refund.py · backend/app/refund/models.py) ---------- */
export type RefundReceipt = {
  receipt_id: string;
  amount: number;
  on: string;
  evidence_ref?: string | null;
  evidence_hash?: string | null;
  status: ReceiptStatus;
  evidence_items?: { evidence_id: string; evidence_ref: string; evidence_hash: string;
    withdrawn: boolean }[];
};
export type RefundPromise = {
  refund_id: string;
  owner_id: string;
  origin_case_id: string;
  pass_id: string;
  counterparty_ref: string;
  request_confirmed: boolean;
  amount: number | null;
  due_on: string | null;
  due_basis: DueBasis;
  terms_version: number;
  receipt_version: number;
  status: RefundStatus;
  receipts: RefundReceipt[];
  source_refs: string[];
};
export type RefundCase = {
  case_id: string;
  event_id: string;
  refund_id: string;
  decision: Decision;
  reasons: RefundReasonCode[];
  summary: string;
  checklist: string[];
  artifact_ids: string[];
  supersedes_case_id?: string | null;
  created_at: string;
};
export type ReplyView = {
  reply_id: string;
  message_date: string;
  reply_text: string;
  due_quote: string | null;
  amount_quote: string | null;
  corrects_reply_id: string | null;
  received_at: string;
  conversation_context?: ConversationContext | null;
};
export type ConversationContext = {
  amount_scope: "total" | "partial" | "unknown";
  agreed_total: number | null;
  due_on: string | null;
  payment_status: "received" | "not_received" | "unknown";
  request_status: "requested" | "not_requested" | "unknown";
};
export type TermsRecord = { terms_version: number; due_on: string | null; due_basis: DueBasis; amount: number | null; reply_id: string | null; replaced_at: string };
export type PendingTerms = { reply_id: string; due_on: string | null; due_basis: DueBasis; amount: number | null; received_at: string };
export type FollowupDraft = { draft_id: string; refund_id?: string; terms_version: number; body: string; status: DraftStatus; created_at: string };
export type SavedSchedule = {
  original_amount: number | null; agreed_total: number; terms_version: number;
  stale: boolean; as_of: string;
  installments: { installment_id: string; amount: number; due_on: string; received: number;
    remaining: number; status: "paid" | "partial" | "partial_overdue" | "overdue" | "scheduled" | "review_required";
    receipt_ids: string[] }[];
  allocations: Record<string, string>;
};
export type RefundView = {
  refund: RefundPromise;
  confirmed_received: number;
  remaining: number | null;
  pending_terms?: PendingTerms | null;
  followups?: FollowupDraft[];
  latest_case?: RefundCase | null;
  replies?: ReplyView[];
  terms_history?: TermsRecord[];
  reminder_enabled?: boolean | null;
  last_asked_at?: string | null;
  unused_value?: number | null;
  request_confirmed_at?: string | null;
  schedule?: SavedSchedule | null;
};
export type RefundDetail = RefundView & { cases?: RefundCase[] };
export type Outcome = { decision: Decision; reasons: RefundReasonCode[]; case: RefundCase; refund: RefundView };

export type ConfirmIn = { expected_terms_version: number; request_confirmed?: boolean; due_on?: string; amount?: number; reminder_enabled?: boolean };
export type ReceiptIn = { receipt_id: string; amount: number; on: string; evidence_ref?: string; evidence_hash?: string };
export type AnswerIn = { expected_terms_version: number; answer: "received" | "not_received" | "due_changed"; receipt?: ReceiptIn; new_due_on?: string };

/** 서버가 주지 않는 화면 정보. 업체 이름은 이용권 자료에서, 요청서 준비일은 사건 쪽에서 가져옵니다. */
export type RefundContext = { business_name?: string | null; request_drafted_on?: string | null };

/* ---------- 화면 모델 ---------- */
export type RefundReply = {
  reply_id: string;
  message_date: string;
  body: string;
  due_quote?: string | null;
  amount_quote?: string | null;
  corrects_reply_id?: string | null;
  conversation_context?: ConversationContext | null;
};
export type RefundTerms = { version: number; due_on: string | null; amount: number | null; reply_id?: string | null; replaced_on: string };
/** 검토 대기 약속의 조건은 아직 확인 전 후보(N6)입니다. 서버가 원문으로 계산한 날짜이고, 없으면 모호한 것입니다. */
export type RefundCandidate = { reply_id: string; due_on: string | null; due_basis: DueBasis; amount: number | null };
export type RefundFollowup = { draft_id: string; body: string; status: DraftStatus; created_on: string };

export type Refund = RefundPromise & {
  business_name: string;
  request_drafted_on?: string | null;
  request_confirmed_on?: string | null;
  /** 서버가 마지막으로 판정한 날(latest_case.created_at). 판정이 없으면 오늘 */
  as_of: string;
  decision: Decision;
  reasons: RefundReasonCode[];
  summary: string;
  checklist: string[];
  /** 출발 사건(S01)의 단순 환산 미사용 금액. 업체 안내 금액과 기준이 달라 더하지 않습니다. */
  unused_value?: number | null;
  confirmed_received: number;
  remaining: number | null;
  replies: RefundReply[];
  terms_history: RefundTerms[];
  /** reminder_enabled가 false일 때만 끔. null(안 고름)은 예정일 다음 날 물어봅니다 */
  remind_on_due: boolean;
  last_asked_on?: string | null;
  candidate?: RefundCandidate | null;
  pending_terms?: PendingTerms | null;
  followups: RefundFollowup[];
  schedule?: SavedSchedule | null;
};

/** 시각(ISO, 시간대 포함) → 한국 날짜 "YYYY-MM-DD". 날짜만 오면 그대로. */
export function seoulDate(iso: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
  return new Date(iso).toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });
}
export const todayIso = () => seoulDate(new Date().toISOString());

/** RefundView(서버 응답) → 화면 모델. */
export function toRefund(v: RefundView, ctx: RefundContext = {}): Refund {
  const p = v.refund;
  const replies = (v.replies ?? []).map((r) => ({ reply_id: r.reply_id, message_date: r.message_date, body: r.reply_text,
    due_quote: r.due_quote, amount_quote: r.amount_quote, corrects_reply_id: r.corrects_reply_id,
    conversation_context: r.conversation_context }));
  const last = replies[replies.length - 1];
  const kase = v.latest_case;
  return {
    ...p,
    business_name: ctx.business_name || "업체",
    request_drafted_on: ctx.request_drafted_on ? seoulDate(ctx.request_drafted_on) : null,
    request_confirmed_on: v.request_confirmed_at ? seoulDate(v.request_confirmed_at) : null,
    as_of: kase ? seoulDate(kase.created_at) : todayIso(),
    decision: kase?.decision ?? "SILENT",
    reasons: kase?.reasons ?? [],
    summary: kase?.summary ?? "",
    checklist: kase?.checklist ?? [],
    unused_value: v.unused_value ?? null,
    confirmed_received: v.confirmed_received,
    remaining: v.remaining,
    replies,
    terms_history: (v.terms_history ?? []).map((t) => ({ version: t.terms_version, due_on: t.due_on, amount: t.amount, reply_id: t.reply_id, replaced_on: seoulDate(t.replaced_at) })),
    remind_on_due: v.reminder_enabled !== false,
    last_asked_on: v.last_asked_at ? seoulDate(v.last_asked_at) : null,
    candidate: p.status === "pending_review" ? { reply_id: last?.reply_id ?? "", due_on: p.due_on, due_basis: p.due_basis, amount: p.amount } : null,
    pending_terms: v.pending_terms ?? null,
    followups: (v.followups ?? []).map((f) => ({ draft_id: f.draft_id, body: f.body, status: f.status, created_on: seoulDate(f.created_at) })),
    schedule: v.schedule ?? null,
  };
}

export type RefundPhase = "candidate" | "scheduled" | "awaiting" | "no_response" | "partial" | "completed" | "cancelled";

/** 서버 상태 → 화면 단계. 완료는 서버가 completed로 준 경우뿐입니다. */
export function refundPhase(r: Refund): RefundPhase {
  if (r.status === "completed") return "completed";
  if (r.status === "cancelled") return "cancelled";
  if (r.status === "pending_review") return "candidate";
  if (r.reasons.includes("already_asked_this_cycle")) return "no_response";
  if (r.confirmed_received > 0 || r.reasons.includes("partial_receipt") || r.receipts.some((x) => x.status !== "reversed")) return "partial";
  if (r.reasons.includes("receipt_check_due") || r.reasons.includes("not_received_followup")) return "awaiting";
  return "scheduled";
}

export const isCorrected = (r: Refund) => r.terms_history.length > 0;

/** 단계 칩. 색만으로 구분하지 않도록 문구가 상태를 말합니다. */
export const PHASE_CHIP: { [key in RefundPhase]: { label: string; tone: "action" | "hold" | "due" | "silent" } } = {
  candidate: { label: "새 약속 후보", tone: "action" },
  scheduled: { label: "예정 · 업체 안내", tone: "action" },
  awaiting: { label: "수령 확인 대기", tone: "due" },
  no_response: { label: "답을 기다리는 중", tone: "silent" },
  partial: { label: "일부 수령", tone: "due" },
  completed: { label: "약속 완료", tone: "action" },
  cancelled: { label: "추적 멈춤", tone: "silent" },
};

/** 확인이 더 필요한 이유. 서버 사유 코드를 사람이 읽는 문장으로. */
export const HOLD_REASON: { [key in RefundReasonCode]?: string } = {
  due_unresolved: "업체 답변에 정확한 날짜가 없어요.",
  amount_conflict: "업체가 말한 금액과 계약 기준 금액이 달라요.",
  amount_unknown: "업체 답변에 금액이 없어요. 금액을 모르면 완료로 바꾸지 않아요.",
  request_unconfirmed: "업체에 실제로 요청했는지 아직 확인하지 못했어요.",
  receipt_unverified: "받았다는 기록은 있지만 증빙을 아직 확인하지 못했어요.",
};

export function holdReasons(r: Refund): string[] {
  return r.reasons.map((code) => HOLD_REASON[code]).filter((s): s is string => !!s);
}

export const dueLabel = (iso: string | null | undefined) => (iso ? formatDate(iso) : "날짜 확인 필요");
export const amountLabel = (value: number | null | undefined) => (value == null ? "확인 필요" : formatMoney(value));

/** 화면 제목 · 설명. 예측(후보)·예정(업체 안내)·수령(증빙 확인)을 다른 말로 씁니다. */
export function refundHeadline(r: Refund): { title: string; lead: string } {
  const phase = refundPhase(r);
  const due = dueLabel(r.due_on);
  switch (phase) {
    case "candidate":
      return r.decision === "HOLD"
        ? { title: "확인할 것이 있어 아직 등록하지 않았어요", lead: "업체 답변에서 환불 이야기를 찾았어요. 아래 내용을 확인해 주시면 약속으로 챙길게요." }
        : { title: "업체 답변에서 환불 약속을 찾았어요", lead: "날짜와 금액을 확인하고 약속으로 등록해 주세요. 등록 전에는 알림을 보내지 않아요." };
    case "scheduled":
      return r.remind_on_due
        ? { title: `${due}에 수령 여부를 여쭤볼게요`, lead: `${due}은 업체가 안내한 날짜예요. 실제 입금일은 다를 수 있어요.` }
        : { title: `업체가 안내한 날짜는 ${due}이에요`, lead: "예정일 확인 알림을 꺼 두셨어요. 받으시면 직접 기록해 주세요." };
    case "awaiting":
      if (r.reasons.includes("not_received_followup"))
        return { title: "아직 받지 못했다고 기록했어요", lead: "업체에 확인 문의가 필요하면 초안을 검토해 직접 보내 주세요. 받으시면 바로 기록해 주세요." };
      return { title: "업체가 안내한 날짜가 지났어요", lead: `${due}까지 환불하겠다는 답변이 있었어요. 수령 여부를 확인해 주세요.` };
    case "no_response":
      return {
        title: "수령 여부 답을 기다리고 있어요",
        lead: `${r.last_asked_on ? formatDate(r.last_asked_on) + "에 " : ""}한 번 여쭤봤어요. 같은 기한으로는 다시 알리지 않아요.`,
      };
    case "partial":
      if (r.confirmed_received === 0)
        return { title: "받은 기록을 남겼어요", lead: "증빙을 확인하기 전이라 받은 금액에 더하지 않았어요." };
      if (r.amount == null)
        return { title: "받은 기록을 남겼어요", lead: "업체가 안내한 금액을 몰라 완료로 바꾸지 않았어요. 금액을 확인해 주세요." };
      return {
        title: r.remaining == null ? "일부를 받았어요" : `일부를 받았어요. 남은 금액은 ${formatMoney(r.remaining)}이에요`,
        lead: "증빙을 확인한 금액만 받은 금액으로 셌어요. 남은 금액도 계속 챙길게요.",
      };
    case "completed":
      return { title: "환불 약속을 마쳤어요", lead: "증빙을 확인한 수령 금액이 업체가 안내한 금액에 닿았어요." };
    case "cancelled":
      return { title: "이 환불은 더 챙기지 않아요", lead: "추적을 멈췄어요. 기록은 그대로 남아 있어요." };
  }
}

/** 지금 할 행동 하나. 시트를 어느 단계로 열지 함께 줍니다. */
export type SheetStep = "discover" | "check" | "receipt" | "changed" | "terms";
export function primaryAction(r: Refund): { label: string; step: SheetStep } | null {
  if (r.status === "active" && r.pending_terms) return { label: "업체가 바꾼 조건 확인하기", step: "terms" };
  switch (refundPhase(r)) {
    case "candidate": return { label: "날짜·금액 확인하고 등록하기", step: "discover" };
    case "awaiting": return r.reasons.includes("not_received_followup")
      ? { label: "받았다면 기록하기", step: "receipt" } : { label: "수령 여부 확인하기", step: "check" };
    case "no_response": return { label: "지금 수령 여부 알려 주기", step: "check" };
    case "partial": return { label: r.remaining === 0 ? "받은 기록 추가하기" : "남은 금액 받은 기록 추가하기", step: "receipt" };
    case "scheduled": return { label: "먼저 받았다면 기록하기", step: "receipt" };
    default: return null;
  }
}

export type RefundMilestone = { date: string; label: string; state: "done" | "due" | "none" };

/** A12 다섯 단계: 요청서 준비 → 실제 요청 확인 → 업체 답변 → 예정 → 수령. 상태를 글자로도 적습니다. */
export function refundTimeline(r: Refund): RefundMilestone[] {
  const phase = refundPhase(r);
  const reply = r.replies[r.replies.length - 1];
  const lastReceipt = r.receipts.filter((x) => x.status === "confirmed").map((x) => x.on).sort().pop();
  const received = phase === "completed";
  return [
    r.request_drafted_on
      ? { date: formatDate(r.request_drafted_on), label: "요청서 준비", state: "done" }
      : r.request_confirmed
        ? { date: "날짜 기록 없음", label: "요청서 준비", state: "done" }
        : { date: "아직", label: "요청서 준비", state: "none" },
    r.request_confirmed
      ? { date: r.request_confirmed_on ? formatDate(r.request_confirmed_on) : "확인함", label: "실제 요청 확인", state: "done" }
      : { date: "확인 전", label: "실제 요청 확인 필요", state: "due" },
    reply
      ? { date: formatDate(reply.message_date), label: "업체 답변", state: "done" }
      : { date: "아직", label: "업체 답변", state: "none" },
    phase === "candidate"
      ? { date: r.candidate?.due_on ? formatDate(r.candidate.due_on) : "날짜 확인 필요", label: "예정일 후보 · 확인 전", state: "due" }
      : { date: dueLabel(r.due_on), label: received ? "업체가 안내한 날짜" : phase === "scheduled" ? "업체가 안내한 날짜 · 예정" : "업체가 안내한 날짜 · 지남", state: received || phase !== "scheduled" ? "done" : "due" },
    received
      ? { date: lastReceipt ? formatDate(lastReceipt) : "확인함", label: "수령 완료", state: "done" }
      : phase === "partial"
        ? { date: lastReceipt ? formatDate(lastReceipt) : "일부", label: "일부 수령 · 남은 금액 있음", state: "due" }
        : phase === "awaiting" || phase === "no_response"
          ? { date: "확인 전", label: "수령 여부 확인 필요", state: "due" }
          : { date: "아직", label: "수령", state: "none" },
  ];
}

export const RECEIPT_LABEL: { [key in ReceiptStatus]: string } = {
  confirmed: "증빙 확인 · 합산함",
  pending: "증빙 확인 전 · 합산 안 함",
  reversed: "취소됨 · 합산 안 함",
};

/** 홈 '오늘의 한 가지'. 지금 사용자 손이 필요한 환불 하나를 고릅니다(수령 확인 > 후보 > 일부 수령 > 예정). */
export function todayRefund(list: Refund[]): Refund | null {
  const order: RefundPhase[] = ["awaiting", "candidate", "partial", "scheduled"];
  for (const phase of order) {
    const hit = list.filter((r) => refundPhase(r) === phase).sort((a, b) => (a.due_on || "9999").localeCompare(b.due_on || "9999"))[0];
    if (hit) return hit;
  }
  return null;
}

export function todayRefundCopy(r: Refund): string {
  const due = dueLabel(r.due_on);
  switch (refundPhase(r)) {
    case "awaiting": return `업체가 안내한 날짜(${due})가 지났어요. 수령 여부를 확인해 주세요.`;
    case "candidate": return "업체 답변에서 환불 약속 후보를 찾았어요. 날짜와 금액을 확인해 주세요.";
    case "partial": return `일부를 받았어요. 남은 금액 ${amountLabel(r.remaining)}을 계속 챙길게요.`;
    default: return `업체가 안내한 날짜는 ${due}이에요. 그날 수령 여부를 여쭤볼게요.`;
  }
}

/** H4d 모의 발송 뒤 연결할 환불. 출발 사건이 같은 것을 먼저, 없으면 같은 이용권의 진행 중인 것. */
export function refundForCase(list: Refund[], caseId: string, passId?: string): Refund | null {
  return list.find((r) => r.origin_case_id === caseId)
    ?? (passId ? list.find((r) => r.pass_id === passId && r.status !== "completed" && r.status !== "cancelled") : undefined)
    ?? null;
}

/** "1,920,000" · "192만" 같은 입력을 원 단위 정수로. 알아볼 수 없으면 null. */
export function parseWon(text: string): number | null {
  const t = text.replace(/[\s,원]/g, "");
  if (!t) return null;
  const man = /^(\d+)만$/.exec(t);
  if (man) return Number(man[1]) * 10000;
  return /^\d+$/.test(t) && Number(t) > 0 ? Number(t) : null;
}
