// 공통 입력 부품(components/ui/fields.tsx)의 순수 계산 — 날짜 해석·범위 검사·금액 쉼표.
/* ───────────── 날짜 계산 (시간대와 무관하게 달력 날짜만 다룸) ───────────── */
export const WEEK = ["일", "월", "화", "수", "목", "금", "토"];
export type Ymd = { y: number; m: number; d: number };
const pad = (n: number) => String(n).padStart(2, "0");
export const toIso = ({ y, m, d }: Ymd) => `${y}-${pad(m)}-${pad(d)}`;
export function parseIso(s: string | null | undefined): Ymd | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s ?? "");
  if (!m) return null;
  const v = { y: +m[1], m: +m[2], d: +m[3] };
  return valid(v) ? v : null;
}
export const daysIn = (y: number, m: number) => new Date(Date.UTC(y, m, 0)).getUTCDate();
export const valid = ({ y, m, d }: Ymd) => y >= 1900 && y <= 2100 && m >= 1 && m <= 12 && d >= 1 && d <= daysIn(y, m);
export const weekday = ({ y, m, d }: Ymd) => new Date(Date.UTC(y, m - 1, d)).getUTCDay();
export const addDays = (v: Ymd, n: number): Ymd => {
  const t = new Date(Date.UTC(v.y, v.m - 1, v.d + n));
  return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate() };
};
export const addMonths = (v: Ymd, n: number): Ymd => {
  const idx = v.y * 12 + (v.m - 1) + n;
  const y = Math.floor(idx / 12), m = (idx % 12) + 1;
  return { y, m, d: Math.min(v.d, daysIn(y, m)) };
};
/** 한국 날짜 기준 오늘 */
export function todayKst(): string {
  return new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
}
/** 화면 표시: 2027년 1월 25일 (월) */
export function longDate(iso: string): string {
  const v = parseIso(iso);
  return v ? `${v.y}년 ${v.m}월 ${v.d}일 (${WEEK[weekday(v)]})` : "";
}
/** 좁은 칸 표시: 2027.01.25 (요일은 달력·읽어주기 이름표에 남김) */
export function shortDate(iso: string): string {
  const v = parseIso(iso);
  return v ? `${v.y}.${pad(v.m)}.${pad(v.d)}` : "";
}
/** 직접 입력 해석: 2027-01-25 · 2027.1.25 · 2027/01/25 · 20270125 · 1.25(올해) */
export function parseTyped(raw: string, base: string = todayKst()): string | null {
  const s = raw.trim().replace(/\s+/g, "").replace(/[년월]/g, ".").replace(/일$/, "");
  if (!s) return null;
  let m = /^(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})\.?$/.exec(s);
  if (!m) { const c = /^(\d{4})(\d{2})(\d{2})$/.exec(s); if (c) m = c; }
  let v: Ymd | null = m ? { y: +m[1], m: +m[2], d: +m[3] } : null;
  if (!v) {
    const md = /^(\d{1,2})[.\-/](\d{1,2})\.?$/.exec(s);
    if (md) v = { y: +base.slice(0, 4), m: +md[1], d: +md[2] };
  }
  return v && valid(v) ? toIso(v) : null;
}
/** 범위 검사. 문자열 비교로 충분(같은 형식). 이유 문장을 돌려줍니다. */
export function dateProblem(iso: string, min?: string, max?: string): string {
  if (!iso) return "";
  if (!parseIso(iso)) return "날짜 형식을 확인해 주세요. 예: 2027.01.25";
  if (min && iso < min) return `${longDate(min)}부터 고를 수 있어요.`;
  if (max && iso > max) return `${longDate(max)}까지 고를 수 있어요.`;
  return "";
}

/* ───────────── 금액 ───────────── */
export const digitsOf = (s: string) => s.replace(/\D/g, "");
export const withCommas = (digits: string) => (digits ? Number(digits).toLocaleString("ko-KR") : "");
/**
 * 금액 칸에 친 글 → 쉼표 없는 원 단위 숫자. "50만원"은 500000, "50만5천원"은 505000, 전각 숫자도 읽습니다.
 * 원으로 정할 수 없는 소수("1.5")나 읽지 못한 단위("5천", "1억")는 null — 소수점만 지워 15원으로 바꾸지 않으려는 거예요.
 */
export function typedWon(raw: string): string | null {
  const s = raw.normalize("NFKC").replace(/[,\s]/g, "");
  const man = s.match(/^(\d+(?:\.\d{1,4})?)만(?:(\d{1,4})|(\d)천)?원?$/);
  if (man) return String(Math.round(Number(man[1]) * 10000) + Number(man[2] || 0) + Number(man[3] || 0) * 1000);
  return /\d\.|\.\d|\d[억만천]/.test(s) ? null : digitsOf(s).replace(/^0+(?=\d)/, "");
}
/** 금액 문자열 → 숫자. 빈칸은 null(모름) — 0원과 구분합니다. */
export function amountOf(s: string): number | null {
  const d = digitsOf(s);
  return d ? Number(d) : null;
}

