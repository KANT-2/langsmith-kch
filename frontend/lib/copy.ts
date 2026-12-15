// 화면 문구 원칙 — docs/design/design-system.md 2절과 같은 내용입니다.

export type Decision = "ACTION" | "SILENT" | "HOLD";

/** 내부 판정 이름은 화면에 쓰지 않고 이 문구로 바꿉니다. */
export const DECISION_LABEL: Record<Decision, string> = {
  ACTION: "준비했어요",
  SILENT: "조용히 확인했어요",
  HOLD: "확인이 더 필요해요",
};

/** 화면·요청서에 쓰지 않는 말. "모의 발송함"·"데모" 표시는 사실 고지라서 예외로 씁니다. */
export const BANNED_WORDS = [
  "체험",
  "예시",
  "샘플",
  "가상",
  "ACTION",
  "SILENT",
  "HOLD",
  "RAG",
  "에이전트",
  "변호사",
  "법률 대리",
  "환불 보장",
  "지켜드려요",
] as const;

/** 모의 발송 고지 문구 (리뷰 1번). 보내기 확인 창과 처리 기록에 반드시 씁니다. */
export const MOCK_SEND_NOTICE =
  "모의 발송함에 저장돼요. 실제로 카드사·센터에 보내지 않아요. 제출은 직접 해 주세요.";

/** 1920000 → "192만 원", 1600000 → "160만 원", 그 외 → "1,234,567원" */
export function formatMoney(value: number): string {
  if (value % 10000 === 0) return `${(value / 10000).toLocaleString("ko-KR")}만 원`;
  return `${Math.round(value).toLocaleString("ko-KR")}원`;
}

/** "2026-12-25" → "12월 25일" (날짜 문자열을 UTC로 해석하지 않도록 직접 자릅니다) */
export function formatDate(iso: string): string {
  const [, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${m}월 ${d}일`;
}

/** 쓰지 않는 말이 들어 있으면 그 단어를 돌려줍니다. 요청서 초안 검사에 씁니다. */
export function findBannedWords(text: string): string[] {
  return BANNED_WORDS.filter((w) => text.includes(w));
}
