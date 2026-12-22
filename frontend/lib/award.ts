// 수상 전략 핵심 흐름(P0-02~07 · 조건부 18~20) 화면 공용 표시 도우미.
// 서버가 준 상태 값만 한국어 라벨로 바꾼다. 판단·금액을 새로 계산하지 않는다.
import type { AvailabilitySlot, PortfolioFeasibility } from "./api.ts";

export const DEADLINE_STATUS_LABEL: Record<string, string> = {
  unconfirmed: "미확인",
  passed: "지남",
  today: "오늘",
  due_soon: "곧 마감",
  upcoming: "예정",
  done: "완료",
  partial: "일부 확인",
};

export const REPLY_STATUS_LABEL: Record<string, string> = {
  no_reply: "답변 없음",
  accepted: "수락",
  partial_accept: "부분 수락",
  rejected: "거절",
  deadline_changed: "기한 변경",
  needs_review: "추가 확인 필요",
};

export const SCOPE_STATUS_LABEL: Record<string, string> = {
  read_only_review_available: "읽기 전용 검토만 제공",
  not_implemented_until_real_data: "실데이터 확보 전 미구현",
  blocked_until_consent_policy: "동의·권한 정책 전 차단",
};

export const CALENDAR_SOURCE_LABEL: Record<string, string> = {
  google_calendar: "Google Calendar 실제 연결로 확인",
  not_connected: "Google Calendar 미연결 — 일정 충돌 미확인",
  stub_not_real: "가상 일정 · 실제 일정 아님",
  reauth_required: "Google 연결 만료 — 다시 연결 필요",
  error: "캘린더를 읽지 못함",
};

export const INSTALLMENT_PRECHECK_LABEL: Record<string, string> = {
  possible_if_service_not_provided: "검토해 볼 수 있음 (인정 여부는 카드사 심사)",
  below_threshold: "할부가격 20만 원 미만",
  no_remaining_installment: "남은 할부 청구 없음",
  not_card_installment: "카드 할부 결제 아님",
};

export function deadlineStatusLabel(status: string): string {
  return DEADLINE_STATUS_LABEL[status] ?? status;
}

export function deadlineStatusTone(status: string): "coral" | "amber" | "forest" | "line" {
  if (status === "passed") return "coral";
  if (status === "today" || status === "due_soon") return "amber";
  if (status === "upcoming" || status === "done" || status === "partial") return "forest";
  return "line";
}

export function dDayLabel(daysLeft: number | null | undefined): string {
  if (daysLeft === null || daysLeft === undefined) return "미확인";
  if (daysLeft === 0) return "D-0 (오늘)";
  if (daysLeft > 0) return `D-${daysLeft}`;
  return `${Math.abs(daysLeft)}일 지남`;
}

export function replyStatusLabel(status: string): string {
  return REPLY_STATUS_LABEL[status] ?? status;
}

export function replyStatusTone(status: string): "coral" | "amber" | "forest" | "line" {
  if (status === "rejected") return "coral";
  if (status === "deadline_changed" || status === "needs_review") return "amber";
  if (status === "accepted" || status === "partial_accept") return "forest";
  return "line";
}

export function scopeStatusLabel(status: string): string {
  return SCOPE_STATUS_LABEL[status] ?? status;
}

export function calendarSourceLabel(source: string): string {
  return CALENDAR_SOURCE_LABEL[source] ?? source;
}

export function installmentPrecheckLabel(precheck: string): string {
  return INSTALLMENT_PRECHECK_LABEL[precheck] ?? precheck;
}

export function wonKrw(value: number | null | undefined): string {
  if (value === null || value === undefined) return "미확인";
  return `${Math.round(value).toLocaleString("ko-KR")}원`;
}

// KST 기준 YYYY-MM. 브라우저 시간대와 무관하게 서울 날짜로 맞춘다.
export function monthValue(now: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
  }).formatToParts(now);
  const year = parts.find((p) => p.type === "year")?.value ?? "2026";
  const month = parts.find((p) => p.type === "month")?.value ?? "01";
  return `${year}-${month}`;
}

export function reportPdfName(month: string): string {
  return `떼돈-결과리포트-${month.replace("-", "")}.pdf`;
}

export function icsFileName(passId: string, kind: string, date: string): string {
  const safe = `${passId}-${kind}-${date}`.replace(/[^A-Za-z0-9._-]/g, "");
  return `${safe}.ics`;
}

// ── v15 핵심 기능 B~E 화면 연결 도우미 (증빙 · 예방 계획 · 가용시간 · 답변 확인) ──
export const EVIDENCE_STATUS_LABEL: Record<string, string> = {
  linked: "연결됨",
  needs_confirmation: "확인 필요",
  unmatched: "맞는 이용권 없음",
  unlinked: "연결 해제",
};

export function evidenceStatusLabel(status: string): string {
  return EVIDENCE_STATUS_LABEL[status] ?? status;
}

export function evidenceStatusTone(status: string): "forest" | "amber" | "line" | "coral" {
  if (status === "linked") return "forest";
  if (status === "needs_confirmation") return "amber";
  if (status === "unmatched") return "coral";
  return "line";
}

export const EVIDENCE_KINDS: { value: string; label: string }[] = [
  { value: "contract", label: "계약서" },
  { value: "receipt", label: "영수증" },
  { value: "sms", label: "문자" },
  { value: "notice", label: "공지" },
  { value: "usage_record", label: "이용 기록" },
];

export function evidenceKindLabel(kind: string): string {
  return EVIDENCE_KINDS.find((k) => k.value === kind)?.label ?? kind;
}

export const EVIDENCE_FIELD_LABEL: Record<string, string> = {
  business_name: "업체명",
  biz_reg_no: "사업자등록번호",
  signed_on: "계약일",
  amount: "금액",
  total_sessions: "총 횟수",
  used_sessions: "사용 횟수",
  contract_no: "계약번호",
  payment_amount: "결제 금액",
};

export function evidenceFieldLabel(field: string): string {
  return EVIDENCE_FIELD_LABEL[field] ?? field;
}

/** 0~1 신뢰도 → 백분율. 서버가 준 숫자만 바꾼다. */
export function confidencePct(confidence: number | null | undefined): string {
  if (confidence === null || confidence === undefined || Number.isNaN(confidence)) return "확인 못 함";
  return `${Math.round(Math.max(0, Math.min(1, confidence)) * 100)}%`;
}

export const PREVENTION_RISK_LABEL: Record<string, string> = {
  expiry_unused: "만료 위험",
  exhaust_soon: "소진 임박",
  expired: "기간 지남",
  no_estimate: "예측 보류",
};

export function preventionRiskLabel(kind: string): string {
  return PREVENTION_RISK_LABEL[kind] ?? kind;
}

export function preventionRiskTone(severity: string): "coral" | "amber" | "line" {
  if (severity === "high") return "coral";
  if (severity === "info") return "amber";
  return "line";
}

export const PREVENTION_FIELD_LABEL: Record<string, string> = {
  contract_version: "계약 내용",
  price: "금액",
  total_sessions: "총 횟수",
  expires_on: "만료일",
  used_sessions: "사용 횟수",
  next_billing_on: "다음 청구일",
};

export function preventionChangedFieldsLabel(fields: string[]): string {
  return fields.map((f) => PREVENTION_FIELD_LABEL[f] ?? f).join(", ");
}

export const DEFENSE_REQUIREMENT_LABEL: Record<string, string> = {
  met: "충족",
  not_met: "해당 없음",
  unknown: "확인 필요",
};

export function defenseRequirementLabel(status: string): string {
  return DEFENSE_REQUIREMENT_LABEL[status] ?? status;
}

export const WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"] as const;

/** 저장된 주간 가용시간([[weekday, slots], ...])을 7칸(월~일) 숫자 배열로 되살린다. */
export function weeklyToSlots(weekly: [number, number][] | undefined): number[] {
  const out = WEEKDAYS.map(() => 0);
  for (const row of weekly ?? []) {
    if (!Array.isArray(row) || row.length < 2) continue;
    const wd = Number(row[0]);
    const slots = Number(row[1]);
    if (Number.isInteger(wd) && wd >= 0 && wd < 7 && Number.isFinite(slots) && slots > 0) out[wd] = slots;
  }
  return out;
}

/** 7칸 입력값을 서버 availability로 보낸다. 0회인 요일은 빼고, 1회 이상만 보낸다. */
export function slotsToAvailability(slots: number[]): AvailabilitySlot[] {
  return slots.flatMap((n, weekday) => (Number.isFinite(n) && n > 0 ? [{ weekday, slots: n }] : []));
}

export const CHANGED_FIELD_LABEL: Record<string, string> = {
  availability: "가용 시간",
  calendar: "개인 일정",
  passes: "이용권 구성",
  recommendations: "추천 내용",
  conditions: "이용 조건",
};

export function changedFieldsLabel(fields: string[]): string {
  return fields.map((f) => CHANGED_FIELD_LABEL[f] ?? f).join(", ");
}

/** 서버가 계산한 만료 전 소진 가능성 한 줄. 계산하지 않았으면 이유를 그대로 쓴다. */
export function feasibilitySummary(f: PortfolioFeasibility | null | undefined): string {
  if (!f) return "가용 시간을 저장하면 계산해요";
  if (!f.computed) return f.reason ?? "가용 시간이 확인되지 않아 계산하지 않아요";
  if (f.possible_to_exhaust) return `만료까지 쓸 수 있는 시간 ${f.available_slots}회 · 남은 ${f.remaining_sessions}회를 다 쓸 수 있어요`;
  return `만료까지 쓸 수 있는 시간 ${f.available_slots}회 · 남은 ${f.remaining_sessions}회에 ${f.shortfall}회 부족해요`;
}

export const REPLY_TRUST_LABEL: Record<string, string> = {
  flagged: "출처 미확인",
  needs_confirmation: "확인 대기",
  confirmed: "확인됨",
  dismissed: "반영 안 함",
};

export function replyTrustLabel(status: string | undefined | null, trusted: boolean | undefined | null): string {
  if (trusted === false || status === "flagged") return REPLY_TRUST_LABEL.flagged;
  if (status && REPLY_TRUST_LABEL[status]) return REPLY_TRUST_LABEL[status];
  return trusted ? REPLY_TRUST_LABEL.needs_confirmation : REPLY_TRUST_LABEL.flagged;
}

export function replyTrustTone(status: string | undefined | null, trusted: boolean | undefined | null): "forest" | "amber" | "coral" {
  if (trusted === false || status === "flagged") return "coral";
  if (status === "confirmed") return "forest";
  return "amber";
}

/** canonical confirm 응답의 applied_detail을 화면 한 줄로 바꾼다 (금액은 서버 값을 그대로). */
export function replyConfirmMessage(detail: { relation?: string; settlement?: { promised_amount?: number; final_settlement?: boolean }; new_expected_refund_on?: string; detail?: string } | null | undefined): string {
  if (!detail) return "확인했어요.";
  const s = detail.settlement;
  if (s && s.promised_amount != null) {
    return `${wonKrw(s.promised_amount)} 지급 약속으로 계획에 반영했어요${s.final_settlement ? " (최종 합의)" : " (나머지 금액은 그대로 챙겨요)"}.`;
  }
  if (detail.new_expected_refund_on) return `환불 예정일을 ${formatDateLite(detail.new_expected_refund_on)}로 바꿨어요.`;
  if (detail.relation === "rejected") return "상대가 거절한 답변으로 확인했어요. 계획은 바뀌지 않아요.";
  return detail.detail ?? "확인했어요.";
}

function formatDateLite(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return y && m && d ? `${y}년 ${m}월 ${d}일` : iso;
}

// ICS 초안은 서버 문자열을 그대로 파일로 저장한다 (캘린더에 자동 등록하지 않음).
export function downloadIcs(filename: string, ics: string): void {
  const blob = new Blob([ics], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
