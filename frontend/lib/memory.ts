// M1·M2 기억 화면 도우미. 서버(GET /api/memories)가 붙여 주는 active_for_judgment(확인 완료)만 판단에 쓰여요.
import { passTag, placeOf } from "./today.ts";
import type { Memory } from "./api.ts";
import type { Pass } from "./types.ts";

export const MEMORY_KINDS = [
  { value: "goal", label: "이용 목표" },
  { value: "tone", label: "말투" },
  { value: "fact", label: "알아 둘 것" },
] as const;

const EXTRA: { [kind: string]: string } = { decline: "거절한 추천", recommend_decline: "거절한 추천", preference: "선호" };

export function kindLabel(kind: string): string {
  return MEMORY_KINDS.find((k) => k.value === kind)?.label ?? EXTRA[kind] ?? "기억";
}

export function scopeLabel(m: Pick<Memory, "scope" | "pass_id">, passes: Pass[]): string {
  if (m.scope !== "pass") return "전체 약속";
  const p = passes.find((x) => x.pass_id === m.pass_id);
  if (!p) return "지금 없는 이용권";
  const t = passTag(p, passes);
  return t ? `${placeOf(p)} (${t})` : placeOf(p);
}

/** 판단에 쓰는 기억(확인됨)과 확인 전 기억을 나눠요. 각각 최근에 바뀐 순서. */
export function splitMemories(items: Memory[]): { active: Memory[]; pending: Memory[] } {
  const sorted = [...items].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  return { active: sorted.filter((m) => m.active_for_judgment), pending: sorted.filter((m) => !m.active_for_judgment) };
}

/** "12/21"처럼 짧은 날짜 (KST) */
export function shortDate(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric" }).replace(/\.\s?/g, "/").replace(/\/$/, "");
}
