// 수상 전략 핵심 흐름(P0-02~07 · 조건부 18~20) 화면 공용 표시 도우미.
// 서버가 준 상태 값만 한국어 라벨로 바꾼다. 판단·금액을 새로 계산하지 않는다.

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
  stub_not_real: "시험용 대역 — 실제 일정 아님",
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
