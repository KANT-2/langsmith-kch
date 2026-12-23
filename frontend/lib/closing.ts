import { josa } from "./today.ts";

// 폐업 표시. 종료일이 남았으면 '예정'이라고 말해요. 날짜를 모르면 닫았다고도 예정이라고도 하지 않아요.
type Seen = { case_id: string; supersedes_case_id?: string | null; classification?: { notice_type?: string | null; effective_on?: string | null } | null };
export type Closing = { on: string | null };

/** 정정으로 바뀐 사건은 빼고, 살아 있는 폐업 소식의 종료일. 같은 공지가 여러 번이면 날짜가 적힌 가장 최근 것. */
export function closingOf(cases: Seen[]): Closing | null {
  const live = cases.filter((c) => c.classification?.notice_type === "closure" && !cases.some((o) => o.supersedes_case_id === c.case_id));
  if (!live.length) return null;
  return { on: (live.filter((c) => c.classification?.effective_on).at(-1)?.classification?.effective_on ?? null)?.slice(0, 10) ?? null };
}
const day = (iso: string) => { const [, m, d] = iso.split("-").map(Number); return `${m}월 ${d}일`; };

/** null: 폐업 소식이 정정으로 바뀌었어요. */
export function closingChip(c: Closing | null, today: string): string {
  if (!c) return "소식이 바뀌었어요";
  if (!c.on) return "폐업 공지 받음";
  return c.on > today ? `${day(c.on)} 종료 예정` : c.on === today ? "오늘 종료" : "운영 종료";
}
export function closingTitle(place: string, on: string | null | undefined, today: string): string {
  const who = josa(place, "이", "가"), d = on?.slice(0, 10);
  if (!d) return `${who} 문을 닫는다고 해요.`;
  return d > today ? `${who} ${day(d)}에 문을 닫아요.` : d === today ? `${who} 오늘 문을 닫아요.` : `${who} 문을 닫았어요.`;
}

/** 날짜 옆에 늘 붙이는 오늘 날짜. 폐업일을 알면 며칠 남았는지도 말해요. */
export function todayLine(today: string, closing?: Closing | null): string {
  const now = `오늘 ${day(today)}`;
  if (!closing?.on) return now;
  const n = Math.round((Date.parse(closing.on) - Date.parse(today)) / 86400000);
  return n > 0 ? `${now} · 문 닫기까지 ${n}일 남았어요` : n === 0 ? `${now} · 오늘 문을 닫아요` : `${now} · 문 닫은 지 ${-n}일 지났어요`;
}
