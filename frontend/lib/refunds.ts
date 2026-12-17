// 환불 후속 추적(S17) 화면용 타입과 표시 규칙.
// 필드 이름은 backend/app/schemas/refund.py(RefundPromise · RefundReceipt · RefundReasonCode)와 같습니다.
// 판단(완료·부분 수령·재알림 여부)은 서버가 합니다. 이 파일은 서버가 준 상태를 문구·단계로 바꾸기만 합니다.
import type { Decision } from "./types.ts";
import { formatDate, formatMoney } from "./copy.ts";

export type RefundStatus = "pending_review" | "active" | "completed" | "cancelled";
export type DueBasis = "explicit_date" | "relative_resolved" | "unresolved";
export type ReceiptStatus = "pending" | "confirmed" | "reversed";
export type RefundReasonCode =
  | "duplicate_event" | "already_completed" | "reminder_off" | "stale_terms" | "already_asked_this_cycle"
  | "request_unconfirmed" | "due_unresolved" | "amount_unknown" | "amount_conflict" | "receipt_unverified"
  | "promise_candidate" | "receipt_check_due" | "not_received_followup" | "partial_receipt" | "fully_received"
  | "correction_received";

export type RefundReceipt = {
  receipt_id: string;
  amount: number;
  on: string;
  evidence_ref?: string | null;
  status: ReceiptStatus;
};

/** 업체 답변 원문. 날짜·금액 인용은 원문에 있는 글자 그대로입니다. */
export type RefundReply = {
  reply_id: string;
  message_date: string;
  body: string;
  due_quote?: string | null;
  amount_quote?: string | null;
  corrects_reply_id?: string | null;
};

/** 바뀌기 전 조건. 정정되면 서버가 이전 버전을 여기에 남깁니다. */
export type RefundTerms = {
  version: number;
  due_on: string | null;
  amount: number | null;
  reply_id?: string | null;
  replaced_on: string;
};

/** 답변에서 찾은 아직 확인 전 후보(N6). due_on은 서버가 원문 날짜를 계산한 값이고, 없으면 날짜가 모호한 것입니다. */
export type RefundCandidate = {
  reply_id: string;
  due_on: string | null;
  due_basis: DueBasis;
  amount: number | null;
};

/** GET /api/refunds/{id} 응답. RefundPromise에 화면용 요약(판정·사유·수령 합계)을 서버가 붙여 줍니다. */
export type Refund = {
  refund_id: string;
  owner_id: string;
  origin_case_id: string;
  pass_id: string;
  counterparty_ref: string;
  business_name: string;
  request_confirmed: boolean;
  request_drafted_on?: string | null;
  request_confirmed_on?: string | null;
  amount: number | null;
  due_on: string | null;
  due_basis: DueBasis;
  terms_version: number;
  receipt_version: number;
  status: RefundStatus;
  receipts: RefundReceipt[];
  source_refs: string[];
  /** 서버가 판정한 기준 날짜 */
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
  remind_on_due: boolean;
  last_asked_on?: string | null;
  candidate?: RefundCandidate | null;
};

export type ConfirmBody = { terms_version: number; request_confirmed: true; due_on: string; amount: number | null; remind_on_due: boolean };
export type AnswerBody = { terms_version: number; answer: "not_yet" | "due_changed"; new_due_on?: string; reply_body?: string };
export type ReceiptBody = { receipt_version: number; amount: number; on: string; kind: "partial" | "full"; evidence_name: string | null };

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
export type SheetStep = "discover" | "check" | "receipt" | "changed";
export function primaryAction(r: Refund): { label: string; step: SheetStep } | null {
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
