// 화면 문구 원칙 — docs/design/design-system.md 2절과 같은 내용입니다.

export type Decision = "ACTION" | "SILENT" | "HOLD";

/** 내부 판정 이름은 화면에 쓰지 않고 이 문구로 바꿉니다. */
export const DECISION_LABEL: Record<Decision, string> = {
  ACTION: "확인할 일이 있어요",
  SILENT: "별일 없어요",
  HOLD: "아직 확인 중이에요",
};

/** 화면·요청서에 쓰지 않는 말. "모의 보낸 편지함"·"데모" 표시는 사실 고지라서 예외로 씁니다. */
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

/** 법령·기준 이름. 서버가 준 자료 번호를 사람이 읽는 이름으로 바꿔요. 모르는 번호는 지어내지 않아요. */
const SOURCE_NAME: Record<string, string> = {
  installment_act: "할부거래법", installment_decree: "할부거래법 시행령", door_to_door_act: "방문판매법", civil_code: "민법",
  interest_limit_act: "이자제한법", interest_limit_rate_decree: "이자제한법 최고이자율 규정",
  dispute_criteria_sports: "소비자분쟁해결기준(체육시설)", yoga_pilates_terms: "요가·필라테스 표준약관", easylaw_card_installment: "찾기 쉬운 생활법령정보",
};
export const sourceName = (id: string) => SOURCE_NAME[id] ?? "출처 이름 확인 필요";

/** 문장 속 2026-12-25 같은 날짜를 12월 25일로 바꿔요. */
/** 서버 문장 속 2027-01-25 → "2027년 1월 25일"(올해면 "1월 25일"). 떼돈에게 답·음성에 씁니다. */
export const friendlyDates = (text: string, thisYear = new Date(Date.now() + 9 * 3600e3).getUTCFullYear()) =>
  text.replace(/(\d{4})-(\d{2})-(\d{2})/g, (_, y, m, d) => `${Number(y) === thisYear ? "" : `${Number(y)}년 `}${Number(m)}월 ${Number(d)}일`);
export const easyDates = (text: string) => text.replace(/\d{4}-(\d{2})-(\d{2})/g, (_, m, d) => `${Number(m)}월 ${Number(d)}일`);

/** 모의 발송 고지 문구 (리뷰 1번). 보내기 확인 창과 처리 기록에 반드시 씁니다. */
export const MOCK_SEND_NOTICE =
  "모의 보낸 편지함에 저장돼요. 실제로 카드사·센터에 보내지 않아요. 제출은 직접 해 주세요.";

/** 1920000 → "192만 원", 1600000 → "160만 원", 0 → "0원", -50000 → "-5만 원", 그 외 → "1,234,567원" */
export function formatMoney(value: number): string {
  if (!Number.isFinite(value)) return "-";
  const v = Math.round(value);
  if (v === 0) return "0원";
  if (v % 10000 === 0) return `${(v / 10000).toLocaleString("ko-KR")}만 원`;
  return `${v.toLocaleString("ko-KR")}원`;
}

/** "2026-12-25" → "12월 25일" (날짜 문자열을 UTC로 해석하지 않도록 직접 자릅니다) */
export function formatDate(iso: string): string {
  const [, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${m}월 ${d}일`;
}

/**
 * 금지어가 들어 있어도 정상 문장인 표현. 검사 전에 지우고 봅니다 (리뷰: "가상계좌로 결제했습니다"가 "가상"에 걸림).
 * 사용자가 실제로 쓰는 결제·계약 용어가 걸리면 여기에 더합니다.
 */
export const ALLOWED_PHRASES = ["가상계좌", "가상 계좌"] as const;

/** 쓰지 않는 말이 들어 있으면 그 단어를 돌려줍니다. 요청서 초안 검사에 씁니다. allow로 표현을 더 허용할 수 있어요.
 *  영어 금지어(ACTION·RAG 등)는 단어 단위로만 찾습니다: "STORAGE", "THRESHOLD" 같은 말은 걸리지 않아요. */
export function findBannedWords(text: string, allow: readonly string[] = []): string[] {
  let rest = text;
  for (const p of [...ALLOWED_PHRASES, ...allow]) rest = rest.split(p).join(" ");
  return BANNED_WORDS.filter((w) =>
    /^[A-Za-z]+$/.test(w) ? new RegExp(`(^|[^A-Za-z])${w}([^A-Za-z]|$)`).test(rest) : rest.includes(w),
  );
}

/** 남은 횟수 × 회당 값 (예: 192만 원). 같은 금액을 화면마다 다른 이름으로 부르지 않도록 이름과 안내를 한곳에 둬요. */
export const UNUSED_LABEL = "안 쓴 수업 가치";
/** 센터가 답하기 전까지 돌려받을 금액은 정해지지 않았어요. 환불 예정액처럼 말하지 않아요. */
export const REFUND_UNDECIDED = "돌려받을 돈은 센터 답을 받아야 정해져요";
/** 1920000 → "192만 원", 35000 → "3만 5,000원" */
export function manWon(n: number): string {
  const man = Math.floor(n / 10000), rest = n % 10000;
  if (!man) return `${n.toLocaleString("ko-KR")}원`;
  return rest ? `${man.toLocaleString("ko-KR")}만 ${rest.toLocaleString("ko-KR")}원` : `${man.toLocaleString("ko-KR")}만 원`;
}
/** "안 쓴 수업 32회 · 192만 원어치". 모르는 값은 지어내지 않아요. */
export function unusedText(sessions: number | null | undefined, value: number | null | undefined): string {
  const v = value == null ? "금액 확인 필요" : `${manWon(value)}어치`;
  return sessions == null ? `안 쓴 수업 · ${v}` : `안 쓴 수업 ${sessions}회 · ${v}`;
}
